"""Tables whose rows or columns are marked by drawn shapes other than a full grid.

Two styles are read here. One has vertical rules between its columns and at most one horizontal rule (under
the heading). The other has no lines at all, only fill rectangles behind alternate rows (zebra stripes), and its
columns come from the gaps between words. Both are kept only when every row fills the columns, so prose,
charts and a list with shaded lines are left to the other readers.
"""
import re
from statistics import median

import pdfengine
import structure


SUM = re.compile(r'(?:^| )[=+×÷−-](?= |$)')


def pieces(page, drawings):
    """(vertical rules, horizontal rules, fills): (x, y0, y1), (y, x0, x1), Rect."""
    upright, flat, fills = [], [], []
    for d in drawings:
        items = d['items']
        for item in items:
            if item[0] == 'l':
                a, b = item[1], item[2]
                if abs(a.x - b.x) < .5 and abs(a.y - b.y) > 4:
                    upright.append((a.x, min(a.y, b.y), max(a.y, b.y)))
                elif abs(a.y - b.y) < .5 and abs(a.x - b.x) > 20:
                    flat.append((a.y, min(a.x, b.x), max(a.x, b.x)))
            elif item[0] == 're':
                r = item[1]
                if r.width <= 1.5 and r.height > 4:
                    upright.append(((r.x0 + r.x1) / 2, r.y0, r.y1))
                elif r.height <= 1.5 and r.width > 20:
                    flat.append(((r.y0 + r.y1) / 2, r.x0, r.x1))
        if [i[0] for i in items] == ['re'] and structure.opaque(d) and 5 <= d['rect'].height <= 40 \
                and d.get('fill') is not None and min(d['fill']) < .97:
            fills.append(d['rect'])
    return upright, flat, joined_fills(fills)


def joined_fills(fills):
    """Shaded cells side by side (one rectangle per cell) joined into the bar of their row."""
    bars = []
    for r in sorted(fills, key=lambda r: (round(r.y0), r.x0)):
        for i, bar in enumerate(bars):
            if abs(bar.y0 - r.y0) <= 1 and abs(bar.y1 - r.y1) <= 1 and -1 <= r.x0 - bar.x1 <= 1.5:
                bars[i] = pdfengine.Rect(bar.x0, bar.y0, r.x1, bar.y1)
                break
        else:
            bars.append(pdfengine.Rect(r))
    return [b for b in bars if b.width > 40]


def joined_uprights(upright):
    """Collinear pieces (one per text line, say) joined into one rule each."""
    lines = []
    for x, a, b in sorted(upright):
        for line in lines:
            # pieces of two tables on one page, a hair apart in x, sort in either order: only near ones join
            if abs(line[0] - x) <= 3 and a - line[2] <= 16 and line[1] - b <= 16:
                line[1], line[2] = min(line[1], a), max(line[2], b)
                break
        else:
            lines.append([x, a, b])
    return lines


def cut_at_edges(w, edges):
    """A word that two cells share, cut where the column rule falls ("5122}{2:1," -> "5122}", "{2:1,").

    The text is cut in proportion to the box; the cut moves to a nearby bracket or comma, where one cell ends and
    the next begins. A rule that clips a word's end (less than a character in) cuts nothing.
    """
    text, width = w[4], w[2] - w[0]
    if width <= 0 or len(text) < 3:
        return [w]
    for e in edges:
        if w[0] + width * .15 < e < w[2] - width * .15:
            at = round(len(text) * (e - w[0]) / width)
            near = [i for i in range(max(1, at - 3), min(len(text), at + 4))
                    if text[i - 1] in '}]),;' or text[i] in '{[(']
            at = min(near, key=lambda i: abs(i - at)) if near else at
            if 0 < at < len(text):
                left, right = text[:at], text[at:]
                return cut_at_edges((w[0], w[1], e, w[3], left, *w[5:]), edges) + \
                    cut_at_edges((e, w[1], w[2], w[3], right, *w[5:]), edges)
    return [w]


def cells_of(items, edges, height):
    """One row of cells from the words of a line: a word on a column rule is cut there."""
    row = [[] for _ in range(len(edges) + 1)]
    pieces_ = [part for w in items for part in cut_at_edges(w, edges)]
    for w in sorted(pieces_, key=lambda w: w[0]):
        row[sum(w[0] + (w[2] - w[0]) / 2 > e for e in edges)].append(w)
    return [structure.clean(' '.join(w[4] for w in cell)) for cell in row]


def unseen(page, word):
    """True for text the page holds but does not show (a print-shop slug clipped away): every pixel row of its box is
    one colour, blank or crossed by a horizontal rule, which no visible letter leaves it."""
    shot = page.get_pixmap(matrix=pdfengine.Matrix(3, 3), clip=pdfengine.Rect(word[:4]))
    pixels, size = shot.samples, len(shot.samples) // shot.height
    step = size // shot.width
    return all(len({pixels[i + k:i + k + step] for k in range(0, size, step)}) == 1 for i in range(0, len(pixels), size))


def group_name(line, edges, upright, height):
    """A title set across columns in the body of a table, where their rules break off for it."""
    items = line['items']
    if len(items) < 2 or len(structure.runs_of(items, height)) != 1:
        return False
    left, right = min(w[0] for w in items), max(w[2] for w in items)
    crossed = [e for e in edges if left < e < right]
    return len(crossed) >= 2 and not any(abs(x - e) <= 1.5 and a < line['y'] < b for e in crossed for x, a, b in upright)


def marks_joined(lines, height):
    """Heading lines with each raised note mark on the line of the word it follows: "funds rate 7", not "funds 7 rate"."""
    lines = [list(l['items']) for l in lines]
    marks = [w for l in lines for w in l if w[3] - w[1] < .85 * height and re.fullmatch(r'[\d,*]{1,5}', w[4])]
    for mark in sorted(marks, key=lambda w: w[0]):  # in reading order, so a second mark follows the first
        # the word ending where the mark starts, the one it shares the most height with
        left = [(min(w[3], mark[3]) - max(w[1], mark[1]), n, w) for n, l in enumerate(lines) for w in l
                if w[5:8] != mark[5:8] and -1 <= mark[0] - w[2] <= 2]
        if left:
            shared, n, owner = max(left, key=lambda p: p[0])
            if shared > 0:
                for l in lines:
                    l[:] = [w for w in l if w[5:8] != mark[5:8]]
                lines[n].append((mark[0], owner[1], mark[2], owner[3], *mark[4:]))  # read after its word, not above it
    return [{'items': l} for l in lines if l]


def head_cells(items, edges, height, rules=()):
    """One row of heading cells. A heading spreads over the columns between the rules drawn beside it at its height."""
    bounds = [-1e9, *edges, 1e9]
    row = [[] for _ in bounds[1:]]
    for r in structure.runs_of(sorted(items, key=lambda w: w[0]), height * .4):
        covered = [i for i, (a, b) in enumerate(zip(bounds, bounds[1:])) if min(r[2], b) - max(r[0], a) > .4 * (r[2] - r[0])]
        if len(covered) < 2:
            covered = [sum((r[0] + r[2]) / 2 > e for e in edges)]
        middle, level = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        beside = [x for x, a, b in rules if a < level < b]
        if beside:
            left = max((x for x in beside if x < middle), default=-1e9)
            right = min((x for x in beside if x > middle), default=1e9)
            covered = [i for i, (a, b) in enumerate(zip(bounds, bounds[1:])) if a >= left - 1 and b <= right + 1] or covered
        for i in covered:
            row[i].append(r[4])
    return [structure.clean(' '.join(c)) for c in row]


def fractions_folded(inside, bars, height):
    """(words, ids of the words folded away): a stacked fraction in a cell, one word over a short bar and one under it,
    becomes the single word "(top)/(bottom)" level with the bar, so that it sits on the line of its row."""
    folded = set()
    for left, right, y in bars:
        if not 3 <= right - left <= 8 * height:
            continue
        near = [w for w in inside if w[5:8] not in folded and left - 1.5 <= w[0] and w[2] <= right + 1.5]
        top = [w for w in near if -.3 * height <= y - w[3] <= .5 * height]
        bottom = [w for w in near if -.3 * height <= w[1] - y <= .5 * height]
        if len(top) != 1 or len(bottom) != 1 or not all(re.fullmatch(r'[\w.,+\-−]{1,12}', w[4]) for w in top + bottom):
            continue
        one = (min(top[0][0], bottom[0][0]), y - height / 2, max(top[0][2], bottom[0][2]), y + height / 2,
               f'({top[0][4]})/({bottom[0][4]})', *top[0][5:])
        inside = [one if w is top[0] else w for w in inside if w is not bottom[0]]
        folded.add(bottom[0][5:8])
    return inside, folded


