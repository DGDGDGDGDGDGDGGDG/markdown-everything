"""Words that belong to pictures, kept apart and labelled, and the arrows of drawn diagrams."""
import math

from flagcodes import coded

UNREAD_REASON = coded('picture_text_left_out', 'words inside pictures on this page were not read and are left out; '
                                               'check them against the page')
HEAD = 12  # points: the longest side of an arrowhead
REACH = 8  # points between the end of a connector and the box it points at
TOUCH = 3  # points between the end of a connector and its arrowhead
LARGE_HEAD = 20  # points: the longest side of the plain triangle at the tip of a thick connector
WORDS = 20  # the most words in the label of a diagram box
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
    triangle = drawing.get('fill') is not None and len(items) == 3 and all(i[0] == 'l' for i in items) \
        and all(abs(one[2].x - two[1].x) < .5 and abs(one[2].y - two[1].y) < .5
                for one, two in zip(items, items[1:] + items[:1]))  # closed, not a bracket
    if not (1 <= min(rect.width, rect.height) and 1.4 <= max(rect.width, rect.height) <= (LARGE_HEAD if triangle else HEAD)):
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


def _shows(drawing):
    """Whether a shape can be seen as a box: it has an outline, or a fill that is not as good as white."""
    fill = drawing.get('fill')
    return drawing.get('color') is not None or fill is not None and min(fill) < .97


def _band(other, box):
    """Whether a drawing without an outline spans a box from side to side: a background or a band of a gradient."""
    rect = tuple(other['rect'])
    return other.get('color') is None and abs(rect[0] - box[0]) <= 2 and abs(rect[2] - box[2]) <= 2


def _words_in(words, box):
    return [w for w in words if box[0] <= (w[0] + w[2]) / 2 <= box[2] and box[1] <= (w[1] + w[3]) / 2 <= box[3]]


def _closed(items):
    """Whether an outline ends where it began, as a shape does and a bent line does not."""
    return math.dist((items[0][1].x, items[0][1].y), (items[-1][-1].x, items[-1][-1].y)) <= 2


def _boxes(drawings, words, limit):
    """([(rect, label)] of the boxes that hold a short label and nothing else, [(rect, title)] of frames round them).

    A plot frame or a legend also holds words, but it holds curves, markers or sample strokes too. A frame, such as a
    screen of a wireframe, holds boxes and words, and its title is the highest line that is in none of its boxes."""
    found, others = [], []
    for drawing in drawings:
        rect, items = drawing['rect'], drawing['items']
        if not _shows(drawing) or rect.width < 20 or rect.height < 10 or rect.width * rect.height > limit \
                or not (len(items) > 2 or items[0][0] == 're'):
            continue
        box = tuple(rect)
        inside = _words_in(words, box)
        oval = all(i[0] == 'c' for i in items)  # the head of an arrow into an oval lies in a corner of the box round it
        held = [o for o in drawings if _holds(box, tuple(o['rect'])) and not _band(o, box) and not (oval and _head(o))]
        if held:
            others.append((box, inside, held))
            continue
        label = ' '.join(w[4] for w in inside)
        if inside and len(inside) <= WORDS and any(c.isalpha() for c in label) and (box, label) not in found:
            found.append((box, label))
    frames = []
    for box, inside, held in others:
        children = [b for b, _ in found if _holds(box, b)]
        # anything drawn in a frame belongs to one of its boxes, or is a box with nothing in it
        if not children or any(not any(_holds(c, tuple(o['rect'])) or all(abs(a - b) <= 2 for a, b in zip(c, o['rect']))
                                       for c in children)
                               and not (len(o['items']) > 2 and all(i[0] == 'l' for i in o['items'])
                                        or o['items'][0][0] == 're') for o in held):
            continue
        own = [w for w in inside if not any(w in _words_in(inside, c) for c in children)]
        if not own:
            continue
        top = min(own, key=lambda w: w[1])
        title = [w for w in own if abs((w[1] + w[3]) - (top[1] + top[3])) / 2 <= (top[3] - top[1]) / 2]
        label = ' '.join(w[4] for w in sorted(title, key=lambda w: w[0]))
        if len(title) <= WORDS and any(c.isalpha() for c in label):
            frames.append((box, label))
    return found, frames


def _on_oval(point, rect):
    """Whether a point lies on the outline of the oval drawn in rect (it is inside the box round the oval)."""
    a, b = (rect[2] - rect[0]) / 2, (rect[3] - rect[1]) / 2
    out = math.hypot((point[0] - rect[0] - a) / a, (point[1] - rect[1] - b) / b)
    return abs(out - 1) * min(a, b) <= REACH


