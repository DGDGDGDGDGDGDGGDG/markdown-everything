"""Name the letters of a font that has no character values by comparing their shapes with the page's other letters.

Some PDF writers subset a font without any mapping to characters: every glyph is reported as U+FFFD, although the
same family is also used elsewhere on the page with a proper mapping (a chart in Source Sans beside body text in Source
Sans). Letters of one font at one size look the same wherever they stand, so a glyph is named after the known letter it
matches best: both are drawn at a fixed scale to a grid aligned on the letter's origin, and the overlap of the two
pictures decides. A name is given only when the match is close and clearly better than any other letter's.
"""
import numpy as np
from PIL import Image

ZOOM = 6
SCALE = 28  # grid cells per font size
HEIGHT_UP, HEIGHT_DOWN = 1.0, .35  # size units drawn above and below the baseline
MINIMUM_OVERLAP = .75
MARGIN = .03
PHASES = 3  # pictures kept of a letter in a font and size: one for each way its edges can fall on the pixels
LAST_WIDTH = .8  # the last letter of a line has no neighbour to give its width: look this far right (in sizes)
MINIMUM_SIZE = 4
INK = 175  # a cell whose average grey is darker than this holds ink
KNOWN = set('0123456789.,%$()/:;-+&=<>[]' + 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ' + '\u2013\u2212\u2019\u201c\u201d')


def _boxes(crop, height, width):
    """A grey picture shrunk to height x width cells, each cell inked when its average is dark."""
    small = Image.fromarray(np.ascontiguousarray(crop)).resize((width, height), Image.BOX)
    return np.asarray(small) < INK


def _grid(image, char, advance=None):
    """The ink of one letter as a boolean grid at a fixed scale, or None."""
    size = char.size
    advance = advance or char.advance
    if size < MINIMUM_SIZE or char.wmode or abs(char.dir[0] - 1) > 1e-3 or advance <= 0:
        return None
    left, right = int(round(char.x * ZOOM)), int(round((char.x + advance) * ZOOM))
    top, bottom = int(round((char.y - HEIGHT_UP * size) * ZOOM)), int(round((char.y + HEIGHT_DOWN * size) * ZOOM))
    if left < 0 or top < 0 or right > image.shape[1] or bottom > image.shape[0] or right - left < 2 or bottom - top < 2:
        return None
    height = int(round((HEIGHT_UP + HEIGHT_DOWN) * SCALE))
    width = int(round(advance / size * SCALE))
    if width < 2:
        return None
    grid = _boxes(image[top:bottom, left:right], height, width)
    wide = np.zeros((height, int(SCALE * 1.6)), bool)
    wide[:, :min(width, wide.shape[1])] = grid[:, :wide.shape[1]]
    return wide


def _true_widths(chars):
    """How far each character stands from the next one drawn on the same line: its own width where PDFium's is a guess."""
    widths = {}
    ordered = sorted(chars, key=lambda c: (c.object if c.object is not None else -1, round(c.y, 1), c.x))
    for char, following in zip(ordered, ordered[1:]):
        if (following.object == char.object and abs(following.y - char.y) < .3
                and .15 * char.size < following.x - char.x < 1.3 * char.size):
            widths[id(char)] = following.x - char.x
    return widths


def _shifted(grid, dy, dx):
    out = np.zeros_like(grid)
    out[max(dy, 0):grid.shape[0] + min(dy, 0), max(dx, 0):grid.shape[1] + min(dx, 0)] = \
        grid[max(-dy, 0):grid.shape[0] - max(dy, 0), max(-dx, 0):grid.shape[1] - max(dx, 0)]
    return out


def _closest(grids, pictures):
    """Shared ink over all ink (0 to 1) of every grid with every picture, each pair lying best against each other,
    give or take a cell. Counting shared cells is a matrix product, so hundreds of letters are compared at once."""
    lost = np.stack(grids).reshape(len(grids), -1).astype(np.float32)
    ink = lost.sum(1)[:, None]
    best = np.zeros((len(grids), len(pictures)))
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            held = np.stack([_shifted(p, dy, dx) for p in pictures]).reshape(len(pictures), -1).astype(np.float32)
            both = lost @ held.T
            # whole counts, divided in double precision: the same scores as comparing one pair at a time
            np.maximum(best, both.astype(np.float64) / np.maximum(ink + held.sum(1) - both, 1), out=best)
    return best


def recognise(image, lost, known):
    """{id(char): letter} for the lost characters whose shape matches a known letter. `image` is a grey picture of the
    page at ZOOM, `lost` and `known` are lists of Char."""
    widths = _true_widths(lost + known)
    held = {}
    for char in known:
        if char.c in KNOWN:
            key = (char.c, char.font, round(char.size, 1), int(char.x * ZOOM % 1 * PHASES), int(char.y * ZOOM % 1 * PHASES))
            if key not in held:  # one picture for each way the letter's edges can fall on the picture's pixels
                grid = _grid(image, char)
                if grid is not None and grid.sum() > 4:
                    held[key] = [grid]
    pictures = [(key[0], grid) for key, grids in held.items() for grid in grids]
    if not pictures:
        return {}
    clusters = []  # (grid, [chars], font)
    named = {}
    for char in lost:
        grid = _grid(image, char, widths.get(id(char), LAST_WIDTH * char.size))
        if grid is None:
            continue
        if grid.sum() <= 4:
            if id(char) in widths:  # nothing drawn in a place that has width (not the end of a line): a space
                named[id(char)] = ' '
            continue
        clusters.append([grid, [char], char.font])
    if not clusters:
        return _without_leaders(named, lost + known)
    letters = sorted({letter for letter, _ in pictures}, key=[letter for letter, _ in pictures].index)
    columns = [[i for i, (held_letter, _) in enumerate(pictures) if held_letter == letter] for letter in letters]
    # the same shape drawn many times is compared once
    distinct = {}
    for grid, _, _ in clusters:
        distinct.setdefault(grid.tobytes(), grid)
    rows = {key: row for row, key in enumerate(distinct)}
    grids = list(distinct.values())
    best = np.concatenate([_closest(grids[i:i + 512], [picture for _, picture in pictures])
                           for i in range(0, len(grids), 512)])
    by_letter = np.stack([best[:, c].max(1) for c in columns], 1)
    for grid, chars, _ in clusters:
        scores = {letter: float(score) for letter, score in zip(letters, by_letter[rows[grid.tobytes()]]) if score > 0}
        ranked = sorted(scores.items(), key=lambda item: -item[1])
        if not ranked or ranked[0][1] < MINIMUM_OVERLAP:
            continue
        if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < MARGIN:
            continue
        for char in chars:
            named[id(char)] = ranked[0][0]
    return _without_leaders(named, lost + known)


def _without_leaders(named, chars):
    """Two or more full stops in a row (spaces between them do not break the row) are a leader line, a dotted run to a
    page number or a value, not text: those glyphs stay unnamed, as they were, so tables keep the dots out of cells."""
    ordered = sorted(chars, key=lambda c: (c.object if c.object is not None else -1, round(c.y, 1), c.x))
    run = []
    for char in ordered + [None]:
        mark = named.get(id(char)) if char is not None else None
        if char is not None and (mark == ' ' or (mark is None and char.c.isspace())) and run:
            continue
        if mark == '.' and (not run or abs(char.y - run[-1].y) < .3):
            run.append(char)
            continue
        if len(run) >= 2:
            for dot in run:
                named.pop(id(dot), None)
        run = [char] if mark == '.' else []
    # a full stop that stands apart from any letter or digit is a lone leader dot too
    for here, char in enumerate(ordered):
        if named.get(id(char)) != '.':
            continue
        before = ordered[here - 1] if here else None
        after = ordered[here + 1] if here + 1 < len(ordered) else None
        joined = (before is not None and abs(before.y - char.y) < .3 and (named.get(id(before)) or before.c).isalnum()
                  and char.x - before.x <= before.advance + .1 * char.size) \
            or (after is not None and abs(after.y - char.y) < .3 and (named.get(id(after)) or after.c).isalnum()
                and after.x - char.x <= .45 * char.size)
        if not joined:
            del named[id(char)]
    # and so is a blank between two glyphs left unnamed
    for here, char in enumerate(ordered):
        if named.get(id(char)) == ' ' and 0 < here < len(ordered) - 1:
            left, right = ordered[here - 1], ordered[here + 1]
            if all(o.c == '\ufffd' and id(o) not in named for o in (left, right)):
                del named[id(char)]
    return named