def ruled_columns(page, placed, upright, flat):
    """Tables with vertical rules between columns and at most one horizontal rule inside."""
    found = []
    uprights = [u for u in joined_uprights(upright) if u[2] - u[1] > 30]
    used_rules = set()
    for first, group in [*stepped_rules(placed, uprights), *((u, None) for u in uprights)]:
        if id(first) in used_rules:
            continue
        stepped = group is not None
        group = group or [u for u in uprights if abs(u[1] - first[1]) <= 4 and abs(u[2] - first[2]) <= 4]
        if len(group) < 2 or any(id(u) in used_rules for u in group):
            continue
        used_rules.update(id(u) for u in group)
        rules = group if stepped else ()
        edges = sorted(u[0] for u in group)
        top, bottom = min(u[1] for u in group), max(u[2] for u in group)
        # many columns are believed only where leader dots run the row labels out to the first one
        narrowest = min(b - a for a, b in zip(edges, edges[1:]))
        dotted = (narrowest < 25 or len(edges) > 10) and dotted_labels(placed, edges[0], top, bottom)
        if narrowest < (20 if dotted else 25) or len(edges) > 10 and not (len(edges) <= 20 and dotted):
            continue  # rules this close or this many are a chart's grid, not columns
        left, right = edges[0], edges[-1]
        across = [f for f in flat if top - 2 < f[0] < bottom + 2 and f[1] <= left + 8 and f[2] >= right - 8
                  and top + 2 < f[0] < bottom - 2]
        if len(group) == 2 and not across:
            continue  # two rules alone are a side bar or a quotation
        if across:  # the rule under the heading shows how far the table reaches
            left, right = min(left, across[0][1]), max(right, across[0][2])
        labels = [] if across else dotted_labels(placed, left, top, bottom)
        if labels:  # row labels dotted out to the first rule are a column of their own, left of it
            left = min(w[0] for w in labels)
            # and so are the figures beyond the last rule, where the page leaves the last column open
            beyond = [w[2] for w, _ in placed if top < (w[1] + w[3]) / 2 < bottom and right <= w[0] < right + (edges[-1] - edges[-2]) * 1.5]
            right = max([right, *beyond])
        region = pdfengine.Rect(left - 3, top - 1, right + 3, bottom + 1)
        inside = [w for w, _ in placed if region.contains(structure.centre(w)) and w[3] - w[1] > 2]
        if len(inside) < 8 or len({w[5:8] for w in inside}) != len(inside):
            continue
        height = median(w[3] - w[1] for w in inside)
        # small print the page does not show: one blank word tells for its line (another may lie over visible text)
        hidden = {w[5:7] for w in inside if w[3] - w[1] <= .7 * height and unseen(page, w)}
        inside = [w for w in inside if w[5:7] not in hidden or w[3] - w[1] > .7 * height]
        inside, folded = fractions_folded(inside, structure.drawn_bars(page), height)
        lines = structure.line_groups(inside, height * .45)
        if len(lines) < 3:
            continue
        # a rule under almost every line makes a full grid, which the other readers handle
        if len(across) > 1:
            parted = sum(any(a['y'] < f[0] < b['y'] for f in across) for a, b in zip(lines, lines[1:]))
            if parted > .6 * (len(lines) - 1):
                continue
        inner = edges[1:-1] if len(edges) >= 3 and not (left < edges[0] - 8) else edges
        # the outer rules are the sides of the table; every rule between them parts two columns
        cut = across[0][0] if across else None
        if stepped:  # the heading is everything above the first dotted row label
            dotted_tops = [w[1] for w in labels or dotted_labels(placed, edges[0], top, bottom) if re.search(r'[.\u2026\ufffd]$', w[4])]
            cut = min(dotted_tops, default=cut)
        head = [l for l in lines if cut is not None and l['y'] < cut] or lines[:1]
        while stepped and len(head) > 1 and group_name(head[-1], inner, upright, height):
            head = head[:-1]  # a title over the first rows, not part of the column headings
        body = [l for l in lines if l not in head]
        def one_row(l):
            # a single run of words crossing the column rules, between horizontal rules, is a group name
            if stepped and group_name(l, inner, upright, height) or len(across) > 1 and len(structure.runs_of(l['items'], height)) == 1 and len(l['items']) > 1 \
                    and any(min(w[0] for w in l['items']) < e < max(w[2] for w in l['items']) for e in inner):
                return [structure.clean(' '.join(w[4] for w in sorted(l['items'], key=lambda w: w[0])))] + [''] * len(inner)
            return cells_of(l['items'], inner, height)
        # figures side by side inside one cell mean the rules do not part every column of the table
        crowded = sum(any(sum(bool(re.fullmatch(r'[-+(]?\d[\d.,]*%?\)?', t)) for t in c.split()) >= 2 and not SUM.search(c)  # "(5000 - 20) = 4980" is one cell
                          for c in cells_of(l['items'], inner, height)[1:]) for l in body)
        if crowded > .3 * len(body):
            continue
        # lines between two rules whose first cell is written on one line only are the lines of one row
        # (a label set halfway down a cell of several lines)
        cuts = sorted(f[0] for f in across)
        def band(l):
            return sum(l['y'] > c for c in cuts)
        if labels:
            body = unwrapped(body, inner, height)
        grouped = []
        for l in body:
            if grouped and band(grouped[-1][0]) == band(l):
                grouped[-1].append(l)
            else:
                grouped.append([l])
        rows = []
        for group in grouped:
            parts = [one_row(l) for l in group]
            for l, p in zip(group, parts):
                if l.get('lead'):
                    p[0] = structure.clean(l['lead'] + ' ' + p[0])
            if len(cuts) > 1 and len(parts) > 1 and sum(bool(p[0]) for p in parts) == 1 and one_row_each([p for p in parts if any(p[1:])]):
                label = next(p[0] for p in parts if p[0])
                rows += [[label, *p[1:]] for p in parts if any(p[1:])]  # a label over several figure rows: one row per line, label repeated
            elif len(cuts) > 1 and len(parts) > 1 and sum(bool(p[0]) for p in parts) == 1:
                rows.append([structure.clean(' '.join(p[i] for p in parts if p[i])) for i in range(len(parts[0]))])
            else:
                rows += parts
        # a line with nothing in the first column continues the cell above it
        merged = []
        for row in rows:
            before = merged[-1] if merged else None
            if before and not row[0] and before[0] and sum(bool(c) for c in row[1:]) >= 2 \
                    and sum(bool(c) for c in row[1:]) == sum(bool(c) for c in before[1:]) \
                    and all(re.search(r'\d', c) for c in row[1:] if c):
                # a second printed line that fills the same columns with figures is another row under the same label
                merged.append([before[0], *row[1:]])
            elif merged and not row[0] and any(row[1:]):
                merged[-1] = [structure.clean(' '.join(p for p in (a, b) if p)) for a, b in zip(merged[-1], row)]
            else:
                merged.append(row)
        rows = merged
        columns = len(inner) + 1
        # a row of one run in the first column, between the rules, names the group of rows below it
        sections = [r for r in rows if r[0] and not any(r[1:]) and (len(across) > 1 or labels)]
        counted = [r for r in rows if r not in sections]
        if len(counted) < 2 or sum(bool(c) for r in counted for c in r) < .85 * len(counted) * columns:
            continue
        def header_of(lines, beside):
            heads = [head_cells(l['items'], inner, height, beside) for l in lines]
            return [structure.clean(' '.join(h[i] for h in heads if h[i])) for i in range(columns)]
        header = header_of(marks_joined(head, height) if stepped else head, rules)
        found.append({'header': header, 'rows': rows, 'bbox': list(region), 'words': {w[5:8] for w in inside} | folded,
                      'covered': False, 'fractions': len(folded), 'rule': True, **({'stepped': True, 'unspread': header_of(head, ())} if stepped else {})})
    return found