def _connector(drawing):
    """The strokes of a drawn connector, or None: one stroke, straight or bent; up to four level and upright strokes
    joined end to end (an elbow); or up to four curves joined end to end. A longer run is a plotted line."""
    items = drawing['items']
    if drawing.get('color') is None or not 1 <= len(items) <= 4 or any(i[0] not in 'lc' for i in items):
        return None
    if len(items) > 1:
        if drawing.get('fill') is not None or len({i[0] for i in items}) > 1 \
                or any(abs(one[-1].x - two[1].x) > 1 or abs(one[-1].y - two[1].y) > 1
                       for one, two in zip(items, items[1:])) \
                or items[0][0] == 'l' and any(min(abs(a.x - b.x), abs(a.y - b.y)) > 1 for _, a, b in items):
            return None
    elif items[0][0] == 'c' and drawing.get('fill') is not None:
        return None
    return items


def _to_outline(point, rect):
    """How far a point is from the outline of a rectangle."""
    x, y = point
    outside = math.hypot(max(rect[0] - x, 0, x - rect[2]), max(rect[1] - y, 0, y - rect[3]))
    return outside or min(x - rect[0], rect[2] - x, y - rect[1], rect[3] - y)


def _crosses(items, rect):
    """Whether a connector passes through a box."""
    for item in items:
        a, b = item[1], item[-1]
        for i in range(1, 20):
            x, y = a.x + (b.x - a.x) * i / 20, a.y + (b.y - a.y) * i / 20
            if rect[0] + 2 < x < rect[2] - 2 and rect[1] + 2 < y < rect[3] - 2:
                return True
    return False


def _leaves(point, toward, rect):
    """Whether a line goes away from the box it starts at, and does not run along its edge as a rule of a table does."""
    length = math.dist(point, toward)
    step = min(8 / length, 1) if length else 0
    x, y = (p + (t - p) * step for p, t in zip(point, toward))
    return max(rect[0] - x, x - rect[2], rect[1] - y, y - rect[3]) > TOUCH


def _at_corner(point, rect):
    return all(min(abs(point[i] - rect[i]), abs(point[i] - rect[i + 2])) <= TOUCH for i in (0, 1))


def _divides(items, ends, boxes, words):
    """Whether a level or upright line is a rule between columns (or rows) of text, not a link: an end box holds words
    set well apart on both sides of it, both end boxes hold words more than a word space apart on both sides of an
    upright one, or text outside every box stands on both sides of it, line after line."""
    a, b = items[0][1], items[0][2]
    if len(items) > 1 or min(abs(a.x - b.x), abs(a.y - b.y)) > 1:
        return False
    across = 0 if abs(a.x - b.x) <= 1 else 1  # the coordinate the line keeps
    along = 1 - across
    at = a.x if across == 0 else a.y
    low, high = sorted((a.y, b.y) if across == 0 else (a.x, b.x))

    def sides(found):
        return ([w for w in found if w[across + 2] <= at], [w for w in found if w[across] >= at])

    def level(one, two):
        return abs((one[along] + one[along + 2]) - (two[along] + two[along + 2])) <= one[along + 2] - one[along]

    def parted(one, before, after, over, room):
        """Whether the line runs through clear room in this row of the box, not between or through a label's words."""
        if any(level(one, w) for w in over):
            return False
        right = min((w for w in after if level(one, w)), key=lambda w: w[across])
        left = max((w for w in before if level(w, right)), key=lambda w: w[across + 2], default=one)
        # words of a label stand a space apart, and its lines closer still
        return right[across] - left[across + 2] >= room * (left[3] - left[1])

    def split(box, apart, room):
        """Whether some row of a box has words on both sides of the line, `apart` line heights from each other."""
        inside = _words_in(words, box)
        before, after = sides(inside)
        over = [w for w in inside if w not in before and w not in after]
        return any(level(one, two) and two[across] - one[across + 2] >= apart * (one[3] - one[1])
                   and parted(one, before, after, over, room) for one in before for two in after)

    if any(split(box, 1, .5 if across == 0 else .25) for box, _ in ends):
        return True
    # the columns of a tightly set table: its heading and its total are both cut wider than a word space
    if across == 0 and all(split(box, 0, .35) for box, _ in ends):
        return True
    start = min(box[across] for box, _ in ends)
    stop = max(box[across + 2] for box, _ in ends)
    loose = [w for w in words if low < (w[along] + w[along + 2]) / 2 < high
             and start <= (w[across] + w[across + 2]) / 2 <= stop
             and not any(_words_in([w], box) for box, _ in boxes)]
    before, after = sides(loose)
    lines = []  # places along the line with text on both sides
    for one in before:
        if any(level(one, two) for two in after) and not any(level(one, other) for other in lines):
            lines.append(one)
    # names and multiplicities stand on both sides at each end of a level link
    return len(lines) >= (2 if across == 0 else 3)


