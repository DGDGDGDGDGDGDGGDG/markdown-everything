"""Words that belong to pictures, kept apart and labelled, and the arrows of drawn diagrams."""
import math

from flagcodes import coded

UNREAD_REASON = coded('picture_text_left_out', 'words inside pictures on this page were not read and are left out; '
                                               'check them against the page')
HEAD = 12  # points: the longest side of an arrowhead
REACH = 8  # points between the end of a connector and the box it points at
TOUCH = 3  # points between the end of a connector and its arrowhead
WORDS = 8  # the most words in the label of a diagram box
def entry(kind, lines, bbox=None):
    """One picture-text record. kind: figure (drawn figure with a text layer or outlined letters), ocr, diagram."""
    return {'kind': kind, 'text': '\n'.join(lines), 'bbox': [round(float(v), 1) for v in bbox] if bbox else None}


def _near(point, rect, reach):
    x, y = point
    return max(rect[0] - x, 0, x - rect[2]) <= reach and max(rect[1] - y, 0, y - rect[3]) <= reach


def _head(drawing):
    """Whether a small drawing is an arrowhead: filled and pointed, or two open strokes that meet in a point (a V, or
    the curved tip TeX draws). A square or a round dot is a chart marker, and so is a cross, whose strokes cross."""
    rect, items = drawing['rect'], drawing['items']
    if not (1 <= min(rect.width, rect.height) and 1.4 <= max(rect.width, rect.height) <= HEAD):
        return False
    if drawing.get('fill') is not None:
        return 2 <= len(items) <= 6 and any(i[0] == 'l' for i in items)
    if drawing.get('color') is None or len(items) != 2 or any(i[0] not in 'lc' for i in items):
        return False
    one, two = ((i[1], i[-1]) for i in items)
    return any(abs(a.x - b.x) < .5 and abs(a.y - b.y) < .5 for a in one for b in two)


def _holds(box, rect):
    """Whether the middle of a drawing lies inside a box that is not just the same outline drawn again."""
    x, y = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    same = all(abs(a - b) <= 2 for a, b in zip(box, rect))
    return not same and box[0] + 1 < x < box[2] - 1 and box[1] + 1 < y < box[3] - 1


def _boxes(drawings, words, limit):
    """[(rect, label)] of the outlined boxes that hold a short label and nothing else.

    A plot frame or a legend also holds words, but it holds curves, markers or sample strokes too."""
    found = []
    for drawing in drawings:
        rect, items = drawing['rect'], drawing['items']
        if drawing.get('color') is None or rect.width < 20 or rect.height < 10 or rect.width * rect.height > limit \
                or not (len(items) > 2 or items[0][0] == 're'):
            continue
        box = tuple(rect)
        inside = [w for w in words if box[0] <= (w[0] + w[2]) / 2 <= box[2] and box[1] <= (w[1] + w[3]) / 2 <= box[3]]
        label = ' '.join(w[4] for w in inside)
        if not inside or len(inside) > WORDS or not any(c.isalpha() for c in label):
            continue
        oval = all(i[0] == 'c' for i in items)  # the head of an arrow into an oval lies in a corner of the box round it
        if any(_holds(box, tuple(other['rect'])) for other in drawings if not (oval and _head(other))):
            continue
        found.append((box, label))
    return found


def _on_oval(point, rect):
    """Whether a point lies on the outline of the oval drawn in rect (it is inside the box round the oval)."""
    a, b = (rect[2] - rect[0]) / 2, (rect[3] - rect[1]) / 2
    out = math.hypot((point[0] - rect[0] - a) / a, (point[1] - rect[1] - b) / b)
    return abs(out - 1) * min(a, b) <= REACH


def _connector(drawing):
    """(start, end) of a drawn connector: one stroke, straight or bent, or up to four level and upright strokes joined
    end to end (an elbow). A longer run of segments is a plotted line."""
    items = drawing['items']
    if drawing.get('color') is None or not 1 <= len(items) <= 4 or any(i[0] not in 'lc' for i in items):
        return None
    if len(items) > 1:
        if drawing.get('fill') is not None or any(i[0] != 'l' for i in items) \
                or any(min(abs(a.x - b.x), abs(a.y - b.y)) > 1 for _, a, b in items) \
                or any(abs(one[2].x - two[1].x) > 1 or abs(one[2].y - two[1].y) > 1 for one, two in zip(items, items[1:])):
            return None
    elif items[0][0] == 'c' and drawing.get('fill') is not None:
        return None
    return (items[0][1].x, items[0][1].y), (items[-1][-1].x, items[-1][-1].y)


def arrows(page):
    """[(from label, to label, box)] for drawn connectors with an arrowhead that join two boxes holding words.

    Strict on purpose, because a wrong arrow is worse than none: each box is outlined and holds only its label,
    the head is a point at the very end of the line, and both ends stop at the edge of a box. Lines of charts
    (curves, axes, legend strokes) do not meet all of this."""
    drawings = page.get_drawings()
    words = page.get_text('words')
    boxes = _boxes(drawings, words, .15 * page.rect.width * page.rect.height)
    if len(boxes) < 2:
        return []
    heads = [d['rect'] for d in drawings if _head(d)]
    ovals = {tuple(d['rect']) for d in drawings if len(d['items']) >= 4 and all(i[0] == 'c' for i in d['items'])}
    found, seen = [], set()
    for drawing in drawings:
        rect, path = drawing['rect'], _connector(drawing)
        if path is None or max(rect.width, rect.height) <= HEAD:
            continue
        if _head(drawing):
            continue
        start, end = path
        tips = [any(_near(p, h, TOUCH) for h in heads) for p in (start, end)]
        if not any(tips):
            continue
        ends = []
        for point, tip in zip((start, end), tips):
            near = [b for b in boxes if _near(point, b[0], REACH + (HEAD if tip else 0))
                    and (not _holds(b[0], (*point, *point)) or b[0] in ovals and _on_oval(point, b[0]))]
            ends.append(min(near, key=lambda b: (b[0][2] - b[0][0]) * (b[0][3] - b[0][1])) if near else None)
        if None in ends or ends[0] == ends[1]:
            continue
        # a connector that stops on the edge of a frame joins the frames, not a small box just inside one of them
        if any(_holds(tuple(other['rect']), end[0]) and _near(point, tuple(other['rect']), TOUCH)
               and not _holds(tuple(other['rect']), (*point, *point))
               for point, end in zip((start, end), ends) for other in drawings):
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