def stepped_rules(placed, uprights):
    """(first rule, rules) for tables whose column rules end together but start at different heights.

    Under nested headings, the rule between two sub-columns starts lower than the rule between their groups.
    Such a set is believed only where leader dots run the row labels out to the first rule.
    """
    found, taken = [], set()
    for first in sorted(uprights, key=lambda u: u[1]):
        if id(first) in taken:
            continue
        group = [u for u in uprights if abs(u[2] - first[2]) <= 4 and id(u) not in taken]
        if len(group) < 4 or max(u[1] for u in group) - min(u[1] for u in group) <= 4:
            continue
        if not dotted_labels(placed, min(u[0] for u in group), max(u[1] for u in group), first[2]):
            continue
        taken.update(id(u) for u in group)
        found.append((first, group))
    return found


def dotted_labels(placed, edge, top, bottom):
    """The words of row labels left of a table's first rule, when at least three of them are dotted out to it."""
    left = [w for w, _ in placed if top < (w[1] + w[3]) / 2 < bottom and w[2] <= edge + 2 and w[4].strip()]
    ends = [w for w in left if edge - w[2] <= 12 and re.search(r'[.\u2026\ufffd]{4,}$|^\ufffd$', w[4])]
    return left if len(ends) >= 3 else []


def unwrapped(lines, inner, height):
    """A label written over several lines, each indented past its first, with the figures on the last: one line."""
    joined, waiting = [], []
    for l in lines:
        items = sorted(l['items'], key=lambda w: w[0])
        only_label = items[-1][2] <= inner[0] and not re.search(r'[.\u2026\ufffd]{4,}$|:$', items[-1][4])
        if waiting and items[0][0] <= waiting[0][0] + 1:
            joined += [w[1] for w in waiting]  # not indented past the first line: the lines before stand alone
            waiting = []
        if only_label:
            waiting.append((items[0][0], l))
            continue
        if waiting:
            l = dict(l, lead=' '.join(w[4] for _, part in waiting for w in sorted(part['items'], key=lambda w: w[0])))
            waiting = []
        joined.append(l)
    return joined + [w[1] for w in waiting]


def one_row_each(parts):
    """True when every printed line fills the same columns beyond the first, each cell with a figure: separate rows, not one wrapped cell."""
    filled = [sum(bool(c) for c in p[1:]) for p in parts]
    return len(parts) > 1 and filled[0] >= 2 and len(set(filled)) == 1 and all(re.search(r'\d', c) for p in parts for c in p[1:] if c)


def zebra_tables(page, placed, fills, drawings):
    """Tables with no lines: fill bars behind alternate rows, columns from the gaps between words."""
    found = []
    seen = set()
    for first in fills:
        key = (round(first.x0 / 2), round(first.x1 / 2))
        if key in seen:
            continue
        group = sorted((r for r in fills if abs(r.x0 - first.x0) <= 2 and abs(r.x1 - first.x1) <= 2), key=lambda r: r.y0)
        seen.add(key)
        if len(group) < 2 or any(abs(r.height - group[0].height) > 1 for r in group):
            continue
        pitches = [b.y0 - a.y0 for a, b in zip(group, group[1:])]
        pitch = min(pitches)
        if pitch <= 0 or any(abs(p - pitch) > 1.5 and abs(p / pitch - round(p / pitch)) > .08 for p in pitches):
            continue
        height_row = group[0].height
        # rows sit one band apart: a shaded band, a plain row, a shaded band...; or shaded bands touch
        row_h = height_row if pitch > 1.3 * height_row else pitch
        top = group[0].y0 - (2 * height_row if pitch > 1.3 * height_row else 0)
        bottom = group[-1].y1 + (2 * height_row if pitch > 1.3 * height_row else 0)
        if pitch > 1.3 * height_row and abs(pitch - 2 * height_row) > .35 * height_row:
            continue
        region = pdfengine.Rect(first.x0 - 1, top, first.x1 + 1, bottom)
        inside = [w for w, _ in placed if region.contains(structure.centre(w)) and w[3] - w[1] > 2]
        if len(inside) < 9 or len({w[5:8] for w in inside}) != len(inside):
            continue
        # other shapes in the region (bars, markers, curves) make it a figure, not a table
        shapes = [d for d in drawings if d['rect'].intersects(region) and d['rect'].width > 1.5 and d['rect'].height > 1.5
                  and not any(abs(d['rect'].y0 - b.y0) <= 1 and abs(d['rect'].y1 - b.y1) <= 1 for b in group)]
        if len(shapes) > len(group) * 4 + 4:
            continue
        height = median(w[3] - w[1] for w in inside)
        lines = structure.line_groups(inside, height * .45)
        # a note or footnote under the last row (one run of words) is not part of the table
        def single(line):
            return len(structure.runs_of(line['items'], height)) == 1
        while len(lines) > 4 and single(lines[-1]) and not any(single(l) for l in lines[1:3]):
            gone = lines.pop()
            inside = [w for w in inside if w not in gone['items']]
        while len(lines) > 4 and single(lines[0]) and not any(single(l) for l in lines[1:3]):
            gone = lines.pop(0)
            inside = [w for w in inside if w not in gone['items']]
        rows_expected = round((bottom - top) / row_h) + 1
        if len(lines) < (4 if len(group) > 2 else 5) or len(lines) > rows_expected + 1:
            continue
        runs = structure.runs_of(inside, height)
        x0, x1 = int(min(r[0] for r in runs)), int(max(r[2] for r in runs)) + 1
        crossing = len(lines) // 10
        spans = []
        for x in range(x0, x1 + 1):
            if sum(any(w[0] <= x <= w[2] for w in l['items']) for l in lines) > crossing:
                if spans and x - spans[-1][1] <= max(1, height * .6):
                    spans[-1][1] = x
                else:
                    spans.append([x, x])
        if not 2 <= len(spans) <= 12:
            continue
        edges = [(a[1] + b[0]) / 2 for a, b in zip(spans, spans[1:])]
        rows = [cells_of(l['items'], edges, height) for l in lines]
        if sum(bool(c) for r in rows for c in r) < .9 * len(rows) * len(spans):
            continue
        # a table of words (not a list of one label and its text) reads as columns of short cells
        if any(len(c) > 60 for r in rows for c in r):
            continue
        region = pdfengine.Rect(region.x0, min(w[1] for w in inside) - 2, region.x1, max(w[3] for w in inside) + 2)
        found.append({'header': rows[0], 'rows': rows[1:], 'bbox': list(region), 'words': {w[5:8] for w in inside},
                      'covered': False, 'fractions': 0, 'rule': True})
    return found


def corner_tables(page, placed, upright, flat):
    """A table with one vertical rule (after the row labels) and one horizontal rule (under the heading); columns from the gaps between words."""
    found = []
    uprights = [u for u in joined_uprights(upright) if 20 < u[2] - u[1] < 250]
    for u in uprights:
        x, top, bottom = u
        across = [f for f in flat if top + 2 < f[0] < bottom - 2 and f[1] <= x - 20 and f[2] >= x + 20]
        if len(across) != 1:
            continue
        cut = across[0][0]
        left, right = across[0][1], across[0][2]
        if any(v is not u and abs(v[0] - x) > 3 and left - 3 <= v[0] <= right + 3 and v[1] < bottom and v[2] > top for v in uprights):
            continue  # more than one rule beside it: a grid or a chart
        region = pdfengine.Rect(left - 3, top - 1, right + 3, bottom + 1)
        inside = [w for w, _ in placed if region.contains(structure.centre(w)) and w[3] - w[1] > 2]
        if len(inside) < 8 or len({w[5:8] for w in inside}) != len(inside):
            continue
        height = median(w[3] - w[1] for w in inside)
        lines = structure.line_groups(inside, height * .45)
        if len(lines) < 3:
            continue
        crossing = len(lines) // 10
        spans = []
        for xx in range(int(left), int(right) + 2):
            if sum(any(w[0] <= xx <= w[2] for w in l['items']) for l in lines) > crossing:
                if spans and xx - spans[-1][1] <= max(1, height * .6):
                    spans[-1][1] = xx
                else:
                    spans.append([xx, xx])
        if not 2 <= len(spans) <= 8 or not any(a[1] < x < b[0] for a, b in zip(spans, spans[1:])):
            continue
        edges = [(a[1] + b[0]) / 2 for a, b in zip(spans, spans[1:])]
        head = [l for l in lines if l['y'] < cut]
        body = [l for l in lines if l['y'] > cut]
        if not head or len(body) < 2:
            continue
        rows = [cells_of(l['items'], edges, height) for l in body]
        if sum(bool(c) for r in rows for c in r) < .9 * len(rows) * len(spans):
            continue
        if any(len(c) > 60 for r in rows for c in r):
            continue
        heads = [head_cells(l['items'], edges, height) for l in head]
        header = [structure.clean(' '.join(h[i] for h in heads if h[i])) for i in range(len(spans))]
        found.append({'header': header, 'rows': rows, 'bbox': list(region), 'words': {w[5:8] for w in inside},
                      'covered': False, 'fractions': 0, 'rule': True})
    return found


