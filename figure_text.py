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
            result.append((min(f[0] for f in label), min(f[1] for f in label), text))
    return result


def figure_labels(page, area, others=()):
    """The labels of one figure area as strings, horizontal ones top to bottom then rotated ones."""
    frags = [f for f in _fragments(page, area, LABEL_REACH, others) if len(f[4].split()) <= 6]  # longer lines are prose
    horizontal = [f for f in frags if not f[5]]
    rotated = [f for f in frags if f[5]]
    lines = [t for _, _, t in sorted(_join(horizontal, False), key=lambda l: (round(l[1] / 4), l[0]))]
    lines += [t for _, _, t in sorted(_join(rotated, True), key=lambda l: (l[0], l[1]))]
    return lines


def word_count(page, area, others=()):
    """Words in short lines (labels, not prose) in or just around the area."""
    return sum(len(f[4].split()) for f in _fragments(page, area, LABEL_REACH, others) if len(f[4].split()) <= 4)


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
    found = []
    with Image.open(picture) as image, tempfile.TemporaryDirectory() as scratch:
        for angle in (90, 270):
            turned = f'{scratch}/turn{angle}.png'
            image.rotate(angle, expand=True).save(turned)
            for points, text, score in read(turned)[0] or []:
                text = text.strip()
                letters = re.sub(r'[^A-Za-z]', '', text)
                key = re.sub(r'\W', '', text).lower()
                if float(score) >= .75 and len(letters) >= 4 and len(letters) >= .6 * len(re.sub(r'\s', '', text)) \
                        and key not in known_text and text not in found:
                    found.append(text)
    # A longer reading of a title makes its shorter pieces redundant.
    return [t for t in found if not any(t != o and re.sub(r'\W', '', t).lower() in re.sub(r'\W', '', o).lower()
                                        for o in found)]
