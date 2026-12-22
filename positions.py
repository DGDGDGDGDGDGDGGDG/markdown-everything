"""Where each output line stands on the original page, so that a quoted line can be highlighted.

A line of the Markdown is matched to the page's words by its letters and digits alone, so that markup,
spacing, rejoined hyphens and table pipes do not matter. A line that was re-arranged (a table row with
wrapped cells, a rebuilt figure label) is matched run of words by run of words, each run placed near the
one before it. A line that cannot be found well enough gets no box rather than a wrong one.
"""
import re
import unicodedata

ENOUGH = .7  # share of a line's letters and digits that must be found on the page
SKIP = re.compile(r'^\s*(##\s+Page\s+\d+\s*$|\[.*\]\s*$|```|~~~|\|?[\s:|-]+\|[\s:|-]*$|!\[)')
MARKUP = re.compile(r'<br\s*/?>|</?(?:sup|sub|u|strong|em|del)>|\]\([^)\s]*\)')


def _parts(text):
    """The words of a text, as runs of letters and digits."""
    text = unicodedata.normalize('NFKC', MARKUP.sub(' ', text)).casefold()
    return re.findall(r'[^\W_]+', text)


class Page:
    """The words of one page, ready to be searched. `words` are (x0, y0, x1, y1, text, ...)."""

    def __init__(self, words):
        self.tokens, self.boxes = [], []  # one entry per run of letters and digits, in the order given
        for word in words:
            box = tuple(word[:4])
            for part in _parts(word[4]):
                self.tokens.append(part)
                self.boxes.append(box)
        self.stream = ''.join(self.tokens)
        self.starts, self.ends, at = {}, {}, 0
        self.offsets = []
        for index, token in enumerate(self.tokens):
            self.offsets.append(at)
            self.starts[at] = index
            at += len(token)
            self.ends[at] = index
        self.where = {}
        for index, token in enumerate(self.tokens):
            self.where.setdefault(token, []).append(index)
        heights = sorted(b[3] - b[1] for b in self.boxes)
        self.height = heights[len(heights) // 2] if heights else 10

    def whole(self, key):
        """Every place where the letters of a line stand together, as (first, last) token numbers."""
        found, at = [], self.stream.find(key)
        while at >= 0:
            if at in self.starts and at + len(key) in self.ends:
                found.append((self.starts[at], self.ends[at + len(key)]))
            at = self.stream.find(key, at + 1)
        return found

    def runs(self, parts):
        """The line cut into its longest runs found on the page: [(letters, [token ranges])]."""
        result, i = [], 0
        while i < len(parts):
            places, length = [(j, j) for j in self.where.get(parts[i], [])], 1
            while places and i + length < len(parts):
                longer = [(a, b + 1) for a, b in places if b + 1 < len(self.tokens) and self.tokens[b + 1] == parts[i + length]]
                if not longer:
                    break
                places, length = longer, length + 1
            if places:
                result.append((sum(map(len, parts[i:i + length])), places))
            i += length
        return result

    def apart(self, place, other):
        """How far one run stands from another: rows count for more than columns, then reading order."""
        a, b = _hull(self.boxes[place[0]:place[1] + 1]), _hull(self.boxes[other[0]:other[1] + 1])
        down = max(a[1] - b[3], b[1] - a[3], 0)
        across = max(a[0] - b[2], b[0] - a[2], 0)
        return down, across, abs(place[0] - other[1])

    def find(self, line, used):
        """Token numbers of the line's words, or None. `used` holds those already given to earlier lines."""
        parts = _parts(line)
        key = ''.join(parts)
        if not key:
            return None

        def fresh(places):
            return next((p for p in places if not used.intersection(range(p[0], p[1] + 1))), places[0])

        places = self.whole(key)
        if places:
            first, last = fresh(places)
            return list(range(first, last + 1))
        runs = self.runs(parts)
        if not runs:
            return None
        anchor = min(range(len(runs)), key=lambda i: (len(runs[i][1]), -runs[i][0]))
        chosen = {anchor: fresh(runs[anchor][1])}
        for order, step in ((range(anchor + 1, len(runs)), -1), (range(anchor - 1, -1, -1), 1)):
            last = chosen[anchor]
            for i in order:
                best = min(runs[i][1], key=lambda p: self.apart(p, last))
                if self.apart(best, last)[0] <= 4 * self.height:
                    chosen[i] = last = best
        if sum(runs[i][0] for i in chosen) < ENOUGH * len(key):
            return None
        return sorted({t for first, last in chosen.values() for t in range(first, last + 1)})


def _hull(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _rows(boxes):
    """One box for each printed row (and column) that the words stand on."""
    rows = []
    for box in boxes:
        if rows:
            last = rows[-1]
            height = min(box[3] - box[1], last[3] - last[1])
            if min(box[3], last[3]) - max(box[1], last[1]) > .5 * height and -height <= box[0] - last[2] <= 3 * height:
                rows[-1] = _hull([last, box])
                continue
        rows.append(box)
    return rows


def _rounded(box):
    return [round(float(v), 1) for v in box]


def locate(markdown, words, turn=None):
    """[{line, text, bbox, boxes}] for the lines of the Markdown that are found among the page's words.

    line counts from 0 in markdown.split('\\n'). turn, if given, maps a box back to the page as it is shown."""
    page, used, found = Page(words), set(), []
    for number, line in enumerate(markdown.split('\n')):
        if SKIP.match(line):
            continue
        tokens = page.find(line, used)
        if not tokens:
            continue
        used.update(tokens)
        boxes = _rows([page.boxes[t] for i, t in enumerate(tokens) if not i or page.boxes[t] != page.boxes[tokens[i - 1]]])
        if turn:
            boxes = [turn(b) for b in boxes]
        found.append({'line': number, 'text': line, 'bbox': _rounded(_hull(boxes)), 'boxes': [_rounded(b) for b in boxes]})
    return found


def row_boxes(rows, words, turn=None):
    """A box (or None) for each table row, given as lists of cell texts."""
    page, used, result = Page(words), set(), []
    for row in rows:
        tokens = page.find(' | '.join(row), used)
        if not tokens:
            result.append(None)
            continue
        used.update(tokens)
        box = _hull([page.boxes[t] for t in tokens])
        result.append(_rounded(turn(box) if turn else box))
    return result


def grid_rows(table, count, place):
    """A box for each row of a slide table, from the row heights the file stores, fitted to the table's frame."""
    heights = [int(row.get('h') or 0) for row in table if row.tag.endswith('}tr')]
    if len(heights) != count or place[2] <= place[0] or place[3] <= place[1]:
        return [None] * count
    total = sum(heights)
    heights = heights if total else [1] * count
    scale, top, result = (place[3] - place[1]) / (total or count), place[1], []
    for height in heights:
        result.append(_rounded((place[0], top, place[2], top + height * scale)))
        top += height * scale
    return result


def shape_lines(markdown, placed):
    """[{line, text, bbox, boxes, precision}] for slide lines, from (text, box, precision) of each shape or table row.

    A slide stores a box for a shape, not for each of its lines: precision 'shape' says the box is the whole shape."""
    keys = [''.join(_parts(text)) for text, _, _ in placed]
    taken, found = [0] * len(placed), []
    for number, line in enumerate(markdown.split('\n')):
        key = ''.join(_parts(line))
        if not key or SKIP.match(line):
            continue
        holders = [i for i, held in enumerate(keys) if key in held]
        if not holders:
            continue
        # the same words in two places are given out in turn
        best = min(holders, key=lambda i: (taken[i] >= max(keys[i].count(key), 1), len(keys[i]) != len(key), taken[i]))
        taken[best] += 1
        _, box, precision = placed[best]
        if box:
            found.append({'line': number, 'text': line, 'bbox': _rounded(box), 'boxes': [_rounded(box)],
                          'precision': precision})
    return found