def leader_tables(page, placed):
    """A list of row labels dotted out to a figure in a column of its own (a citation and its control number): each
    block of such rows, with its heading, is a two-column table. A block needs eight rows whose labels are one or two
    words, whose figures are one or two words and start at one edge."""
    words = [w for w, _ in placed if w[4].strip()]
    if len({w[5:8] for w in words}) != len(words):
        return []
    dots = lambda w: len(w[4]) >= 3 and set(w[4]) <= set('.\u2026\u00b7')
    entries, dotted = [], []
    for line in structure.line_groups(words, 2.5):
        items = sorted(line['items'], key=lambda w: w[0])
        if any(dots(w) for w in items):
            dotted.append((line['y'], items[0][0]))
        for i, w in enumerate(items):
            if not dots(w):
                continue
            height = w[3] - w[1]
            label, k = [], i - 1
            while k >= 0 and not dots(items[k]) and (not label or label[0][0] - items[k][2] <= 1.5 * height):
                label.insert(0, items[k])
                k -= 1
            figure, k = [], i + 1
            while k < len(items) and not dots(items[k]) and (not figure and items[k][0] - w[2] <= 12 * height
                                                              or figure and items[k][0] - figure[-1][2] <= 1.5 * height):
                figure.append(items[k])
                k += 1
            if 1 <= len(label) <= 2 and 1 <= len(figure) <= 2:
                entries.append({'label': label, 'dots': w, 'figure': figure, 'y': line['y'], 'height': height})
    entries.sort(key=lambda e: (round(e['label'][0][0] / 4), e['y']))
    blocks, current = [], []
    for e in entries:
        if current and (abs(e['label'][0][0] - current[-1]['label'][0][0]) > 3 or e['y'] - current[-1]['y'] > 3 * e['height']
                        or abs(e['figure'][0][0] - current[-1]['figure'][0][0]) > 3):
            blocks.append(current)
            current = []
        current.append(e)
    blocks.append(current)
    found = []
    for block in blocks:
        if len(block) < 8:
            continue
        ys = {e['y'] for e in block}
        if any(block[0]['y'] < y < block[-1]['y'] and y not in ys and abs(x - block[0]['label'][0][0]) < 60 for y, x in dotted):
            continue  # a list whose other entries are longer than the table allows is a contents list, kept as it was read
        height = median(e['height'] for e in block)
        pitch = median(b['y'] - a['y'] for a, b in zip(block, block[1:]))
        left = min(e['label'][0][0] for e in block)
        right = max(e['figure'][-1][2] for e in block)
        cut = max(e['dots'][2] for e in block)
        top = block[0]['y'] - height / 2
        used = {w[5:8] for e in block for w in [*e['label'], e['dots'], *e['figure']]}
        head = [w for w in words if w[5:8] not in used and left - 3 <= w[0] and w[2] <= right + 3
                and top - 3.2 * pitch <= w[1] and w[3] <= top + 2]
        if not any((w[0] + w[2]) / 2 > cut for w in head) or any(dots(w) for w in head):
            head = []  # a title over the labels alone, or other entries of the list, is no column heading
        used |= {w[5:8] for w in head}
        heads = [[w for w in line['items'] if (w[0] + w[2]) / 2 <= cut] for line in structure.line_groups(head, height * .6)]
        tails = [[w for w in line['items'] if (w[0] + w[2]) / 2 > cut] for line in structure.line_groups(head, height * .6)]
        join = lambda parts: structure.clean(' '.join(w[4] for part in parts for w in sorted(part, key=lambda w: w[0])))
        rows = [[' '.join(w[4] for w in e['label']), ' '.join(w[4] for w in e['figure'])] for e in block]
        bottom = max(e['y'] for e in block) + height
        found.append({'header': [join(heads), join(tails)], 'rows': rows,
                      'bbox': [left - 3, top - 3.2 * pitch if head else top, right + 3, bottom],
                      'words': used, 'covered': False, 'fractions': 0, 'rule': True, 'leaders': True})
    return found


def loose_tables(page, placed, drawings):
    """A small table with no rules at all: three or more consecutive rows whose cells are short and set apart by wide gaps,
    with the cells of the rows over one another in columns. The lines above the rows that are headings (cells too) join
    the table. Prose, whose words are spaced alike, and columns of prose, whose runs are long, never qualify, and
    neither does text among drawn shapes (the labels of a figure)."""
    words = [w for w, _ in placed if w[4].strip()]
    if len({w[5:8] for w in words}) != len(words) or len(words) < 12:
        return []
    height = median(w[3] - w[1] for w in words)
    fonts = [sp for b in page.get_text('dict')['blocks'] for ln in b.get('lines', []) for sp in ln['spans'] if sp['text'].strip()]
    main_size = median(sp['size'] for sp in fonts) if fonts else 0
    lines = []
    for line in structure.line_groups(words, height * .45):
        items = sorted(line['items'], key=lambda w: w[0])
        runs = []
        for w in items:
            if runs and w[0] - runs[-1]['x1'] <= .8 * height:
                runs[-1]['items'].append(w)
                runs[-1]['x1'] = max(runs[-1]['x1'], w[2])
            else:
                runs.append({'x0': w[0], 'x1': w[2], 'items': [w]})
        lines.append({'y': line['y'], 'runs': runs, 'items': items})
    small = lambda l: all(len(r['items']) <= 4 and r['x1'] - r['x0'] <= 25 * height for r in l['runs'])
    body = lambda l: len(l['runs']) >= 3 and small(l)
    found, i = [], 0
    while i < len(lines):
        if not body(lines[i]):
            i += 1
            continue
        j = i
        while j + 1 < len(lines) and body(lines[j + 1]) and lines[j + 1]['y'] - lines[j]['y'] <= 2.2 * height:
            j += 1
        block = lines[i:j + 1]
        i = j + 1
        if len(block) < 3:
            continue
        spans = sorted((r['x0'], r['x1']) for l in block for r in l['runs'])
        columns = [list(spans[0])]
        for a, b in spans[1:]:
            if a <= columns[-1][1] + 1:
                columns[-1][1] = max(columns[-1][1], b)
            else:
                columns.append([a, b])
        if not 3 <= len(columns) <= 12:
            continue
        if any(r['items'][-1][4].endswith(('=', '\u2248', '\u2261', '\u2192', '<', '>')) for l in block for r in l['runs'][:-1]):
            continue  # a matrix or array beside its relation sign (A = ...) is a displayed formula, not a table
        gaps = [b[0] - a[1] for a, b in zip(columns, columns[1:])]
        if max(gaps) > max(30, 2.5 * median(gaps)):
            continue  # a gutter far wider than the others: two tables side by side, which the other readers split
        # a grid of words is columns of text; the cells of a table with no rules are figures (a lone dash is a blank figure)
        cells = [' '.join(w[4] for w in r['items']) for l in block for r in l['runs'][1:]]
        if sum(bool(re.search(r'\d', c)) or c in ('-', '\u2013', '\u2014') for c in cells) < .8 * len(cells):
            continue
        where = lambda r: max(range(len(columns)), key=lambda c: min(r['x1'], columns[c][1]) - max(r['x0'], columns[c][0]))
        if any(len({where(r) for r in l['runs']}) < len(l['runs']) or len(l['runs']) < len(columns) - 1 for l in block):
            continue
        head, k = [], lines.index(block[0]) - 1
        while k >= 0 and len(head) < 3 and block[0]['y'] - lines[k]['y'] <= 2.2 * height * (len(head) + 1) \
                and lines[k]['y'] - (lines[k - 1]['y'] if k else -99) > 0 and len(lines[k]['runs']) >= 2 and small(lines[k]) \
                and not any(r['items'][-1][4].endswith('.') and len(r['items']) > 2 for r in lines[k]['runs']):
            head.insert(0, lines[k])
            k -= 1
        used = {w[5:8] for l in [*head, *block] for w in l['items']}
        box = pdfengine.Rect(min(w[0] for l in [*head, *block] for w in l['items']) - 3, min(w[1] for l in [*head, *block] for w in l['items']) - 3,
                             max(w[2] for l in [*head, *block] for w in l['items']) + 3, max(w[3] for l in [*head, *block] for w in l['items']) + 3)
        if any(d['rect'].x0 <= box.x1 and d['rect'].x1 >= box.x0 and d['rect'].y0 <= box.y1 and d['rect'].y1 >= box.y0
               and not (d['rect'].height <= 1.5 and d['rect'].width >= 20) for d in drawings):
            continue  # words among drawn shapes (anything but a horizontal rule) are the labels of a figure
        if any(sp['size'] < .85 * main_size and box.x0 <= sp['bbox'][0] <= box.x1 and box.y0 <= sp['bbox'][1] <= box.y1 for sp in fonts):
            continue  # a raised or lowered mark in a cell: the other readers place it, this one cannot
        def row(l):
            cells = [''] * len(columns)
            for r in l['runs']:
                c = where(r)
                cells[c] = (cells[c] + ' ' + ' '.join(w[4] for w in r['items'])).strip()
            return cells
        rows = [row(l) for l in [*head, *block]]
        header, data = rows[0], rows[1:]
        everything = [w for l in [*head, *block] for w in l['items']]
        found.append({'header': header, 'rows': data,
                      'bbox': [min(w[0] for w in everything) - 2, min(w[1] for w in everything) - 1,
                               max(w[2] for w in everything) + 2, max(w[3] for w in everything) + 1],
                      'words': used, 'covered': False, 'fractions': 0, 'rule': True, 'loose': True})
    return found


