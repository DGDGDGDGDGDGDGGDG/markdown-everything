"""Arrows drawn over screen mock-ups: a dot on what is tapped, a line, and an arrowhead at the screen it leads to."""
import math

import picture_text

GAP = 10  # points between the tip of an arrowhead and the screen it points at
DOT = 12  # points: the largest dot that marks the tapped element


def _same(one, two):
    return one is not None and two is not None and all(abs(a - b) <= .02 for a, b in zip(one, two))


def _screens(drawings, page):
    """[(box, title)] of two or more tall outlines of one size standing apart, each with a heading above it."""
    boxes = []
    for drawing in drawings:
        r = drawing['rect']
        if len(drawing['items']) >= 4 and .1 * page.width <= r.width <= .45 * page.width and r.height >= .45 * page.height:
            box = tuple(r)
            if not any(all(abs(a - b) <= 3 for a, b in zip(box, other)) for other in boxes):
                boxes.append(box)
    alike = lambda a, b: abs((a[2] - a[0]) - (b[2] - b[0])) <= 4 and abs((a[3] - a[1]) - (b[3] - b[1])) <= 4
    boxes = [b for b in boxes if any(alike(b, o) and (o[0] >= b[2] or o[2] <= b[0]) for o in boxes)]
    return sorted(boxes)


def _title(words, box, height):
    above = [w for w in words if box[0] - 3 <= (w[0] + w[2]) / 2 <= box[2] + 3 and box[1] - .1 * height <= w[1]
             and w[3] <= box[1] + 2]
    rows = []
    for w in sorted(above, key=lambda w: w[1] + w[3]):
        if rows and (w[1] + w[3] - rows[-1][-1][1] - rows[-1][-1][3]) / 2 <= 6:
            rows[-1].append(w)
        else:
            rows.append([w])
    return ' '.join(w[4] for row in rows for w in sorted(row, key=lambda w: w[0]))


def _tip(head):
    """The point of a triangular arrowhead: the corner that is not on its straight base."""
    points = [(item[1].x, item[1].y) for item in head['items'] if item[0] == 'l']
    if len(points) != 3:
        return None
    for i, point in enumerate(points):
        a, b = points[:i] + points[i + 1:]
        if abs(a[0] - b[0]) < .5 or abs(a[1] - b[1]) < .5:
            return point
    return None


def _inside(point, box, slack=0):
    return box[0] - slack <= point[0] <= box[2] + slack and box[1] - slack <= point[1] <= box[3] + slack


def _middle(rect):
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


def _tapped(page, drawings, words, spot, screen, read):
    """The words of what a dot marks: the button round it, the word under it, or OCR of the picture under it."""
    area = (screen[2] - screen[0]) * (screen[3] - screen[1])
    shapes = sorted((d['rect'] for d in drawings
                     if d['rect'].width >= 20 and 10 <= d['rect'].height and d['rect'].width * d['rect'].height < .25 * area
                     and _inside(spot, tuple(d['rect']), 3)), key=lambda r: r.width * r.height)
    found = picture_text._words_in(words, tuple(shapes[0])) if shapes else []
    if not found:
        under = [w for w in words if _inside(spot, w[:4], 4)]
        if under:  # the whole phrase on that line, not the one word the dot lies on
            line = (under[0][5], under[0][6])
            found = [w for w in words if (w[5], w[6]) == line]
    if found:
        return ' '.join(w[4] for w in found)
    return read(spot) if read else ''


def reader(page, engine):
    """A `read` for arrows: the line of text OCR finds where a dot lies on a picture. `engine()` gives the OCR engine."""
    seen = {}

    def read(spot):
        try:
            picture = page.picture_at(spot)
            if picture is None:
                return ''
            pixels, box = picture
            key = tuple(box)
            if key not in seen:
                seen[key] = engine()(pixels)[0] or []
            x = (spot[0] - box[0]) / (box[2] - box[0]) * pixels.width
            y = (spot[1] - box[1]) / (box[3] - box[1]) * pixels.height
            slack = pixels.width * .02
            for corners, text, score in seen[key]:
                xs, ys = [p[0] for p in corners], [p[1] for p in corners]
                if min(xs) - slack <= x <= max(xs) + slack and min(ys) - slack <= y <= max(ys) + slack \
                        and float(score) >= .8 and any(c.isalnum() for c in text):
                    return text
        except Exception:  # the name of what is tapped is an extra: the arrow is still told without it
            return ''
        return ''

    return read


def arrows(page, read=None):
    """[(line of text, box)] for arrows from a dot on one screen to another screen, such as
    'S1 Sign in, "Help" -> S2 Help page'. `read(point)` may name what a dot marks on a picture.

    A dot and its arrowhead are the same colour. Where a colour is used once, that pairs them; otherwise the line of
    that colour from the arrowhead must end at a dot. Anything less certain is left out."""
    drawings = page.get_drawings()
    size = page.rect
    screens = _screens(drawings, size)
    if len(screens) < 2:
        return []
    words = page.get_text('words')
    titles = [_title(words, box, size.height) for box in screens]
    if not all(titles) or len(set(titles)) != len(titles):
        return []
    dots = [d for d in drawings if d.get('fill') is not None and min(d['fill']) < .9 and max(d['rect'].width, d['rect'].height) <= DOT
            and len(d['items']) >= 4 and all(i[0] == 'c' for i in d['items'])]
    heads = [d for d in drawings if d.get('fill') is not None and picture_text._head(d)]
    found = []
    for head in heads:
        tip = _tip(head)
        if tip is None:
            continue
        near = [i for i, box in enumerate(screens) if picture_text._to_outline(tip, box) <= GAP]
        if len(near) != 1:
            continue
        target, colour = near[0], head['fill']
        mine = [d for d in dots if _same(d['fill'], colour)]
        if len(mine) != 1 or sum(_same(h['fill'], colour) for h in heads) != 1:
            ends = []
            for line in drawings:
                if not _same(line.get('color'), colour) or any(i[0] not in 'lc' for i in line['items']):
                    continue
                a, b = line['items'][0][1], line['items'][-1][-1]
                for here, far in ((a, b), (b, a)):
                    if math.dist((here.x, here.y), _middle(head['rect'])) <= picture_text.LARGE_HEAD:
                        ends.append((far.x, far.y))
            mine = [d for d in mine if any(math.dist(_middle(d['rect']), end) <= DOT for end in ends)]
        if len(mine) != 1:
            continue
        spot = _middle(mine[0]['rect'])
        source = [i for i, box in enumerate(screens) if _inside(spot, box, 3)]
        if len(source) != 1 or source[0] == target:
            continue
        source = source[0]
        label = _tapped(page, drawings, words, spot, screens[source], read)
        if sum(c.isalnum() for c in label) < 2:  # an icon read as a letter names nothing
            label = ''
        line = f'{titles[source]}{f", {chr(34)}{label}{chr(34)}" if label else ""} -> {titles[target]}'
        if line not in [f[1] for f in found]:
            hull = [screens[source], screens[target]]
            found.append(((source, spot[1]), line, (min(b[0] for b in hull), min(b[1] for b in hull),
                                                     max(b[2] for b in hull), max(b[3] for b in hull))))
    return [(line, box) for _, line, box in sorted(found)]
