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

ZOOM = glyphshape.ZOOM
GRID = (20, 14)  # rows, columns the ink of one glyph is resampled to
MINIMUM_OVERLAP = .75
MARGIN = .05
DOT = .6  # points: the smallest mark that can be a full stop
SMALLEST, LARGEST = 3.5, 18  # points: tallest side of a digit that is drawn as paths


def _glyph_boxes(page, area, margin, image):
    """Boxes (x0, y0, x1, y1) of the filled paths that look like one drawn character, holes merged into their outline."""
    boxes = []
    for d in page.get_drawings():
        r = d['rect']
        if d.get('fill') is None or d.get('color') is not None or not .5 <= r.width <= 6 * LARGEST or not DOT <= r.height <= LARGEST:
            continue
        if not (area[0] - margin <= (r.x0 + r.x1) / 2 <= area[2] + margin and area[1] - margin <= (r.y0 + r.y1) / 2 <= area[3] + margin):
            continue
        if not any(item[0] == 'c' for item in d['items']):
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
    return [(key[0], grid, aspect) for key, items in held.items() for grid, aspect in items]


def _digit(ink, references):
    grid, aspect = ink
    scores = {}
    for letter, picture, shape in references:
        if abs(shape - aspect) > .25 * max(shape, aspect):
            continue
        score = glyphshape._overlap(grid, picture)
        scores[letter] = max(scores.get(letter, 0), score)
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    if not ranked or ranked[0][1] < MINIMUM_OVERLAP:
        return None
    if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < MARGIN:
        return None
    return ranked[0][0]


def _words(boxes):
    """Rows of characters of similar height, split where the gap is wider than a digit."""
    rows = []
    for box in sorted(boxes, key=lambda b: ((b[1] + b[3]) / 2, b[0])):
        for row in rows:
            ref = row[-1]
            if abs(box[3] - ref[3]) <= .3 * max(ref[3] - ref[1], box[3] - box[1]) or abs((box[1] + box[3]) / 2 - (ref[1] + ref[3]) / 2) <= .25 * (ref[3] - ref[1]):
                row.append(box)
                break
        else:
            rows.append([box])
    words = []
    for row in rows:
        row.sort(key=lambda b: b[0])
        word = [row[0]]
        for box in row[1:]:
            height = max(b[3] - b[1] for b in word)
            if box[0] - word[-1][2] <= .75 * height:
                word.append(box)
            else:
                words.append(word)
                word = [box]
        words.append(word)
    return words


def _text(word, image, references, digit_height):
    out = ''
    for box in word:
        height, width = box[3] - box[1], box[2] - box[0]
        if height < .45 * digit_height and width < .45 * digit_height:
            out += '.'  # a dot on the baseline (a comma would hang below it)
            continue
        ink = _ink(image, box)
        digit = _digit(ink, references) if ink else None
        if digit is None:
            return None
        out += digit
    return out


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


def _gaps(group, along):
    """The labels that stand between read ones on the same even grid but could not be read, from the progression."""
    group = sorted(group, key=along)
    unit = min(along(b) - along(a) for a, b in zip(group, group[1:]))
    slope = (float(group[-1][4]) - float(group[0][4])) / (along(group[-1]) - along(group[0]))
    decimals = max(len(i[4].partition('.')[2]) for i in group)
    made = []
    for a, b in zip(group, group[1:]):
        count = round((along(b) - along(a)) / unit)
        for k in range(1, count):
            share = k / count
            value = float(a[4]) + slope * (along(b) - along(a)) * share
            box = (a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share, a[2] + (b[2] - a[2]) * share, a[3] + (b[3] - a[3]) * share)
            made.append(box + ('%.*f' % (decimals, value),))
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
        if text and re.fullmatch(r'\d+(\.\d+)?', text):
            found.append((min(b[0] for b in word), min(b[1] for b in word), max(b[2] for b in word), max(b[3] for b in word), text))
    keep = set()
    for axis in (0, 1):  # labels in a column share their right (or centre) edge; in a row, their vertical centre
        groups = {}
        for item in found:
            key = round((item[1] + item[3]) / 2 / 3) if axis == 0 else round(item[2] / 3)
            groups.setdefault(key, []).append(item)
        for group in groups.values():
            along = (lambda i: (i[0] + i[2]) / 2) if axis == 0 else (lambda i: (i[1] + i[3]) / 2)
            if _progression([(along(i), float(i[4])) for i in group]):
                keep.update(group)
                keep.update(_gaps(group, along))
    return sorted(keep, key=lambda i: (round(i[1]), i[0]))
