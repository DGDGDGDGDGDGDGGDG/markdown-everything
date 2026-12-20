"""Numbers that a figure draws as outlined shapes (axis ticks, years) read by comparing them with the page's own digits.

Some figures carry no text at all for their tick labels: every digit is a small filled path. The paths of one digit
(an outer outline and its holes) are put together, laid out in rows, and each is compared with the digits the page prints
as text, by the shape of its ink alone. A row of such numbers is kept only when the numbers form an arithmetic
progression with evenly spaced positions, as real tick labels do; nothing else is written.
"""
import re
from types import SimpleNamespace

import numpy as np

import glyphshape
import shape_templates

ZOOM = glyphshape.ZOOM
GRID = (20, 14)  # rows, columns the ink of one glyph is resampled to
MINIMUM_OVERLAP = .9  # on the tolerant measure of _agreement
MARGIN = .03
LOOSE_OVERLAP, CLEAR_MARGIN = .8, .07
ALONE_OVERLAP = .7  # only one digit is as wide as this ink (a 1 is much narrower than the rest)
DOT = .6  # points: the smallest mark that can be a full stop
MINUS_THICKNESS, MINUS_WIDTH = 1.2, (1.2, 8)  # points: a minus sign drawn as a bar
SMALLEST, LARGEST = 3.5, 18  # points: tallest side of a digit that is drawn as paths


def _is_character(d, r):
    """Whether a filled drawing has the outline of a character: curves, a polygon of straight edges (1, 4, 7), or a minus."""
    items = d['items']
    if any(item[0] == 'c' for item in items):
        return DOT <= r.height <= LARGEST and .5 <= r.width <= 6 * LARGEST
    if (len(items) == 1 and items[0][0] == 're') or (len(items) == 4 and all(item[0] == 'l' for item in items)):  # a thin bar the length of a digit's width: a minus
        if DOT <= r.width <= 1.6 and DOT <= r.height <= 1.6:
            return True  # a square full stop
        return r.height <= MINUS_THICKNESS and MINUS_WIDTH[0] <= r.width <= MINUS_WIDTH[1]
    lines = sum(item[0] == 'l' for item in items)
    return lines >= 6 and DOT <= r.height <= LARGEST and .5 <= r.width <= LARGEST


def _glyph_boxes(page, area, margin, image):
    """Boxes (x0, y0, x1, y1) of the filled paths that look like one drawn character, holes merged into their outline."""
    boxes = []
    for d in page.get_drawings():
        r = d['rect']
        if d.get('fill') is None or d.get('color') is not None or not _is_character(d, r):
            continue
        if not (area[0] - margin <= (r.x0 + r.x1) / 2 <= area[2] + margin and area[1] - margin <= (r.y0 + r.y1) / 2 <= area[3] + margin):
            continue
        if len(d['items']) <= 4 and not any(item[0] == 'c' for item in d['items']):
            boxes.append([r.x0, r.y0, r.x1, r.y1])  # a minus is thinner than one picture cell: kept as it is
            continue
        boxes += _split(image, [r.x0, r.y0, r.x1, r.y1])
    merged = []
    for box in sorted(boxes, key=lambda b: -(b[2] - b[0]) * (b[3] - b[1])):
        for other in merged:
            if box[0] >= other[0] - .3 and box[2] <= other[2] + .3 and box[1] >= other[1] - .3 and box[3] <= other[3] + .3:
                break  # a hole inside a letter that is already there
        else:
            merged.append(box)
    return merged