def label_tables(page, placed, flat):
    """A narrow column of row labels beside a column of running text, the rows parted by rules of one width
    (a prompt and its answer, a sentence and its translations): each band between two rules is one row."""
    words = [w for w, _ in placed if w[4].strip() and w[3] - w[1] > 2]
    if len({w[5:8] for w in words}) != len(words):
        return []
    widths = {}
    for y, x0, x1 in flat:
        if x1 - x0 >= .4 * page.rect.width:
            key = next((k for k in widths if abs(k[0] - x0) <= 3 and abs(k[1] - x1) <= 3), (x0, x1))
            widths.setdefault(key, set()).add(round(y, 1))
    found = []
    for (left, right), ys in widths.items():
        ys = sorted(ys)
        def gaps(inside):
            spans = []
            height = median(w[3] - w[1] for w in inside)
            for a, b in sorted((w[0], w[2]) for w in inside):
                if spans and a - spans[-1][1] < height:
                    spans[-1][1] = max(spans[-1][1], b)
                else:
                    spans.append([a, b])
            return spans

        runs, current = [], []
        for top, bottom in zip(ys, ys[1:]):
            if bottom - top <= 2:
                continue
            inside = [w for w in words if top < (w[1] + w[3]) / 2 < bottom and left - 3 <= w[0] and w[2] <= right + 3]
            spans = gaps(inside) if inside else []
            if len(spans) >= 2 and spans[0][1] - left <= .3 * (right - left):
                current.append((top, bottom, inside))
            else:  # a caption, a heading or the space between two tables: the rows stop here
                runs.append(current)
                current = []
        runs.append(current)
        for bands in runs:
            if len(bands) < 3:
                continue
            everything = [w for _, _, inside in bands for w in inside]
            height = median(w[3] - w[1] for w in everything)
            spans = gaps(everything)
            if len(spans) != 2 or spans[0][1] - left > .3 * (right - left) or spans[1][1] - spans[1][0] < .5 * (right - left):
                continue
            split = (spans[0][1] + spans[1][0]) / 2
            cells = []
            for _, _, inside in bands:
                parts = [[w for w in inside if w[2] < split], [w for w in inside if w[0] > split]]
                cells.append([[structure.line_groups(part, height * .45) if part else []][0] for part in parts])
            if any(not label or not text or sum(len(l['items']) for l in label) > 4 for label, text in cells):
                continue
            if max(len(text) for _, text in cells) < 3:
                continue  # short cells all through: an ordinary table, left to the other readers
            read = lambda lines: structure.clean(' '.join(' '.join(w[4] for w in sorted(l['items'], key=lambda w: w[0]))
                                                          for l in lines))
            rows = [[read(label), read(text)] for label, text in cells]
            found.append({'header': rows[0], 'rows': rows[1:],
                          'bbox': [left - 3, bands[0][0] - 1, right + 3, bands[-1][1] + 1],
                          'words': {w[5:8] for w in everything}, 'covered': False, 'fractions': 0, 'rule': True})
    return found


def page_number_lists(page, placed):
    """A contents list with no dotted leaders: entries on the left and their page numbers in one column on the right.
    Read column by column the numbers come loose from their entries, so it is kept as a two-column table. The numbers
    must end at one edge and never decrease, which the figures of an ordinary table rarely do."""
    words = [w for w, _ in placed if w[4].strip()]
    if len({w[5:8] for w in words}) != len(words):
        return []
    roman = re.compile(r'[ivxl]{1,6}')
    blocks, current, wrapped, dotted = [], [], None, []
    for line in structure.line_groups(words, 2.5):
        everything = sorted(line['items'], key=lambda w: w[0])
        # a dotted leader between an entry and its number is part of neither
        items = [w for w in everything if not set(w[4]) <= set('.\u2026\u00b7\ufffd')] or everything
        led = len(everything) - len(items) >= 1 and sum(len(w[4]) for w in everything if w not in items) >= 3
        last = items[-1]
        height = last[3] - last[1]
        # some typesetters run the dots on to the last word of the title
        led = led or len(items) > 1 and bool(re.search(r'\.{4,}$', items[-2][4]))
        if led:
            dotted.append((line['y'], height))
        entry = None
        if len(items) > 1 and (re.fullmatch(r'\d{1,4}', last[4]) or roman.fullmatch(last[4])) \
                and (led or last[0] - items[-2][2] >= 2 * height) and any(c.isalpha() for w in items[:-1] for c in w[4]):
            entry = {'items': items, 'all': everything, 'led': led, 'left': items[0][0], 'y': line['y'],
                     'height': height, 'right': last[2], 'before': [],
                     'page': int(last[4]) if last[4].isdigit() else None}
        # the first line of a title that wraps: it runs far towards the numbers and the entry under it ends it
        if wrapped and entry and entry['led'] and entry['y'] - wrapped[1] <= 1.7 * entry['height'] \
                and entry['left'] >= wrapped[0][0][0] - 2:
            entry['before'] = wrapped[0]
        wrapped = None
        if not entry and current and current[-1]['led'] and last[2] >= current[-1]['right'] - .25 * page.rect.width \
                and last[2] <= current[-1]['right'] + 4 and line['y'] - current[-1]['y'] <= 2.5 * height \
                and any(c.isalpha() for w in items for c in w[4]) and not led and not last[4].isdigit():
            wrapped = (items, line['y'])
            continue
        if current and (not entry or abs(entry['right'] - current[-1]['right']) > 4
                        or entry['y'] - current[-1]['y'] > 4 * height):
            blocks.append(current)
            current = []
        if entry:
            current.append(entry)
    blocks.append(current)
    found = []
    for block in blocks:
        # a running head with its page number stands alone at the top of the page and is not the list's first entry
        if len(block) > 1 and not block[0]['led'] and block[0]['y'] < .12 * page.rect.height \
                and sum(e['led'] for e in block) > len(block) / 2:
            block = block[1:]
        # dotted lines just above or below that the list does not take in: it is only partly read, so leave it as text
        if block and any(0 < block[0]['y'] - y <= 2.5 * h and not block[0]['before'] or 0 < y - block[-1]['y'] <= 2.5 * h
                         for y, h in dotted):
            continue
        numbers = [e['page'] for e in block if e['page'] is not None]
        if len(block) < 8 or len(numbers) < 6 or numbers != sorted(numbers) or len(set(numbers)) < 4:
            continue
        rows = [[re.sub(r'\s*\.{4,}$', '', ' '.join(w[4] for w in e['before'] + e['items'][:-1])), e['items'][-1][4]] for e in block]
        everything = [w for e in block for w in e['before'] + e['all']]
        found.append({'header': rows[0], 'rows': rows[1:],
                      'bbox': [min(w[0] for w in everything) - 3, min(w[1] for w in everything) - 1,
                               max(w[2] for w in everything) + 3, max(w[3] for w in everything) + 1],
                      'words': {w[5:8] for w in everything}, 'covered': False, 'fractions': 0, 'rule': True,
                      'leaders': True, 'contents': True})
    return found


