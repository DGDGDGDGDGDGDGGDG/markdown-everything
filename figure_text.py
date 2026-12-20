"""Text inside drawn figures: axis titles, tick labels, legends, box and diagram text, rotated labels.

A figure's words reach the page text as scattered fragments: a subscript is its own piece, a rotated axis title is cut
into letters or pieces, and neighbours from other panels are interleaved. Here the drawn objects of a page are grouped
into figure areas, and the text inside each area is rebuilt label by label from its geometry. Where an area carries
almost no text but is clearly drawn (labels outlined as shapes), its picture is handed back for OCR instead.
"""
import re

import pdfengine

MINIMUM_ITEMS = 12  # drawn objects that make up a figure area
MINIMUM_SIDE = 80  # points
SPREAD = 9  # drawn objects this close (points) belong to one figure
LABEL_REACH = 32  # points beyond the drawn area where axis titles and tick labels may stand
OUTLINED_WORDS = 8  # a figure area with fewer words than this has its labels drawn as shapes, if it has any at all


def _boxes(page):
    """Boxes of drawn objects and pictures that could belong to a figure, with each box's weight in drawn items."""
    area = page.rect.width * page.rect.height
    boxes = []
    for d in page.get_drawings():
        r = d['rect']
        if r.width * r.height > .6 * area or (r.width < .5 and r.height < .5):
            continue
        if r.width > .8 * page.rect.width and r.height < 2:  # a page rule
            continue
        boxes.append([r.x0, r.y0, r.x1, r.y1, max(1, len(d['items']))])
    for info in page.get_image_info():
        r = pdfengine.Rect(info['bbox'])
        if 0 < r.width * r.height <= .6 * area and r.width >= 4 and r.height >= 4:
            boxes.append([r.x0, r.y0, r.x1, r.y1, MINIMUM_ITEMS])
    return boxes