def _split(image, box):
    """One drawing may hold several characters (a whole year): cut it at the columns that carry no ink."""
    x0, y0, x1, y1 = (int(round(v * ZOOM)) for v in box)
    crop = image[max(y0 - 1, 0):y1 + 1, max(x0 - 1, 0):x1 + 1] < 150
    columns = crop.any(axis=0)
    pieces, start = [], None
    for i, on in enumerate(list(columns) + [False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            rows = np.where(crop[:, start:i].any(axis=1))[0]
            pieces.append([(max(x0 - 1, 0) + start) / ZOOM, (max(y0 - 1, 0) + rows.min()) / ZOOM,
                           (max(x0 - 1, 0) + i) / ZOOM, (max(y0 - 1, 0) + rows.max() + 1) / ZOOM])
            start = None
    return [p for p in pieces if p[2] - p[0] >= .6 and DOT <= p[3] - p[1] <= LARGEST]


def _ink(image, box):
    x0, y0, x1, y1 = (int(round(v * ZOOM)) for v in box)
    crop = image[y0:y1, x0:x1] < 150
    rows, cols = np.where(crop)
    if not len(rows):
        return None
    crop = crop[rows.min():rows.max() + 1, cols.min():cols.max() + 1]
    r = (np.arange(GRID[0]) * crop.shape[0] / GRID[0]).astype(int)
    c = (np.arange(GRID[1]) * crop.shape[1] / GRID[1]).astype(int)
    return crop[np.ix_(r, c)], crop.shape[1] / crop.shape[0]


def _references(image, known):
    held = {}
    for char in known:
        if char.c in '0123456789' and char.size >= 5 and not char.wmode and abs(char.dir[0] - 1) < 1e-3 and char.advance > 0:
            key = (char.c, char.font, round(char.size, 1))
            if len(held.get(key, ())) >= 3:
                continue
            box = (char.x, char.y - .75 * char.size, char.x + char.advance, char.y + .05 * char.size)
            if min(box) < 0:
                continue
            pieces = _split(image, box)
            if not pieces:
                continue
            middle = (box[0] + box[2]) / 2  # of its pieces, the one that holds the character's own middle
            piece = min(pieces, key=lambda p: abs((p[0] + p[2]) / 2 - middle))
            ink = _ink(image, piece)
            if ink is not None and ink[0].sum() > 6:
                held.setdefault(key, []).append(ink)
    return [(key[0], grid, aspect) for key, items in held.items() for grid, aspect in items] + _built_in()


def _built_in():
    """The digits of common free fonts: charts are often set in a font the page's own text does not use."""
    rows, columns = shape_templates.ROWS, shape_templates.COLUMNS
    return [(char, np.unpackbits(np.frombuffer(bytes.fromhex(packed), np.uint8))[:rows * columns].reshape(rows, columns).astype(bool), aspect)
            for char, aspect, packed in shape_templates.DIGITS]


def _dilated(grid):
    out = grid.copy()
    out[1:] |= grid[:-1]
    out[:-1] |= grid[1:]
    out[:, 1:] |= grid[:, :-1]
    out[:, :-1] |= grid[:, 1:]
    return out


def _agreement(a, b):
    """How far each picture's ink lies within a thickened copy of the other's (0 to 1), best of nine alignments: a digit
    drawn a little bolder or thinner than the font it is compared with still agrees, a different digit does not."""
    best = 0.
    thick_a = _dilated(a)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            moved = glyphshape._shifted(b, dy, dx)
            if moved.any():
                best = max(best, ((a & _dilated(moved)).sum() / max(a.sum(), 1) + (moved & thick_a).sum() / moved.sum()) / 2)
    return best


def _digit(ink, references):
    grid, aspect = ink
    scores = {}
    for letter, picture, shape in references:
        if abs(shape - aspect) > (.45 if letter == '1' else .25) * max(shape, aspect):  # the width of a 1 varies most between fonts
            continue
        score = _agreement(grid, picture)
        scores[letter] = max(scores.get(letter, 0), score)
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    if not ranked or ranked[0][1] < (LOOSE_OVERLAP if len(ranked) > 1 else ALONE_OVERLAP):
        return None
    gap = ranked[0][1] - ranked[1][1] if len(ranked) > 1 else 1
    if gap < MARGIN or (ranked[0][1] < MINIMUM_OVERLAP and gap < CLEAR_MARGIN):
        return None  # a weaker match is accepted only when no other digit comes near it
    return ranked[0][0]


def _words(boxes):
    """Rows of characters of similar height, split where the gap is wider than a digit."""
    rows = []
    for box in sorted(boxes, key=lambda b: (b[3] - b[1] <= MINUS_THICKNESS, (b[1] + b[3]) / 2, b[0])):  # bars and dots find their row last
        for row in rows:
            ref = row[-1]
            tallest = max(b[3] - b[1] for b in row)  # a thin minus or dot is no measure of its row's height
            if abs(box[3] - ref[3]) <= .3 * max(tallest, box[3] - box[1]) or abs((box[1] + box[3]) / 2 - (ref[1] + ref[3]) / 2) <= .25 * tallest:
                row.append(box)
                break
        else:
            rows.append([box])
    words = []
    for row in rows:
        row.sort(key=lambda b: b[0])
        word = [row[0]]
        height = max(b[3] - b[1] for b in row)
        for box in row[1:]:
            if box[0] - word[-1][2] <= .75 * height:
                word.append(box)
            else:
                words.append(word)
                word = [box]
        words.append(word)
    return words


def _text(word, image, references, digit_height):
    out = ''
    digit_height = max((b[3] - b[1] for b in word if b[3] - b[1] > .25 * digit_height), default=digit_height)
    for box in word:
        height, width = box[3] - box[1], box[2] - box[0]
        if height < .2 * digit_height and width > .3 * digit_height:
            out += '-'  # a bar as wide as a digit's half and thin: a minus
            continue
        if height < .45 * digit_height and width < .45 * digit_height:
            out += '.'  # a dot on the baseline (a comma would hang below it)
            continue
        ink = _ink(image, box)
        digit = _digit(ink, references) if ink else None
        if digit is None:
            return None
        out += digit
    return out


def _power_of_ten(items):
    """Join a small number that stands raised right after a "10" onto it: 10^-9. Returns the new item list."""
    joined, used = [], set()
    for base in items:
        if base[4] != '10':
            continue
        height = base[3] - base[1]
        for other in items:
            if other is base or id(other) in used or not re.fullmatch(r'-?\d{1,2}', other[4]):
                continue
            if (-.5 <= other[0] - base[2] <= 1.5 and other[3] - other[1] <= .8 * height
                    and (other[1] + other[3]) / 2 < (base[1] + base[3]) / 2 - .1 * height and other[3] > base[1]):
                joined.append((base[0], other[1], other[2], base[3], '10^' + other[4]))
                used.update({id(base), id(other)})
                break
    return [i for i in items if id(i) not in used] + joined


def _value(text):
    return float(text[3:]) if text.startswith('10^') else float(text)


def _progression(values):
    """True when (position, number) pairs, three or more, lie on a line with positions on an even grid, as tick labels
    do (a label that could not be read leaves a gap of a whole number of steps)."""
    if len(values) < 3:
        return False
    values = sorted(values)
    gaps = [b[0] - a[0] for a, b in zip(values, values[1:])]
    unit = min(gaps)
    if unit < 2 or any(abs(g / unit - round(g / unit)) > .15 for g in gaps):
        return False
    first, last = values[0], values[-1]
    slope = (last[1] - first[1]) / (last[0] - first[0])
    if slope == 0:
        return False
    step = abs(slope * unit)
    return all(abs(v - (first[1] + slope * (p - first[0]))) <= .03 * step + 1e-9 for p, v in values)


def _log_progression(values):
    """True for four or more (position, number) pairs of a logarithmic axis: the numbers are evenly stepped (4.2, 3.9, 3.6,
    ...) but their positions are not, they lie on a line against the logarithm of the number."""
    if len(values) < 4 or min(v for _, v in values) <= 0:
        return False
    values = sorted(values)
    numbers = [v for _, v in values]
    if any(b <= a for a, b in zip(numbers, numbers[1:])) and any(b >= a for a, b in zip(numbers, numbers[1:])):
        return False  # the numbers must rise (or fall) all the way
    ordered = sorted(numbers)
    unit = min(b - a for a, b in zip(ordered, ordered[1:]))
    if unit <= 0 or any(abs((b - a) / unit - round((b - a) / unit)) > .03 for a, b in zip(ordered, ordered[1:])):
        return False
    if len({round(v / unit, 3) for v in numbers}) < len(numbers):
        return False
    positions = np.array([p for p, _ in values])
    logs = np.log(numbers)
    slope, offset = np.polyfit(logs, positions, 1)
    span = abs(positions[-1] - positions[0])
    # a straight line of positions would also fit within the limit when the axis is not logarithmic: the log fit must
    # be clearly the better one
    straight = np.polyfit(numbers, positions, 1)
    linear_error = np.abs(positions - np.polyval(straight, numbers)).max()
    log_error = np.abs(positions - (slope * logs + offset)).max()
    return log_error <= max(.8, .012 * span) and linear_error > 2.5 * log_error


def _runs(group, along):
    """The stretches of a row (or column) of labels, neighbours in order, that form a progression: several figures that
    stand in a line (three panels side by side) each have their own scale."""
    group = sorted(group, key=along)
    runs, start = [], 0
    while start < len(group) - 2:
        for end in range(len(group), start + 2, -1):
            part = group[start:end]
            pairs = [(along(i), _value(i[4])) for i in part]
            if _progression(pairs) or (not part[0][4].startswith('10^') and _log_progression(pairs)):
                runs.append(part)
                start = end - 1
                break
        else:
            start += 1
    if group and group[0][4].startswith('10^'):  # an axis of only two decades: two neighbouring powers of ten
        taken = {id(i) for run in runs for i in run}
        rest = [i for i in group if id(i) not in taken]
        for a, b in zip(rest, rest[1:]):
            if 0 < _value(b[4]) - _value(a[4]) <= 2 and 0 < along(b) - along(a) <= 150:
                runs.append([a, b])
    return runs


def _by_kind(groups):
    """Each row or column of labels split into its powers of ten and its plain numbers."""
    for group in groups:
        for power in (True, False):
            part = [i for i in group if i[4].startswith('10^') == power]
            if part:
                yield part


def _log_gaps(group, along):
    """Labels missing from the evenly stepped numbers of a logarithmic axis, placed by the fitted curve."""
    numbers = [float(i[4]) for i in group]
    unit = min(abs(b - a) for a, b in zip(numbers, numbers[1:]))
    decimals = max(len(i[4].partition('.')[2]) for i in group)
    slope, offset = np.polyfit(np.log(numbers), [along(i) for i in group], 1)
    made = []
    for a, b in zip(group, group[1:]):
        first, second = float(a[4]), float(b[4])
        count = round(abs(second - first) / unit)
        for k in range(1, count):
            value = first + (second - first) * k / count
            where = slope * np.log(value) + offset
            width, height = a[2] - a[0], a[3] - a[1]
            centre = (a[0] + a[2]) / 2 if along(a) == (a[0] + a[2]) / 2 else None
            if centre is None:  # labels in a column: keep the right edge of the neighbours
                made.append((a[2] - width, where - height / 2, a[2], where + height / 2, '%.*f' % (decimals, value)))
            else:
                made.append((where - width / 2, a[1], where + width / 2, a[3], '%.*f' % (decimals, value)))
    return made


def _gaps(group, along):
    """The labels that stand between read ones on the same even grid but could not be read, from the progression."""
    group = sorted(group, key=along)
    if len(group) < 3:
        return []
    pairs = [(along(i), _value(i[4])) for i in group]
    if not _progression(pairs):
        return _log_gaps(group, along)
    unit = min(along(b) - along(a) for a, b in zip(group, group[1:]))
    slope = (_value(group[-1][4]) - _value(group[0][4])) / (along(group[-1]) - along(group[0]))
    power = group[0][4].startswith('10^')
    decimals = max(len(i[4].partition('.')[2]) for i in group)
    made = []
    for a, b in zip(group, group[1:]):
        count = round((along(b) - along(a)) / unit)
        for k in range(1, count):
            share = k / count
            value = _value(a[4]) + slope * (along(b) - along(a)) * share
            box = (a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share, a[2] + (b[2] - a[2]) * share, a[3] + (b[3] - a[3]) * share)
            made.append(box + (('10^%d' % round(value)) if power else '%.*f' % (decimals, value),))
    return made


def read(page, area, margin, known, image):
    """Tick labels drawn as outlines in or around the area: [(x0, y0, x1, y1, text)], only those in aligned progressions."""
    boxes = _glyph_boxes(page, area, margin, image)
    if len(boxes) < 6:
        return []
    references = _references(image, known)
    if len({r[0] for r in references}) < 4:
        return []
    found = []
    for word in _words(boxes):
        digit_height = max(b[3] - b[1] for b in word)
        text = _text(word, image, references, digit_height)
        if text and re.fullmatch(r'-?(0|[1-9]\d*)(\.\d+)?', text) and not re.fullmatch(r'-0(\.0*)?', text):  # no negative zero: a drawn bar read into a zero
            found.append((min(b[0] for b in word), min(b[1] for b in word), max(b[2] for b in word), max(b[3] for b in word), text))
    found = _power_of_ten(found)
    keep = {}  # item -> (the number of its run, whether it was filled in rather than read)
    number = 0
    for axis in (0, 1):  # labels in a column share their right (or centre) edge; in a row, their vertical centre
        groups = {}
        for item in found:
            key = round((item[1] + item[3]) / 2 / 3) if axis == 0 else round(item[2] / 3)
            groups.setdefault(key, []).append(item)
        for group in _by_kind(groups.values()):
            along = (lambda i: (i[0] + i[2]) / 2) if axis == 0 else (lambda i: (i[1] + i[3]) / 2)
            runs = _runs(group, along)
            for run in runs:
                if _uncertain(run, group, runs, along):
                    continue  # a label beside the run was read differently: the row is not trusted, nothing of it is written
                number += 1
                pairs = [(along(i), _value(i[4])) for i in run]
                filled = len(run) >= 3 and not _progression(pairs)  # the numbers between are placed by a fitted curve
                for item in run:
                    keep.setdefault(item, (number, False))
                for item in _gaps(run, along):
                    keep.setdefault(item, (number, filled))
    return [item + keep[item] for item in sorted(keep, key=lambda i: (round(i[1]), i[0]))]


def _uncertain(run, group, runs, along):
    """True when a label of the same row stands next to the run but is no part of any run (a digit read wrongly or lost,
    so that 1960 came out as 160 and 1950 beside it does not fit): the whole row is then not written."""
    if len(run) < 2:
        return False
    positions = [along(i) for i in run]
    unit = min(b - a for a, b in zip(positions, positions[1:])) if len(run) > 1 else 0
    taken = {id(i) for other in runs for i in other}
    return any(id(i) not in taken and min(positions) - 1.5 * unit <= along(i) <= max(positions) + 1.5 * unit for i in group)
