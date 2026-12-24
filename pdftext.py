"""Group positioned characters into spans, lines, blocks and words.

The thresholds are in units of the text size.
"""
import unicodedata

from pdfgeometry import Rect

SPACE_GAP = .15      # a wider gap than this between two characters is a space
DRAWN_SPACE_GAP = .02  # the same, where the page draws a space there that the letters on each side overlap
LINE_GAP = .8        # a wider gap, forwards or back, starts a new line
BASELINE_SHIFT = .8  # a baseline this far from the previous one starts a new line
BLOCK_PITCH = 1.5    # lines further apart than this belong to different blocks
# TeX sets mathematics by position. A gap after one of its sign fonts is part of the formula, not a word space.
SIGN_FONTS = ('CMSY', 'CMEX', 'MSAM', 'MSBM', 'StandardSym')


class Char:
    __slots__ = ('c', 'x', 'y', 'x0', 'y0', 'x1', 'y1', 'advance', 'size', 'font', 'flags', 'color', 'dir', 'ascender',
                 'descender', 'wmode', 'raised', 'object', 'ink', 'spaced')

    def __init__(self, c, origin, advance, size, font, flags, color, direction, ascender, descender, wmode=0):
        self.c, self.advance, self.size, self.font, self.flags, self.color = c, advance, size, font, flags, color
        self.x, self.y = origin
        self.dir, self.ascender, self.descender, self.wmode = direction, ascender, descender, wmode
        self.raised, self.object, self.ink = False, None, None  # ink: the box of the glyph's own outline, when the engine gave it
        self.spaced = False  # the page draws a space before this character, as a text of its own
        dx, dy = direction
        if wmode:  # vertical writing: the box hangs below the origin, one size wide
            self.x0, self.y0, self.x1, self.y1 = self.x - size / 2, self.y, self.x + size / 2, self.y + advance
            return
        upx, upy = dy, -dx
        xs, ys = [], []
        for along in (0, advance):
            for rise in (descender, ascender):
                xs.append(self.x + dx * along + upx * rise * size)
                ys.append(self.y + dy * along + upy * rise * size)
        self.x0, self.y0, self.x1, self.y1 = min(xs), min(ys), max(xs), max(ys)

    @property
    def origin(self):
        return self.x, self.y

    @property
    def bbox(self):
        return self.x0, self.y0, self.x1, self.y1


def _union(chars):
    return (min(c.x0 for c in chars), min(c.y0 for c in chars), max(c.x1 for c in chars), max(c.y1 for c in chars))


def _along(char, x, y):
    return x * char.dir[0] + y * char.dir[1]


def _below(char, x, y):
    """Distance measured downwards from the text's point of view."""
    return -x * char.dir[1] + y * char.dir[0]


def _space(previous, char, start, end):
    """A space the page leaves by position: the next character's style, on the baseline of the one before."""
    dx, dy = previous.dir
    origin = (previous.x + dx * start, previous.y + dy * start)
    return Char(' ', origin, end - start, char.size, char.font, char.flags, char.color, char.dir,
                char.ascender, char.descender)


def _right_to_left(char):
    return unicodedata.bidirectional(char.c[:1]) in ('R', 'AL')


def logical_order(chars):
    """Each run of right-to-left letters on one baseline, read from the right.

    A character that is not right-to-left (such as a ligature the font does not map) stays in the run when
    a right-to-left letter follows it on the same baseline.
    """
    result, run = [], []

    def level(a, b):
        return abs(a.y - b.y) < .1 * a.size

    for i, char in enumerate([*chars, None]):
        if char is not None and run and level(char, run[0]):
            following = chars[i + 1] if i + 1 < len(chars) else None
            if _right_to_left(char) or (char.c != ' ' and following is not None
                                        and _right_to_left(following) and level(following, run[0])):
                run.append(char)
                continue
        result += sorted(run, key=lambda c: -c.x0)
        run = [char] if char is not None and _right_to_left(char) else []
        if char is not None and not run:
            result.append(char)
    return result