def boxed_grids(page, placed, drawings):
    """A table drawn as one box with no rules inside: short entries that stand in columns under one another, as in a
    chart of letters and their names. Every row must fit the same columns and nothing but words may be drawn in the
    box, which the labels of a figure and the lines of a boxed text do not do."""
    area = abs(page.rect)
    found = []
    for drawing in drawings:
        box = drawing['rect']
        if not any(item[0] == 're' for item in drawing['items']) or box.width < .4 * page.rect.width \
                or box.height < 30 or abs(box) > .5 * area:
            continue
        inner = box + (2, 2, -2, -2)
        if any(d['rect'].x0 < inner.x1 and d['rect'].x1 > inner.x0 and d['rect'].y0 < inner.y1 and d['rect'].y1 > inner.y0
               and d['rect'] != box for d in drawings):
            continue
        words = [w for w, _ in placed if w[4].strip() and box.contains(structure.centre(w))]
        if len(words) < 9 or len({w[5:8] for w in words}) != len(words):
            continue
        rows = []
        for line in structure.line_groups(words, 4):
            runs = []
            for w in sorted(line['items'], key=lambda w: w[0]):
                if runs and w[0] - runs[-1][-1][2] < .6 * (w[3] - w[1]):
                    runs[-1].append(w)
                else:
                    runs.append([w])
            rows.append(runs)
        if len(rows) < 3:
            continue
        centre = lambda run: (run[0][0] + run[-1][2]) / 2
        columns = []
        for x in sorted(centre(run) for runs in rows for run in runs):
            if columns and x - columns[-1][-1] <= 8:
                columns[-1].append(x)
            else:
                columns.append([x])
        if len(columns) < 4:
            continue
        cells = []
        for runs in rows:
            row = [''] * len(columns)
            for run in runs:
                k = next(i for i, column in enumerate(columns) if column[0] <= centre(run) <= column[-1])
                text = ' '.join(w[4] for w in run)
                if row[k] or len(run) > 4 or len(text) > 30 or text.endswith(('.', ':', ';')):
                    row = None
                    break
                row[k] = text
            if row is None:
                break
            cells.append(row)
        if len(cells) != len(rows) or sum(map(bool, (c for row in cells for c in row))) < .75 * len(cells) * len(columns):
            continue
        found.append({'header': cells[0], 'rows': cells[1:], 'bbox': list(box), 'words': {w[5:8] for w in words},
                      'covered': False, 'fractions': 0, 'rule': True, 'loose': True})
    return found


FIGURE = re.compile(r'[-+\u2212~<>$\u00a3\u20ac(]*\d')
VALUE = re.compile(r'[-+\u2212~<>$\u00a3\u20ac(]*\d|[-\u2013\u2014]$')


def ruled_stretches(page, flat):
    """Runs of three or more horizontal rules of one width, as (left, right, [heights]); pieces on one line are joined."""
    lines = []
    for y, x0, x1 in sorted(flat):
        near = next((l for l in reversed(lines) if y - l[0] <= 1.5 and x0 <= l[2] + 4 and x1 >= l[1] - 4), None)
        if near:
            near[1], near[2] = min(near[1], x0), max(near[2], x1)
        else:
            lines.append([y, x0, x1])
    runs = []
    for y, x0, x1 in sorted(lines):
        if x1 - x0 <= 100:
            continue
        for run in runs:
            if abs(run[0] - x0) <= 3 and abs(run[1] - x1) <= 3 and y - run[2][-1] <= page.rect.height * .6:
                if y - run[2][-1] > 3:  # a double rule is one rule
                    run[2].append(y)
                break
        else:
            runs.append([x0, x1, [y]])
    return [r for r in runs if len(r[2]) >= 3]


def gutters(lines, left, right, height, upright):
    """The x positions that part the columns: white space (or a vertical rule) that the lines do not cross."""
    least = height * (.55 if len(lines) >= 5 else .9)
    crossing = len(lines) // 12
    found, start, x = [], None, left
    while x <= right:
        if sum(any(w[0] < x < w[2] for w in line) for line in lines) <= crossing:
            start = x if start is None else start
        elif start is not None:
            if start > left and (x - start >= least or any(start - 1 <= u <= x + 1 for u in upright)):
                found.append((start + x) / 2)
            start = None
        x += .5
    return found


def anchored(grouped, band, height):
    """Lines holding only labels, set half a line from a line of values (a label centred over two lines), join it."""
    parts = [p for g in grouped for p in g]
    width = len(parts[0]) if parts else 0
    values = [sum(bool(c) for c in p[1:]) * 2 >= width - 1 and any(FIGURE.match(c) for c in p[1:]) for p in parts]
    if width < 3 or len(parts) != len(band) or not any(values):
        return grouped
    at = [sum((w[1] + w[3]) / 2 for w in line) / len(line) for line in band]
    home = {}
    for i, part in enumerate(parts):
        if values[i] or sum(bool(c) for c in part) > 2 or any(FIGURE.match(c) for c in part):
            continue
        near = min((j for j, v in enumerate(values) if v), key=lambda j: abs(at[j] - at[i]))
        if abs(at[near] - at[i]) < height * .9:
            home[i] = near
    return [[parts[j] for j in range(len(parts)) if home.get(j, j) == i] for i in range(len(parts)) if i not in home]


def rows_between_rules(page, placed, upright, flat):
    """Tables set between horizontal rules, each row kept whole.

    Where rules part most rows, what stands between two rules is one row, however many lines its cells run to.
    Otherwise a printed line is a row, and a line that starts no new row runs its cells on from the one above.
    Columns are the white space that the lines below the heading leave open.
    """
    result = []
    slanted = None
    for left, right, ys in ruled_stretches(page, flat):
        if slanted is None:
            slanted = slanted_lines(page)
        region = pdfengine.Rect(left - 3, ys[0], right + 3, ys[-1])
        inside = [w for w, _ in placed if region.contains(structure.centre(w)) and w[3] - w[1] > 2]
        if len(inside) < 6 or len({w[5:8] for w in inside}) != len(inside):
            continue
        height = median(w[3] - w[1] for w in inside)
        # a power of ten would be flattened into its cell, and a stacked fraction parted over two rows
        region = pdfengine.Rect(left - 3, ys[0], right + 3, ys[-1])
        if raised_power(structure.math_chars(page), region) \
                or any(region.contains(pdfengine.Point((bar[0] + bar[1]) / 2, bar[2]))
                       for bar, _, _ in structure.stacked_cells(page, [w for w, _ in placed])):
            continue
        for stretch in between_prose(inside, ys, height, right - left):
            table = stretch_table(inside, stretch, left, right, height, upright, slanted)
            if table:
                result.append(table)
    return result


def slanted_lines(page):
    """Lines written at a slant, as column headings often are: (box, x just past the lower end, text)."""
    out = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            across, down = line.get('dir', (1, 0))
            if abs(across) < .2 or abs(down) < .2 or not line['spans']:
                continue
            box, step = line['bbox'], line['spans'][0]['size'] * 1.5
            # rising text starts at its lower end, falling text stops there
            foot = line['spans'][0]['origin'][0] + step if down < 0 else box[2] - step
            out.append((box, foot, structure.clean(''.join(s['text'] for s in line['spans']))))
    return out


def raised_power(chars, region):
    """True when a smaller character stands raised just after a printed 10."""
    inside = [c for c in chars if region.contains(structure.centre(c[0])) and c[1].strip()]
    return any(
            c[2] < zero[2] * .8 and abs(c[0].x0 - zero[0].x1) < zero[2] * .2 and zero[2] * .15 < zero[3][1] - c[3][1] < zero[2]
            and any(one[1] == '1' and abs(one[0].x1 - zero[0].x0) < zero[2] * .2 for one in inside)
            for zero in inside if zero[1] == '0' for c in inside if c[1].isdigit() or c[1] in '-+\u2212')