def figure_areas(page, avoid=()):
    """Boxes (x0, y0, x1, y1) of the drawn figures on the page; areas lying mostly in a table in `avoid` are left out."""
    boxes = _boxes(page)
    parent = list(range(len(boxes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    order = sorted(range(len(boxes)), key=lambda i: boxes[i][0])
    for a, i in enumerate(order):
        for j in order[a + 1:]:
            if boxes[j][0] > boxes[i][2] + SPREAD:
                break
            if boxes[j][1] <= boxes[i][3] + SPREAD and boxes[j][3] >= boxes[i][1] - SPREAD:
                parent[find(i)] = find(j)
    groups = {}
    for i, b in enumerate(boxes):
        groups.setdefault(find(i), []).append(b)
    areas = []
    for group in groups.values():
        found = _panels(group) or [_hull(group)]
        areas += [a for a in found if _is_figure(*a, sum(b[4] for b in group) if len(found) == 1 else None)]
    return [a for a in areas if not any(_inside(a, t) > .5 for t in avoid)]


def _hull(group):
    return (min(b[0] for b in group), min(b[1] for b in group), max(b[2] for b in group), max(b[3] for b in group))


def _clusters(boxes):
    """Boxes joined into groups where they lie within SPREAD of each other."""
    groups = []
    for b in boxes:
        touching = [g for g in groups if any(b[0] <= o[2] + SPREAD and o[0] <= b[2] + SPREAD
                                             and b[1] <= o[3] + SPREAD and o[1] <= b[3] + SPREAD for o in g)]
        merged = [b]
        for g in touching:
            merged += g
            groups.remove(g)
        groups.append(merged)
    return groups


def _is_figure(x0, y0, x1, y1, items=None):
    return (items is None or items >= MINIMUM_ITEMS) and x1 - x0 >= MINIMUM_SIDE and y1 - y0 >= MINIMUM_SIDE


def _panels(group):
    """Panels of a figure area drawn side by side or stacked: once the frame or backdrop that spans them is set aside,
    the drawn objects fall into separate clusters. Returns None when there is one panel only."""
    hull = _hull(group)
    width, height = hull[2] - hull[0], hull[3] - hull[1]
    inner = [b for b in group if not (b[2] - b[0] >= .85 * width and b[3] - b[1] >= .85 * height)]
    if len(inner) == len(group) and len(group) > 1 or not inner:
        inner = inner or group
    clusters = _clusters(inner)
    real = [_hull(c) for c in clusters if sum(b[4] for b in c) >= MINIMUM_ITEMS]
    real = [r for r in real if _is_figure(*r)]
    return real if len(real) >= 2 else None


def _inside(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return max(w, 0) * max(h, 0) / max((a[2] - a[0]) * (a[3] - a[1]), 1e-9)


def _gap(area, cx, cy):
    """Distance of a point from an area (zero inside it)."""
    return max(area[0] - cx, 0, cx - area[2]) + max(area[1] - cy, 0, cy - area[3])


def _paths(page):
    """Drawn paths as lists of segments ((x0, y0), (x1, y1)), one list per drawing."""
    drawings = []
    for d in page.get_drawings():
        segments = [((i[1].x, i[1].y), (i[2].x, i[2].y)) for i in d['items'] if i[0] == 'l']
        if segments and len(segments) == len(d['items']):
            drawings.append((d, segments))
    return drawings


def drawn_glyphs(page):
    """Letters that a figure draws as small paths instead of text: [(x0, y0, x1, y1, character)].

    A square-root sign is a short tick, a long stroke and an overline, joined into one chain (the overline is the
    top of the box over the radicand); an outlined triangle is a capital delta (a filled one is a marker)."""
    glyphs = []
    singles = []
    for d, segments in _paths(page):
        r = d['rect']
        if len(segments) == 1 and r.width < 12 and r.height < 12:
            singles.append(segments[0])
        elif len(segments) >= 6 and d.get('fill') is not None and 2 <= r.width <= 14 and 2 <= r.height <= 14:
            pts = [p for seg in segments for p in seg]
            hull = _hull_points(pts)
            width, height = r.width, r.height
            apex = [p for p in hull if p[1] <= r.y0 + .15 * height]
            base = [p for p in hull if p[1] >= r.y1 - .15 * height]
            top = (min(p[0] for p in apex) + max(p[0] for p in apex)) / 2 if apex else 0
            if (len(hull) in (3, 4) and 1 <= len(apex) <= 2 and len(base) == 2 and len(hull) == len(apex) + 2
                    and max(p[0] for p in apex) - min(p[0] for p in apex) <= .25 * width
                    and abs(top - (r.x0 + r.x1) / 2) <= .2 * width
                    and abs(min(p[0] for p in base) - r.x0) <= .1 * width and abs(max(p[0] for p in base) - r.x1) <= .1 * width):
                glyphs.append((r.x0, r.y0, r.x1, r.y1, 'Δ'))
    # chains of single strokes: tick, long stroke, overline
    ends = {}
    for seg in singles:
        for index in (0, 1):
            ends.setdefault((round(seg[index][0]), round(seg[index][1])), []).append((seg, index))

    def touching(point, index):
        """Strokes that have their start (index 0) or end (index 1) at the point."""
        found = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for seg, i in ends.get((round(point[0]) + dx, round(point[1]) + dy), []):
                    if i == index and _near(seg[i], point):
                        found.append(seg)
        return found

    for last in singles:
        (ax, ay), (bx, by) = last
        if abs(ay - by) > .3 or bx - ax < 1.5:  # a rightward horizontal stroke
            continue
        for mid in touching((ax, ay), 1):
            if not mid[0][1] > ay + 3:  # starts well below the overline
                continue
            for tick in touching(mid[0], 1):
                if tick[0][1] < mid[0][1] - 1.5 and tick[0][0] <= mid[0][0] + .3:
                    glyphs.append((min(tick[0][0], mid[0][0]), ay, bx, mid[0][1], '√'))
    return glyphs


def _near(a, b, tolerance=.35):
    return abs(a[0] - b[0]) <= tolerance and abs(a[1] - b[1]) <= tolerance


def _hull_points(points):
    """Corner points of the convex hull, collinear points dropped."""
    points = sorted(set((round(x, 2), round(y, 2)) for x, y in points))
    if len(points) < 3:
        return points

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 1e-6:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 1e-6:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _fragments(page, area, margin, others=()):
    """Text lines (x0, y0, x1, y1, text, rotated) whose centre lies in the area grown by the margin; a line nearer to
    one of the other areas belongs to that one."""
    found = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            text = ''.join(s['text'] for s in line['spans'])
            if not text.strip():
                continue
            x0, y0, x1, y1 = line['bbox']
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if area[0] - margin <= cx <= area[2] + margin and area[1] - margin <= cy <= area[3] + margin:
                if any(_gap(o, cx, cy) < _gap(area, cx, cy) for o in others if o != area):
                    continue
                found.append((x0, y0, x1, y1, text, abs(line['dir'][0]) < .5 and abs(line['dir'][1]) > .5, line['dir']))
    return found


def _join(frags, rotated):
    """Join fragments of one label: neighbours along the reading direction whose lines overlap (sub- and superscripts)."""
    labels = []
    if rotated:
        key = lambda f: (-f[3] if f[6][1] < 0 else f[1])  # read bottom to top, or top to bottom when turned the other way
        across = lambda f: ((f[0] + f[2]) / 2, f[3] - f[1], f[2] - f[0])
    else:
        key = lambda f: f[0]
        across = lambda f: ((f[1] + f[3]) / 2, f[2] - f[0], f[3] - f[1])
    for f in sorted(frags, key=key):
        placed = False
        for label in labels:
            last = label[-1]
            size = max(across(f)[2], across(last)[2])
            same = abs(across(f)[0] - across(last)[0]) <= .7 * size
            if rotated:
                gap = (last[1] - f[3]) if f[6][1] < 0 else (f[1] - last[3])
            else:
                gap = f[0] - last[2]
            alike = abs(across(f)[2] - across(last)[2]) <= .15 * size  # no sub- or superscript is the size of its letter
            spaced = last[4][-1:].isspace() or f[4][:1].isspace()
            offset = abs(across(f)[0] - across(last)[0]) > .3 * size
            apart = alike and not spaced and (offset or abs(gap) > .15 * size)  # same-size neighbours are two labels
            if same and not apart and -.6 * size <= gap <= .7 * size:
                label.append(f)
                placed = True
                break
        if not placed:
            labels.append([f])
    result = []
    for label in labels:
        text = ''
        prev = None
        for f in label:
            if prev is not None:
                gap = (prev[1] - f[3]) if rotated and f[6][1] < 0 else (f[1] - prev[3]) if rotated else f[0] - prev[2]
                size = max(f[3] - f[1], prev[3] - prev[1]) if not rotated else max(f[2] - f[0], prev[2] - prev[0])
                small = min(f[3] - f[1], prev[3] - prev[1]) < .8 * max(f[3] - f[1], prev[3] - prev[1]) if not rotated else False
                if gap > (.6 if small else .3) * size and not text.endswith(' ') and not f[4].startswith(' '):  # a subscript hugs its letter
                    text += ' '
            text += f[4]
            prev = f
        text = re.sub(r'\s+', ' ', text).strip()
        if text:
            result.append((min(f[0] for f in label), min(f[1] for f in label), text,
                           max(f[2] for f in label), max(f[3] for f in label)))
    return result


VALUE = re.compile(r'^[+\-\u2212\u2013]?\s?\d[\d.,]*\s?%?$')


def pair_rows(labels, minimum=6):
    """Value labels put back beside the category they belong to, in a chart whose category names stand in one column.

    Bars of different length put their value labels at different distances from the names, so a reader that goes by
    position separates a value from its name. The names that line up on one edge (six or more) are matched with the
    one number on the same row, and the pair is written in the order it stands on the page."""
    names = [l for l in labels if not VALUE.match(l[2].strip())]
    numbers = [l for l in labels if VALUE.match(l[2].strip())]
    columns, taken = [], set()
    for edge in (0, 3):
        for anchor in names:
            group = [l for l in names if abs(l[edge] - anchor[edge]) <= 3 and id(l) not in taken]
            if len(group) >= minimum and id(anchor) not in taken:
                columns.append(group)
                taken.update(id(l) for l in group)
    if not columns or not numbers:
        return labels
    paired, used = {}, set()
    for best in columns:
        found = {}
        for name in best:
            mid, height = (name[1] + name[4]) / 2, name[4] - name[1]
            row = [n for n in numbers if abs((n[1] + n[4]) / 2 - mid) <= .4 * height
                   and (n[3] < name[0] or n[0] > name[3]) and min(abs(n[0] - name[3]), abs(name[0] - n[3])) <= 220]
            if len(row) == 1 and id(row[0]) not in used:
                found[id(name)] = row[0]
        if len(found) >= .6 * len(best):
            paired.update(found)
            used.update(id(n) for n in found.values())
    result = [l for l in labels if id(l) not in used and id(l) not in paired]
    for best in columns:
        for name in best:
            number = paired.get(id(name))
            if number:
                first, second = sorted((name, number), key=lambda l: l[0])
                result.append((first[0], min(name[1], number[1]), first[2] + ' ' + second[2], second[3],
                               max(name[4], number[4])))
    return result


def _with_glyphs(frags, glyphs):
    """Write the drawn letters (square-root and delta signs) in front of the text they stand before."""
    result = []
    for f in frags:
        x0, y0, x1, y1, text, rotated, direction = f
        if not rotated and glyphs and not text.lstrip().startswith(('√', 'Δ')):
            for gx0, gy0, gx1, gy1, char in glyphs:
                if char == 'Δ':
                    fits = -.5 <= x0 - gx1 <= 2.5 and y0 - 1 <= gy1 <= y1 + 1 and gy0 >= y0 - 2
                else:
                    fits = gx0 - .5 <= x0 <= gx1 - .5 and y0 - 3 <= gy0 <= y0 + .5 * (y1 - y0)
                if fits:
                    text, x0 = char + text.lstrip(), min(x0, gx0)
                    break
        result.append((x0, y0, x1, y1, text, rotated, direction))
    return result


def figure_labels(page, area, others=()):
    """The labels of one figure area as strings, horizontal ones top to bottom then rotated ones."""
    frags = [f for f in _fragments(page, area, LABEL_REACH, others) if len(f[4].split()) <= 6]  # longer lines are prose
    frags = _with_glyphs(frags, [g for g in drawn_glyphs(page) if _gap(area, (g[0] + g[2]) / 2, (g[1] + g[3]) / 2) <= LABEL_REACH])
    horizontal = [f for f in frags if not f[5]]
    rotated = [f for f in frags if f[5]]
    lines = [l[2] for l in sorted(pair_rows(_join(horizontal, False)), key=lambda l: (round(l[1] / 4), l[0]))]
    lines += [l[2] for l in sorted(_join(rotated, True), key=lambda l: (l[0], l[1]))]
    return lines


def negative_powers(page, area):
    """Tick labels such as 10^-4 whose minus sign is a drawn bar between the 10 and its raised exponent (the text layer
    holds only "10" and "4"): written out, in the order they stand on the page."""
    frags = []
    for block in page.get_text('dict')['blocks']:  # spans, not lines: the exponent may share a line with its base
        for line in block.get('lines', []):
            if abs(line['dir'][0]) < .5:
                continue
            for span in line['spans']:
                x0, y0, x1, y1 = span['bbox']
                if span['text'].strip() and area[0] - LABEL_REACH <= (x0 + x1) / 2 <= area[2] + LABEL_REACH \
                        and area[1] - LABEL_REACH <= (y0 + y1) / 2 <= area[3] + LABEL_REACH:
                    frags.append((x0, y0, x1, y1, span['text'], False))
    bars = []
    for d in page.get_drawings():
        r = d['rect']
        if d.get('fill') is not None and d.get('color') is None and len(d['items']) in (1, 4) and r.height <= 1.2 and 1.2 <= r.width <= 8 \
                and all(i[0] in ('re', 'l') for i in d['items']):
            bars.append(r)
    found = []
    for base in frags:
        if base[4].strip() != '10' or base[5]:
            continue
        height = base[3] - base[1]
        for power in frags:
            if power is base or power[5] or not re.fullmatch(r'\s?\d{1,2}\s?', power[4]):
                continue
            if not (-.5 <= power[0] - base[2] <= 12 and power[3] - power[1] <= .8 * height
                    and (power[1] + power[3]) / 2 < (base[1] + base[3]) / 2 - .1 * height):
                continue
            minus = [b for b in bars if b.x0 >= base[2] - .5 and b.x1 <= power[0] + .5
                     and power[1] - 1 <= (b.y0 + b.y1) / 2 <= power[3] + 1]
            if len(minus) == 1:
                found.append((base[0], base[1], '10^-' + power[4].strip()))
    return [text for _, _, text in sorted(found, key=lambda f: (round(f[1] / 4), f[0]))]


def negative_ticks(page, area):
    try:
        return _negative_ticks(page, area)
    except Exception:  # optional: a figure without its bar-minus ticks is still read
        return []


def _negative_ticks(page, area):
    """Tick labels such as -1.2 whose minus sign is a drawn bar just before the number (the text layer holds only
    "1.2"): written out with the sign, in the order they stand on the page."""
    bars = []
    for d in page.get_drawings():
        r = d['rect']
        if d.get('fill') is not None and d.get('color') is None and len(d['items']) in (1, 4) and r.height <= 1.2 and 1.2 <= r.width <= 8 \
                and all(i[0] in ('re', 'l') for i in d['items']):
            bars.append(r)
    found = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            if abs(line['dir'][0]) < .5:
                continue
            for span in line['spans']:
                x0, y0, x1, y1 = span['bbox']
                text = span['text'].strip()
                if not re.fullmatch(r'\d+(\.\d+)?', text) or not (area[0] - LABEL_REACH <= (x0 + x1) / 2 <= area[2] + LABEL_REACH
                                                                   and area[1] - LABEL_REACH <= (y0 + y1) / 2 <= area[3] + LABEL_REACH):
                    continue
                height = y1 - y0
                minus = [b for b in bars if 0 <= x0 - b.x1 <= .4 * height and
                         y0 + .25 * height <= (b.y0 + b.y1) / 2 <= y1 - .25 * height]
                if len(minus) == 1:
                    found.append((x0, y0, '-' + text))
    return [text for _, _, text in sorted(found, key=lambda f: (round(f[1] / 4), f[0]))]


def word_count(page, area, others=()):
    """Words in short lines (labels, not prose) in or just around the area."""
    return sum(len(f[4].split()) for f in _fragments(page, area, LABEL_REACH, others) if len(f[4].split()) <= 4)


def _unwrapped(found):
    """Labels that are one word broken at a hyphen over two lines ('Ring-' above 'down') put back together. When the
    first box holds other words too, only its last word is joined, if the second box stands under that word."""
    result = list(found)
    for lower in found:
        if not lower[4][:1].islower():
            continue
        height = lower[3] - lower[1]
        for upper in result:
            if upper is lower or not upper[4].endswith('-') or len(upper[4]) < 2:
                continue
            below = .3 * height <= lower[1] - upper[1] <= 1.6 * height and abs(lower[3] - upper[3] - height) <= height
            width = max(upper[2] - upper[0], 1)
            words = upper[4].split()
            start = upper[0] + (len(upper[4]) - len(words[-1])) / len(upper[4]) * width
            if not below or lower[0] < start - .15 * width or lower[2] > upper[2] + .15 * width:
                continue
            joined = words[-1] + lower[4]
            rest = ' '.join(words[:-1])
            result.remove(lower)
            result.remove(upper)
            if rest:
                result.append((upper[0], upper[1], start, upper[3], rest))
            result.append((min(lower[0], start), upper[1], max(upper[2], lower[2]), lower[3], joined))
            break
    return result


def ocr_labels(result, minimum=.5):
    """Labels read by OCR in a figure picture, one string per box, top to bottom then left to right; tall narrow
    boxes (rotated axis titles) follow the others."""
    found = []
    for points, text, score in result or []:
        text = text.strip()
        if not text or float(score) < minimum:
            continue
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        found.append((min(xs), min(ys), max(xs), max(ys), text))
    found = _unwrapped(found)
    upright = [f for f in found if f[3] - f[1] <= 1.5 * (f[2] - f[0]) or len(f[4]) < 3]
    sideways = [f for f in found if f not in upright]
    upright.sort(key=lambda f: (round(f[1] / 12), f[0]))
    sideways.sort(key=lambda f: (f[0], f[1]))
    return [f[4] for f in upright + sideways]


def wants_turned_reads(result, minimum=.75):
    """Whether the upright reading of a figure picture hints at text that stands sideways: a tall narrow box, or a
    box read with low confidence. Only then are the turned readings worth their time and memory."""
    for points, text, score in result or []:
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        tall = (max(ys) - min(ys)) > 1.5 * (max(xs) - min(xs)) and len(text.strip()) >= 3
        if tall or float(score) < minimum:
            return True
    return False


def sideways_labels(read, picture, known):
    """Rotated axis titles are missed by OCR of the upright picture: read the picture turned a quarter each way and
    keep the labels of letters that the upright reading did not find."""
    import tempfile
    from PIL import Image
    known_text = re.sub(r'\W', '', ' '.join(known)).lower()
    known_keys = [re.sub(r'\W', '', k).lower() for k in known]
    found = []
    with Image.open(picture) as image, tempfile.TemporaryDirectory() as scratch:
        for angle in (90, 270):
            turned = f'{scratch}/turn{angle}.png'
            image.rotate(angle, expand=True).save(turned)
            for points, text, score in read(turned)[0] or []:
                text = text.strip()
                letters = re.sub(r'[^A-Za-z]', '', text)
                key = re.sub(r'\W', '', text).lower()
                extends = len(letters) >= 4 and any(len(k) >= 6 and key.startswith(k) and key != k for k in known_keys)
                if float(score) >= .75 and len(letters) >= 4 and (extends or len(letters) >= .6 * len(re.sub(r'\s', '', text))) \
                        and key not in known_text and text not in found:
                    found.append(text)
    # A longer reading of a title makes its shorter pieces redundant.
    return [t for t in found if not any(t != o and re.sub(r'\W', '', t).lower() in re.sub(r'\W', '', o).lower()
                                        for o in found)]