def blocks_of(chars):
    """Characters in drawing order -> list of blocks, each a list of lines, each a list of Char."""
    blocks, line, previous = [], None, None
    for char in logical_order(chars):
        new_line = new_block = previous is None
        if previous is not None:
            size = char.size
            same_direction = previous.dir[0] * char.dir[0] + previous.dir[1] * char.dir[1] > .99
            if not same_direction or previous.wmode != char.wmode:
                new_line = new_block = True
            elif char.wmode:
                gap = char.y - previous.y - previous.advance
                new_line = abs(char.x - previous.x) > .5 * size or not -LINE_GAP * size < gap < LINE_GAP * size
                new_block = new_line and abs(char.x - previous.x) > 3 * size
            else:
                first = line[0]
                shift = abs(_below(previous, char.x - previous.x, char.y - previous.y))
                gap = _along(previous, char.x - previous.x, char.y - previous.y) - previous.advance
                if (_right_to_left(char) or _right_to_left(previous)) and char.x < previous.x:  # they run leftwards
                    gap = -_along(previous, char.x - previous.x, char.y - previous.y) - char.advance
                # A big TeX sign hangs below its origin, so what follows it sits far lower on the same line.
                reach = 1.5 if previous.font.startswith('CMEX') else BASELINE_SHIFT
                # PDFium folds a run of typed spaces into one; it stays one line, with the others put back.
                folded = (previous.c == ' ' and char.c != ' ' and previous.advance and shift < .1 * size
                          and char.object == previous.object and .8 * previous.advance <= gap <= 200 * previous.advance)
                new_line = not folded and (shift >= reach * size or not -LINE_GAP * size <= gap <= LINE_GAP * size)
                if new_line:
                    pitch = abs(_below(first, char.x - first.x, char.y - first.y))
                    indent = _along(first, char.x - first.x, char.y - first.y)
                    ratio = char.size / first.size if first.size else 1
                    new_block = (pitch >= BLOCK_PITCH * size or (pitch >= BASELINE_SHIFT * size and indent > 1)
                                 or (pitch >= BASELINE_SHIFT * size and not .75 < ratio < 1.34))
                elif folded:
                    for n in range(round(gap / previous.advance)):
                        line.append(_space(previous, previous, (n + 1) * previous.advance, (n + 2) * previous.advance))
                elif (gap >= (DRAWN_SPACE_GAP if char.spaced else SPACE_GAP) * size and not previous.c.isspace() and not char.c.isspace()
                      and not (previous.font.startswith(SIGN_FONTS) and not previous.c.isalpha() and previous.c != '·')):
                    line.append(_space(previous, char, previous.advance, previous.advance + gap))
        if new_block:
            blocks.append([])
        if new_line:
            line = []
            blocks[-1].append(line)
        elif not char.wmode:
            first = line[0]
            rise = -_below(first, char.x - first.x, char.y - first.y)
            char.raised = rise > .1 * char.size
        line.append(char)
        previous = char
    return blocks


def spans_of(line):
    spans, key = [], None
    for char in line:
        flags = char.flags | (1 if char.raised else 0)
        found = (char.font, round(char.size, 3), flags, char.color, round(_below(char, char.x, char.y), 1))
        if found != key:
            key = found
            spans.append([])
        spans[-1].append(char)
    return spans


def as_dict(blocks, raw):
    result = []
    for number, lines in enumerate(blocks):
        out = []
        for line in lines:
            spans = []
            for chars in spans_of(line):
                first = chars[0]
                span = {'size': first.size, 'flags': first.flags | (1 if first.raised else 0), 'font': first.font,
                        'color': first.color, 'origin': first.origin, 'bbox': _union(chars),
                        'ascender': first.ascender, 'descender': first.descender}
                if raw:
                    span['chars'] = [{'c': c.c, 'origin': c.origin, 'bbox': c.bbox, 'ink': c.ink} for c in chars]
                else:
                    span['text'] = ''.join(c.c for c in chars)
                spans.append(span)
            out.append({'spans': spans, 'wmode': line[0].wmode, 'dir': (0, 1) if line[0].wmode else line[0].dir,
                        'bbox': _union(line)})
        result.append({'number': number, 'type': 0, 'bbox': _union([c for line in lines for c in line]), 'lines': out})
    return {'blocks': result}


def as_words(blocks):
    """(x0, y0, x1, y1, word, block number, line number, word number)."""
    result = []
    for b, lines in enumerate(blocks):
        for l, line in enumerate(lines):
            word, number = [], 0
            for char in line + [None]:
                if char is not None and not char.c.isspace():
                    word.append(char)
                elif word:
                    result.append((*_union(word), ''.join(c.c for c in word), b, l, number))
                    word, number = [], number + 1
    return result


def sort_words(words):
    return sorted(words, key=lambda w: (w[3], w[0]))


def as_text(blocks):
    return ''.join(''.join(c.c for c in line) + '\n' for lines in blocks for line in lines)


def sorted_text(blocks):
    """The page read row by row, top to bottom and left to right."""
    lines = sorted((line for lines in blocks for line in lines), key=lambda l: (_union(l)[1] + _union(l)[3]) / 2)
    rows = []
    for line in lines:
        x0, y0, x1, y1 = _union(line)
        middle = (y0 + y1) / 2
        if rows and middle - rows[-1][0] <= (y1 - y0) * .45:
            rows[-1][1].append((x0, line))
        else:
            rows.append((middle, [(x0, line)]))
    return ''.join(' '.join(''.join(c.c for c in line) for _, line in sorted(row, key=lambda item: item[0])) + '\n'
                   for _, row in rows)


def clip(chars, rect):
    """Characters that show on the page; an empty box is judged by its origin."""
    return [c for c in chars if (Rect(c.bbox).intersects(rect) or rect.contains(c.origin))]