def between_prose(inside, ys, height, width):
    """The stretches of a run of rules that no band of running prose (or a caption) interrupts."""
    stretches, current = [], [ys[0]]
    for a, b in zip(ys, ys[1:]):
        lines = structure.line_groups([w for w in inside if a < structure.centre(w).y < b], height * .45)
        full = sum(len(r) == 1 and len(r[0][4].split()) >= 7 and r[0][2] - r[0][0] > width * .5
                   for r in (structure.runs_of(l['items'], height) for l in lines))
        if lines and (len(lines) >= 3 and full * 4 >= len(lines) * 3
                      or structure.CAPTION_START.match(' '.join(w[4] for w in sorted(lines[0]['items'], key=lambda w: w[0])))
                      and re.match(r'(table|figure|fig)\W*\d', ' '.join(w[4] for w in lines[0]['items']), re.I)):
            stretches.append(current)
            current = [b]
        else:
            current.append(b)
    return [s for s in [*stretches, current] if len(s) >= 3]


def stretch_table(inside, ys, left, right, height, upright, slanted=()):
        """One table from the rules at ys, or None."""
        region = pdfengine.Rect(left - 3, ys[0], right + 3, ys[-1])
        inside = [w for w in inside if ys[0] < structure.centre(w).y < ys[-1]]
        bands = [[w for w in inside if a < structure.centre(w).y < b] for a, b in zip(ys, ys[1:])]
        bands = [[sorted(l['items'], key=lambda w: w[0]) for l in structure.line_groups(band, height * .45)]
                 for band in bands if band]
        if len(bands) < 2 or len(bands[0]) > 4:
            return None
        head, body = bands[0], bands[1:]
        within = [u[0] for u in upright if left + 3 < u[0] < right - 3 and u[1] < ys[-1] - 3 and u[2] > ys[1] + 3]
        if all(any(abs(u[0] - side) <= 4 and u[1] < ys[-1] - 3 and u[2] > ys[0] + 3 for u in upright) for side in (left, right)):
            return None  # ruled on both sides: a grid, which the other readers handle

        def centred_title(line):  # a group name set across the middle of the table
            return len(structure.runs_of(line, height)) == 1 and line[0][0] > left + 12 \
                and abs((line[0][0] + line[-1][2]) / 2 - (left + right) / 2) < (right - left) * .05 \
                and sum(abs(w[0] - line[0][0]) < 1 for band in body for other in band for w in other) == 1  # not a cell set under others
        lines = [l for band in body for l in band if not centred_title(l)]
        if len(lines) < 2:
            return None
        cuts = gutters(lines, left - 3, right + 3, height, within)
        if not 1 <= len(cuts) <= 13:
            return None
        edges = [left - 3, *cuts, right + 3]
        columns = len(edges) - 1

        def column(x):
            return next((i for i in range(columns) if x < edges[i + 1]), columns - 1)

        def cells(line):
            row = [[] for _ in range(columns)]
            if centred_title(line):
                row[0] = [w[4] for w in line]
            else:
                for w in line:
                    row[column((w[0] + w[2]) / 2)].append(w[4])
            return [structure.clean(' '.join(c)) for c in row]

        def joined(rows):
            return [structure.clean(' '.join(r[i] for r in rows if r[i])) for i in range(columns)]

        def own_row(parts):  # lines between two rules that each fill the same columns are rows, not one wrapped cell
            filled = {tuple(bool(c) for c in p) for p in parts}
            if len(parts) > 1 and all(sum(bool(re.search(r'\d', c)) for c in p[1:]) >= 3 for p in parts):
                return True  # every line carries its own figures
            if len(filled) != 1 or not next(iter(filled))[0] or sum(next(iter(filled))) < 2:
                return False
            if any(c[:1].islower() for p in parts[1:] for c in p):
                return False
            if all(all(p) and max(map(len, p[1:])) <= 25 for p in parts):
                return True
            return all(sum(bool(VALUE.match(c)) for c in p[1:]) * 2 > sum(bool(c) for c in p[1:]) for p in parts)
        parted = len(body) >= 4 and len(body) * 4 >= len(lines)  # rules part the rows, not only groups of them
        rows = []
        for band in body:
            parts = [cells(l) for l in band]
            if parted and not own_row(parts):
                rows.append(joined(parts))
                continue
            grouped = []
            for part in parts:
                before = grouped[-1] if grouped else None
                text = [c for c in part if c]
                # a wrapped cell: the line starts no row of its own and continues words in lower case
                if before and not part[0] and all(c[:1].islower() or before[-1][i].endswith(',') for i, c in enumerate(part) if c) \
                        and all(before[-1][i] for i, c in enumerate(part) if c):
                    before.append(part)
                else:
                    grouped.append([part])
            rows += [joined(g) for g in anchored(grouped, band, height)]
        # a heading wider than one column is written over each column it covers
        spread = []
        # A slanted heading reaches across its neighbours: it belongs to the column at its lower end.
        tilted = [t for t in slanted if region.contains(structure.centre(t[0])) and structure.centre(t[0]).y < ys[1]]
        if tilted:
            row = [[] for _ in range(columns)]
            for box, foot, text in sorted(tilted, key=lambda t: t[1]):
                row[column(foot)].append(text)
            spread.append([' '.join(c) for c in row])
        for line in head:
            line = [w for w in line if not any(w[4] in text.split() and pdfengine.Rect(box).contains(structure.centre(w))
                                              for box, _, text in tilted)]
            if not line:
                continue
            row = [[] for _ in range(columns)]
            for run in structure.runs_of(line, height * .4):
                covered = [i for i in range(columns) if run[0] < (edges[i] + edges[i + 1]) / 2 < run[2]]
                for i in covered or [column((run[0] + run[2]) / 2)]:
                    row[i].append(run[4])
            spread.append([' '.join(c) for c in row])
        header = joined(spread)
        counted = [r for r in rows if any(r[1:])]
        if columns == 2 and len(counted) * 2 < len(rows):
            return None  # most lines stand in the first column alone: labels of a chart, not a table
        if sum(bool(re.fullmatch(r'[-+]?\d+\.\d+%?', c)) for c in header) >= 2:
            return None  # a row of figures heads nothing: these rules cover only a part of a table
        if not counted or not any(header) or sum(bool(c) for r in counted for c in r) < .6 * len(counted) * columns:
            return None
        written = [c for r in counted for c in r if c]
        if sum(c[:1].islower() for c in written) > .5 * len(written) \
                and sum(any(ch.isdigit() for ch in c) for c in written) < .2 * len(written):
            return None  # words that run on in lower case are broken prose, not cells
        if columns == 2 and not parted and min(median(len(r[i]) for r in counted) for i in (0, 1)) > 25:
            return None  # two long columns side by side are prose
        if columns == 2 and not any(any(ch.isalnum() for ch in r[0]) for r in counted):
            return None  # bullets and their text: a list
        # prose set in columns, or a page's text between its head and foot rules, is no table
        if median(len(c) for c in written) > 90 or (columns == 2 and median(len(r[0]) for r in counted) > 45):
            return None
        if columns == 2 and not parted and len(head) > 2:
            return None
        return {'header': header, 'rows': rows, 'bbox': list(region), 'words': {w[5:8] for w in inside},
                       'covered': False, 'fractions': 0, 'rule': True, 'between': True, 'parted': parted}


AMOUNT = re.compile(r'\(?[-+\u2212]?[$\u00a3\u20ac]?\(?\d[\d,]*(\.\d+)?\)?%?\)?|[-\u2013\u2014]|N/A')