def _link(items, boxes, ovals, shapes):
    """The two boxes a line without an arrowhead joins, or None. Both ends must lie on the outline of one box each,
    the boxes must stand apart, and the line must not pass through any box."""
    if any(i[0] != 'l' for i in items):
        return None
    ends = []
    for point, toward in ((items[0][1], items[0][2]), (items[-1][2], items[-1][1])):
        point, toward = (point.x, point.y), (toward.x, toward.y)
        near = [b for b in boxes if (_on_oval(point, b[0]) and _near(point, b[0], TOUCH) if b[0] in ovals
                                     else _to_outline(point, b[0]) <= TOUCH)]
        # lines between the segments of stacked bars run from corner to corner
        if len({b[0] for b in near}) != 1 or not _leaves(point, toward, near[0][0]) \
                or near[0][0] not in ovals and _at_corner(point, near[0][0]):
            return None
        ends.append(near[0])
    one, two = ends[0][0], ends[1][0]
    apart = max(two[0] - one[2], one[0] - two[2], two[1] - one[3], one[1] - two[3])
    # nor through any other shape of a box's size, unless that shape is a frame or background round an end box
    if apart <= HEAD or any(_crosses(items, s) and not any(all(abs(a - b) <= 2 for a, b in zip(s, end)) or _holds(s, end)
                                                           for end in (one, two)) for s in shapes):
        return None
    return ends


def arrows(page):
    """[(line of text, box)] for drawn connectors that join two boxes holding words: "A -> B" for an arrow,
    "A <-> B" for one with two heads and "A -- B" for a line with none.

    Strict on purpose, because a wrong arrow is worse than none: each box holds only its label (or is a titled frame
    round such boxes), an arrowhead is a point at the very end of the line, and both ends stop at the edge of a box.
    Lines of charts (curves, axes, legend strokes) do not meet all of this."""
    drawings = page.get_drawings()
    words = page.get_text('words')
    boxes, frames = _boxes(drawings, words, .15 * page.rect.width * page.rect.height)
    if len(boxes) + len(frames) < 2:
        return []
    head_drawings = [d for d in drawings if _head(d)]
    heads = [d['rect'] for d in head_drawings]
    ovals = {tuple(d['rect']) for d in drawings if len(d['items']) >= 4 and all(i[0] == 'c' for i in d['items'])}
    shapes = [tuple(d['rect']) for d in drawings if _shows(d) and d['rect'].width >= 20 and d['rect'].height >= 10
              and (d['items'][0][0] == 're' or len(d['items']) > 2 and _closed(d['items']))]
    found, seen = [], set()
    for drawing in drawings:
        rect, items = drawing['rect'], _connector(drawing)
        if items is None or max(rect.width, rect.height) <= HEAD:
            continue
        if drawing in head_drawings:
            continue
        start, end = (items[0][1].x, items[0][1].y), (items[-1][-1].x, items[-1][-1].y)
        tips = [any(_near(p, h, TOUCH) for h in heads) for p in (start, end)]
        if not any(tips):
            # a marker or sign at either end, or a head part way along, is not a plain link
            if any(d is not drawing and max(d['rect'].width, d['rect'].height) <= HEAD
                   and (_near(start, d['rect'], TOUCH) or _near(end, d['rect'], TOUCH)) for d in drawings) \
                    or any(_crosses(items, tuple(h)) for h in heads):
                continue
            ends = _link(items, boxes, ovals, shapes)
            if ends is None or _divides(items, ends, boxes + frames, words):
                continue
            sign = '--'
        else:
            if len(items) > 1 and items[0][0] == 'c' and all(tips):
                continue
            ends = []
            for point, tip in zip((start, end), tips):
                reach = REACH + (HEAD if tip else 0)
                edge = [f for f in frames if _near(point, f[0], reach) and not _holds(f[0], (*point, *point))]
                near = [b for b in boxes if _near(point, b[0], reach)
                        and (not _holds(b[0], (*point, *point)) or b[0] in ovals and _on_oval(point, b[0]))
                        and not any(_holds(f[0], b[0]) and _near(point, f[0], TOUCH) for f in edge)]
                near = near or edge
                ends.append(min(near, key=lambda b: (b[0][2] - b[0][0]) * (b[0][3] - b[0][1])) if near else None)
            if None in ends or ends[0] == ends[1]:
                continue
            # a connector that stops on the edge of a frame joins the frames, not a small box just inside one of them
            if any(_holds(tuple(other['rect']), end[0]) and _near(point, tuple(other['rect']), TOUCH)
                   and not _holds(tuple(other['rect']), (*point, *point)) and not _band(other, end[0])
                   for point, end in zip((start, end), ends) for other in drawings):
                continue
            if tips[0] and not tips[1]:
                ends.reverse()
            sign = '<->' if all(tips) else '->'
        names = []
        for mine, theirs in (ends, ends[::-1]):
            # say which frame a box is in when the arrow leads to a frame, or other boxes carry the same words
            home = [f for f in frames if _holds(f[0], mine[0])]
            needed = theirs in frames or sum(b[1] == mine[1] for b in boxes) > 1
            names.append(f'{mine[1]} (in {home[0][1]})' if home and needed else mine[1])
        key = (names[0], sign, names[1])
        if key not in seen and not (sign != '->' and key[::-1] in seen):
            seen.add(key)
            hull = [ends[0][0], ends[1][0], tuple(rect)]
            found.append((' '.join(key),
                          (min(b[0] for b in hull), min(b[1] for b in hull), max(b[2] for b in hull), max(b[3] for b in hull))))
    return found
