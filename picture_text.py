"""Words that belong to pictures, kept apart and labelled, and the arrows of drawn diagrams."""
from flagcodes import coded

UNREAD_REASON = coded('picture_text_left_out', 'words inside pictures on this page were not read and are left out; '
                                               'check them against the page')
HEAD = 12  # points: the longest side of an arrowhead
REACH = 8  # points between the end of a connector and the box it points at


def entry(kind, lines, bbox=None):
    """One picture-text record. kind: figure (drawn figure with a text layer or outlined letters), ocr, diagram."""
    return {'kind': kind, 'text': '\n'.join(lines), 'bbox': [round(float(v), 1) for v in bbox] if bbox else None}


def _near(point, rect, reach):
    x, y = point
    return max(rect[0] - x, 0, x - rect[2]) <= reach and max(rect[1] - y, 0, y - rect[3]) <= reach


def arrows(page):
    """[(from label, to label, box)] for drawn connectors with an arrowhead that join two boxes holding words.

    Conservative on purpose: a line without a head, or with an end that touches no worded box, is not reported."""
    drawings = page.get_drawings()
    words = page.get_text('words')
    limit = .4 * page.rect.width * page.rect.height
    boxes, heads, lines = [], [], []
    for drawing in drawings:
        rect = drawing['rect']
        items = drawing['items']
        if max(rect.width, rect.height) <= HEAD:
            if len(items) >= 2:
                heads.append(rect)
        elif rect.width >= 20 and rect.height >= 10 and rect.width * rect.height <= limit \
                and (len(items) > 1 or items[0][0] == 're'):
            inside = [w for w in words if rect.x0 <= (w[0] + w[2]) / 2 <= rect.x1 and rect.y0 <= (w[1] + w[3]) / 2 <= rect.y1]
            if inside and len(inside) <= 12:
                boxes.append((tuple(rect), ' '.join(w[4] for w in inside)))
        if items and all(i[0] == 'l' for i in items) and max(rect.width, rect.height) > HEAD and drawing.get('color') is not None:
            start, end = items[0][1], items[-1][2]
            lines.append(((start.x, start.y), (end.x, end.y), rect))
    found, seen = [], set()
    for start, end, rect in lines:
        tips = [any(_near(p, h, 4) for h in heads) for p in (start, end)]
        if not any(tips):
            continue
        ends = []
        for point, tip in zip((start, end), tips):
            near = [b for b in boxes if _near(point, b[0], REACH + (HEAD if tip else 0))]
            ends.append(min(near, key=lambda b: (b[0][2] - b[0][0]) * (b[0][3] - b[0][1])) if near else None)
        if None in ends or ends[0] == ends[1]:
            continue
        if tips[0] and not tips[1]:
            ends.reverse()
        sign = '<->' if all(tips) else '->'
        key = (ends[0][1], sign, ends[1][1])
        if key not in seen:
            seen.add(key)
            hull = [ends[0][0], ends[1][0], tuple(rect)]
            found.append((ends[0][1], sign, ends[1][1],
                          (min(b[0] for b in hull), min(b[1] for b in hull), max(b[2] for b in hull), max(b[3] for b in hull))))
    return [(f'{a} {sign} {b}', box) for a, sign, b, box in found]