def shaded_tables(page, placed, fills):
    """Statements set on shaded rows: a label on the left and columns of amounts, read one printed line a row.

    The shading says where the table is. The columns are the places where the amounts of the lines stand one
    under another, so a currency sign, a short rule under a sum or an empty shaded row does not move them.
    """
    bars = [r for r in fills if r.width > page.rect.width * .5]
    if len({round(r.y0) for r in bars}) < 3:
        return []
    left, right = min(r.x0 for r in bars), max(r.x1 for r in bars)
    inside = [w for w, _ in placed if left - 3 <= structure.centre(w).x <= right + 3 and w[3] - w[1] > 2]
    if len(inside) < 12:
        return []
    height = median(w[3] - w[1] for w in inside)
    lines = [sorted(l['items'], key=lambda w: w[0]) for l in structure.line_groups(inside, height * .45)]

    def amounts(line):
        """(the words before the amounts, the amounts) with the currency signs that stand among them."""
        at = len(line)
        while at and (AMOUNT.fullmatch(line[at - 1][4]) or line[at - 1][4] in ('$', '\u00a3', '\u20ac')):
            at -= 1
        return line[:at], line[at:]

    shaded = [any(r.y0 - 1 <= (l[0][1] + l[0][3]) / 2 <= r.y1 + 1 for r in bars) for l in lines]
    tails = [amounts(l) for l in lines]
    spans = []  # where amounts stand, from the lines that hold two or more
    for head, tail in tails:
        figures = [w for w in tail if len(w[4]) > 1 or w[4] not in '$\u00a3\u20ac']
        if len(figures) >= 2:
            for w in figures:
                spans.append([w[0], w[2]])
    columns = []
    for a, b in sorted(spans):
        if columns and a <= columns[-1][1] + 1:
            columns[-1][1] = max(columns[-1][1], b)
            columns[-1][2] += 1
        else:
            columns.append([a, b, 1])
    columns = [c for c in columns if c[2] >= 3]
    if not 2 <= len(columns) <= 8 or columns[0][0] - left < (right - left) * .2:
        return []
    edges = [columns[0][0] - height * 1.5] + [(a[1] + b[0]) / 2 for a, b in zip(columns, columns[1:])]
    # a currency sign stands at the left of its own column, before the middle of the gap
    signs = [w for _, tail in tails for w in tail if w[4] in ('$', '\u00a3', '\u20ac')]
    for i in range(len(edges)):
        low = columns[i - 1][1] if i else columns[0][0] - height * 9
        near = [w[0] for w in signs if low < w[0] < columns[i][0]]
        if near:
            edges[i] = min(edges[i], min(near) - .5) if not i else min(near) - .5

    def row_of(line):
        cells = [[] for _ in range(len(edges) + 1)]
        for w in line:
            cells[sum((w[0] + w[2]) / 2 > e for e in edges)].append(w[4])
        return [structure.clean(' '.join(c)) for c in cells]

    def valued(i):
        head, tail = tails[i]
        figures = [w for w in tail if w[0] > edges[0] and any(ch.isdigit() or ch in '-\u2013\u2014' for ch in w[4])]
        return bool(figures) and all(w[2] <= edges[0] + height for w in head)

    def breaks(i):
        """A line that runs across the columns as a sentence does."""
        line = lines[i]
        return any(a[2] > e - 1 > a[0] and len(line) > 6 for a in line for e in edges[1:]) \
            or len(structure.runs_of(line, height)) == 1 and line[-1][2] > edges[0] + height and len(line) > 6

    found, i = [], 0
    while i < len(lines):
        if not (shaded[i] and valued(i)):
            i += 1
            continue
        first = last = i
        while last + 1 < len(lines) and lines[last + 1][0][1] - lines[last][0][3] < height * 3.5 and not breaks(last + 1):
            last += 1
        while first and lines[first][0][1] - lines[first - 1][0][3] < height * 3.5 and not breaks(first - 1) \
                and not (found and first - 1 <= found[-1][1]):
            first -= 1
        i = last + 1
        # the heading: the lines above the first amounts, up to the last that has words over the label column
        data = next(j for j in range(first, last + 1) if valued(j) and (shaded[j] or any(
            c for c in row_of(lines[j])[:1])))
        # shaded lines of words just above them (a group's name) are rows as well
        data = next((j for j in range(first, data) if shaded[j]), data)
        start = data
        while start > first and all(w[0] > edges[0] - height * 6 for w in lines[start - 1]):
            start -= 1
        while last > data and not (valued(last) or shaded[last]):
            last -= 1
        body = [row_of(lines[j]) for j in range(data, last + 1)]
        rows = [j for j in range(data, last + 1) if valued(j)]
        if len(rows) < 5:
            continue
        # a second column of words (a list of companies with their trade and country) is not one label
        starts = [run[0] for j in rows for run in structure.runs_of(tails[j][0], height)[1:]]
        if any(sum(abs(x - y) < 2 for y in starts) >= max(4, len(rows) / 3) for x in starts):
            continue
        head = []
        for j in range(start, data):
            row = [[] for _ in range(len(edges) + 1)]
            for run in structure.runs_of(lines[j], height * .4):
                # a heading wider than one column is written over each column it covers
                covered = [k + 1 for k, c in enumerate(columns[:len(edges)]) if run[0] < (c[0] + c[1]) / 2 < run[2]]
                for k in covered or [sum((run[0] + run[2]) / 2 > e for e in edges)]:
                    row[k].append(run[4])
            head.append([structure.clean(' '.join(c)) for c in row])
        header = [structure.clean(' '.join(r[k] for r in head if r[k])) for k in range(len(edges) + 1)]
        # "(in millions)" and the like above the heading stay with the page
        if not any(header):
            header = [''] * (len(edges) + 1)
        top = min(w[1] for w in lines[start]) - 1
        bottom = max(w[3] for w in lines[last]) + 1
        words = {w[5:8] for l in lines[start:last + 1] for w in l}
        found.append(({'header': header, 'rows': body, 'bbox': [left - 2, top, right + 2, bottom], 'words': words,
                       'covered': False, 'fractions': 0, 'rule': True, 'shaded': True}, last))
    return [t for t, _ in found]


ACRONYM = re.compile(r'(?=(?:[^A-Z]*[A-Z]){2})[A-Za-z0-9][A-Za-z0-9/&.\u00ae-]{1,11}')


def acronym_lists(page, placed):
    """A list of abbreviations with no lines: the short form at one margin, its meaning at one indent beside it."""
    found = [w for w, _ in placed if w[3] - w[1] > 2]
    if len(found) < 12:
        return []
    height = median(w[3] - w[1] for w in found)
    lines = [sorted(l['items'], key=lambda w: w[0]) for l in structure.line_groups(found, height * .45)]

    def one_run(part):
        """Words that follow each other: nothing from a figures column, a second list or a column of prose."""
        return all(b[0] - a[2] <= height * 1.6 for a, b in zip(part, part[1:]))

    def entry(line):
        return len(line) > 1 and ACRONYM.fullmatch(line[0][4]) and line[1][0] - line[0][2] > height * .8 \
            and one_run(line[1:])

    result, i = [], 0
    while i < len(lines):
        if not entry(lines[i]):
            i += 1
            continue
        left, indent = lines[i][0][0], lines[i][1][0]
        rows, taken, bottom = [], [], lines[i][0][1]
        while i < len(lines) and lines[i][0][1] - bottom < height * 1.2:
            line = lines[i]
            if entry(line) and abs(line[0][0] - left) < 2 and abs(line[1][0] - indent) < 2:
                rows.append([line[0][4], ' '.join(w[4] for w in line[1:])])
            elif rows and abs(line[0][0] - indent) < 2 and one_run(line):  # the meaning runs on to a second line
                rows[-1][1] += ' ' + ' '.join(w[4] for w in line)
            else:
                break
            taken += line
            bottom = max(w[3] for w in line)
            i += 1
        # the meanings are names in words, not figures beside figures
        if len(rows) >= 6 and sum(bool(re.search(r'[a-z]{3}', row[1])) for row in rows) >= .8 * len(rows):
            rows = [[structure.clean(c) for c in row] for row in rows]
            result.append({'header': rows[0], 'rows': rows[1:], 'covered': False, 'fractions': 0, 'rule': True,
                           'bbox': [left - 1, min(w[1] for w in taken) - 1, max(w[2] for w in taken) + 1, bottom + 1],
                           'words': {w[5:8] for w in taken}})
        i += not rows
    return result


def banded_tables(page, placed, drawings):
    upright, flat, fills = pieces(page, drawings)
    area = abs(page.rect)
    fills = [r for r in fills if abs(r & page.rect) < .5 * area]
    ruled = ruled_columns(page, placed, upright, flat)
    try:
        corners = corner_tables(page, placed, upright, flat)
    except Exception:  # an optional reader never costs the page
        corners = []
    corner = [t for t in corners
              if not any(pdfengine.Rect(r['bbox']).intersects(pdfengine.Rect(t['bbox'])) for r in ruled)]
    extra = []
    for reader, arguments in ((zebra_tables, (page, placed, fills, drawings)), (leader_tables, (page, placed)),
                              (page_number_lists, (page, placed)),
                              (boxed_grids, (page, placed, drawings)),
                              (loose_tables, (page, placed, drawings)), (label_tables, (page, placed, flat))):
        try:
            extra += reader(*arguments)
        except Exception:  # a table reader that fails finds no table; the page is read without it
            continue
    return ruled + corner + extra
