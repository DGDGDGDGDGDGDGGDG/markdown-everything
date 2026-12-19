"""Read chart values from the vector drawing of a PDF page, with no OCR.

A chart drawn as vector graphics holds its data in the geometry: bars are filled rectangles, lines are
stroked paths, points are small filled shapes. The axis tick marks and the numbers printed beside them
tie the page's coordinates to values, so each mark can be turned back into a number.

Steps: find the tick marks of each axis, pair them with the printed labels, fit a straight scale to the
numeric labels, then read the bars, line vertices and markers inside the plot area, name each series
from the legend by colour, and write one list per series. Everything is approximate (the scale is read
from the ticks), so the output says so. Charts with logarithmic scales, rotated axes, or no tick marks
are left alone.
"""
import math
import re
from collections import defaultdict

import pdfengine

NOTE = ('[Chart values read from the drawn shapes and the axis scale, to about the precision of the tick spacing; '
        'verify against the page]')
MULTIPLIER = re.compile(r'\d?[eE][+\u2212-]?\d{1,2}|[\u00d7x]10[\u207a\u207b\u2070-\u2079\d^]+')
NUMBER = re.compile(r'[-\u2212+]?\d[\d,]*\.?\d*%?|[-\u2212+]?\.\d+%?')


def number(text):
    if text is None:
        return None
    text = text.strip().replace('\u2212', '-').replace(',', '').rstrip('%')
    try:
        return float(text)
    except ValueError:
        return None


def centre(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def colour_key(colour):
    return tuple(round(c, 2) for c in colour) if colour else None


def dark(colour):
    return colour is not None and max(colour) <= .35


def pale(colour):
    return colour is not None and min(colour) >= .93


def segments(page):
    """(x0, y0, x1, y1, colour, width) for each straight stroke of the page, and rectangles as 'rect' tuples."""
    lines, rects, paths, dots = [], [], [], []
    for d in page.get_drawings():
        items = d['items']
        stroke, fill = d.get('color'), d.get('fill')
        if len(items) == 1 and items[0][0] == 'l':
            a, b = items[0][1], items[0][2]
            lines.append((a.x, a.y, b.x, b.y, stroke or fill, d.get('width') or 0))
        elif len(items) == 1 and items[0][0] == 're' and fill is not None:
            r = items[0][1]
            rects.append((r.x0, r.y0, r.x1, r.y1, tuple(fill)))
        elif items and all(i[0] == 'l' for i in items) and fill is None and stroke is not None:
            points = [(items[0][1].x, items[0][1].y)] + [(i[2].x, i[2].y) for i in items]
            if all(abs(a[0] - items[k][1].x) < .01 and abs(a[1] - items[k][1].y) < .01
                   for k, a in enumerate(points[:-1])):
                paths.append((points, tuple(stroke), d.get('width') or 0))
        elif items and fill is not None and all(i[0] in 'cl' for i in items) and any(i[0] == 'c' for i in items):
            r = d['rect']
            if 1 <= r.width <= 14 and 1 <= r.height <= 14:
                dots.append(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, r.width, tuple(fill)))
    return lines, rects, paths, dots


def tick_runs(lines, vertical):
    """Every regular row of short strokes of one direction sharing an end line: [(positions, (start, end))]."""
    groups = defaultdict(list)
    for x0, y0, x1, y1, colour, _ in lines:
        length = math.hypot(x1 - x0, y1 - y0)
        if not .8 <= length <= 10 or (colour is not None and not dark(colour)):
            continue
        if vertical and abs(x1 - x0) < .3:
            groups[(round(min(y0, y1)), round(max(y0, y1)))].append((x0 + x1) / 2)
        elif not vertical and abs(y1 - y0) < .3:
            groups[(round(min(x0, x1)), round(max(x0, x1)))].append((y0 + y1) / 2)
    runs = []
    for key, found in groups.items():
        found = sorted(set(round(p, 1) for p in found))
        if len(found) < 2:
            continue
        gaps = sorted(b - a for a, b in zip(found, found[1:]))
        typical = gaps[len(gaps) // 2]
        current = [found[0]]
        for p in found[1:]:
            if p - current[-1] > 2.4 * typical:
                runs.append((current, key))
                current = []
            current.append(p)
        runs.append((current, key))
    return [r for r in runs if len(r[0]) >= 2]


def words_of(page):
    return [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text('words') if w[4].strip()]


def scale(pairs):
    """(slope, intercept, decimals) of a straight scale through (position, value) pairs, or None."""
    if len(pairs) < 2:
        return None
    n = len(pairs)
    mp, mv = sum(p for p, _ in pairs) / n, sum(v for _, v in pairs) / n
    var = sum((p - mp) ** 2 for p, _ in pairs)
    if var == 0:
        return None
    slope = sum((p - mp) * (v - mv) for p, v in pairs) / var
    if slope == 0:
        return None
    intercept = mv - slope * mp
    span = max(v for _, v in pairs) - min(v for _, v in pairs)
    if any(abs(slope * p + intercept - v) > .02 * span + 1e-9 for p, v in pairs):
        return None
    steps = [abs(b[1] - a[1]) for a, b in zip(sorted(pairs), sorted(pairs)[1:]) if b[1] != a[1]]
    step = min(steps) if steps else 1
    decimals = max(0, min(4, math.ceil(-math.log10(step)) + 1)) if step > 0 else 2
    return slope, intercept, decimals


def fmt(value, decimals):
    text = f'{value:.{decimals}f}'
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text


class Axis:
    def __init__(self, ticks, labels, vertical):
        self.vertical = vertical
        self.ticks = ticks
        numeric = [l for l in labels if number(l[1]) is not None]
        if len(numeric) >= 2 and len(numeric) >= .6 * len(labels):
            labels = numeric  # stray words caught beside the ticks are dropped
        self.labels = labels  # [(position, text)]
        pairs = [(p, number(t)) for p, t in labels]
        # 10 with a raised 1, 2, 3 extracts as 101, 102, 103 and fits a straight scale: it is a log axis
        powers = [t for _, t in labels if re.fullmatch(r'10\d{1,2}', t.strip())]
        if len(powers) >= 2 and len(powers) == len(labels):
            digits = [int(t[2:]) for t in powers]
            if all(b - a == digits[1] - digits[0] != 0 for a, b in zip(digits, digits[1:])):
                pairs = [(p, None) for p, _ in labels]
        self.numeric = len(labels) >= 2 and all(v is not None for _, v in pairs)
        self.scale = scale(pairs) if self.numeric else None
        self.decimals = self.scale[2] if self.scale else 0

    def value(self, position):
        slope, intercept, _ = self.scale
        return slope * position + intercept

    def name(self, position):
        """The category label nearest a position, for an axis of words."""
        if not self.labels:
            return None
        pitch = min((abs(b[0] - a[0]) for a, b in zip(self.labels, self.labels[1:])), default=1e9)
        p, text = min(self.labels, key=lambda l: abs(l[0] - position))
        return text if abs(p - position) <= .6 * pitch + 1 else None


def x_axis(words, run):
    xs, span = run
    pitch = min(b - a for a, b in zip(xs, xs[1:]))
    labels = []
    for t in xs:
        row = [w for w in words if abs(centre(w)[0] - t) <= .6 * pitch and span[1] - 3 <= w[1] <= span[1] + 10
               and w[3] - w[1] < 20]
        if row:
            labels.append((t, ' '.join(w[4] for w in sorted(row, key=lambda w: w[0]))))
    return Axis(xs, labels, False) if len(labels) >= max(2, len(xs) * .6) else None


def y_axis(words, run):
    ys, span = run
    pitch = min(b - a for a, b in zip(ys, ys[1:]))
    labels = []
    for t in ys:
        row = [w for w in words if abs(centre(w)[1] - t) <= min(.6 * pitch, 8) and span[0] - 10 <= w[2] <= span[0] + 2
               and w[3] - w[1] < 20]
        if row:
            labels.append((t, ' '.join(w[4] for w in sorted(row, key=lambda w: w[0]))))
    return Axis(ys, labels, True) if len(labels) >= max(2, len(ys) * .6) else None


def bar_value(axis, p0, p1, low, high, line=None):
    """The value a bar stands for: its far end when it starts on the axis base or on zero, else its length."""
    v0, v1 = axis.value(p0), axis.value(p1)
    lo_p, hi_p = (p0, p1) if p0 <= p1 else (p1, p0)
    base_pixels = [low, high] + ([line] if line is not None else [])
    zero = None if axis.scale[0] == 0 else -axis.scale[1] / axis.scale[0]
    if zero is not None and min(axis.ticks) - 1.2 <= zero <= max(axis.ticks) + 1.2:
        base_pixels = []  # zero is on the axis: a bar that reaches the edge of the plot is just a tall bar
    for end, far in ((p0, v1), (p1, v0)):
        if (zero is not None and abs(end - zero) <= 1.2) or any(abs(end - b) <= 2 for b in base_pixels):
            return far
    return abs(v1 - v0)


def legend(rects, lines, paths, words, plot_words):
    """{colour: name}, from swatches or short strokes with words just to their right."""
    names = {}
    candidates = [((r[0] + r[2]) / 2, (r[1] + r[3]) / 2, r[2], r[4]) for r in rects
                  if r[2] - r[0] <= 30 and r[3] - r[1] <= 16]
    candidates += [((l[0] + l[2]) / 2, (l[1] + l[3]) / 2, max(l[0], l[2]), l[4]) for l in lines
                   if l[4] and not dark(l[4]) and 6 <= abs(l[2] - l[0]) <= 45 and abs(l[1] - l[3]) < .5]
    candidates += [((p[0][0] + p[-1][0]) / 2, (p[0][1] + p[-1][1]) / 2, max(x for x, _ in p), c)
                   for p, c, _ in paths if 6 <= abs(p[0][0] - p[-1][0]) <= 45 and max(y for _, y in p) - min(y for _, y in p) < .5]
    for cx, cy, right, colour in candidates:
        row = sorted((w for w in words if abs(centre(w)[1] - cy) <= 5 and 1 <= w[0] - right <= 14), key=lambda w: w[0])
        if not row:
            continue
        label = [row[0]]
        for w in row[1:]:
            if w[0] - label[-1][2] <= 6:
                label.append(w)
        names.setdefault(colour_key(colour), ' '.join(w[4] for w in label))
    return names


def order(label, axis):
    if axis and axis.scale and number(label) is not None:
        return number(label)  # a numeric axis: left to right (bottom to top), whatever the tick labels are
    for i, (_, text) in enumerate(axis.labels if axis else []):
        if text == label or (number(label) is not None and number(text) is not None and number(text) == number(label)):
            return i
    return 1e9 if number(label) is None else number(label)


def read(page):
    """Lines describing each chart of the page whose values could be read (one block per chart); [] when none."""
    lines, rects, paths, dots = segments(page)
    words = words_of(page)
    result = []
    used = set()
    for xrun in tick_runs(lines, True):
        pitch = min(b - a for a, b in zip(xrun[0], xrun[0][1:]))
        for index, yrun in enumerate(tick_runs(lines, False)):
            ys, yspan = yrun
            # The y axis stands at the left end of the x axis, and the x axis at the foot of the y axis.
            if index in used or not xrun[0][0] - 2 * pitch <= yspan[1] <= xrun[0][0] + .6 * pitch:
                continue
            if not (min(ys) - 5 <= xrun[1][0] <= max(ys) + 2 * pitch + 12):
                continue
            xaxis, yaxis = x_axis(words, xrun), y_axis(words, yrun)  # noqa
            if xaxis and yaxis:
                block = chart(lines, rects, paths, dots, words, xaxis, yaxis, xrun[1], yspan)
                if block:
                    result.append(block)
                    used.add(index)
                    break
    for xrun in tick_runs(lines, True):
        xaxis = x_axis(words, xrun)
        if xaxis and xaxis.scale and not any('- Kind: barh chart' in block for block in result):
            block = bars_across(rects, words, xaxis, xrun[1], result)
            if block:
                result.append(block)
    return result + pie_charts(page, words)


def log_plots(page):
    """Plot boxes (left, top, right, bottom) of charts with a logarithmic axis (tick labels 10 with a raised exponent).

    No value is read from such a chart; the boxes let the labels around the plot be listed instead."""
    lines, rects, paths, dots = segments(page)
    words = words_of(page)
    boxes = []
    for xrun in tick_runs(lines, True):
        pitch = min(b - a for a, b in zip(xrun[0], xrun[0][1:]))
        for yrun in tick_runs(lines, False):
            ys, yspan = yrun
            if not xrun[0][0] - 2 * pitch <= yspan[1] <= xrun[0][0] + .6 * pitch:
                continue
            if not (min(ys) - 5 <= xrun[1][0] <= max(ys) + 2 * pitch + 12):
                continue
            yaxis = y_axis(words, yrun)
            if not (yaxis and not yaxis.numeric and len(yaxis.labels) >= 2
                    and all(re.fullmatch(r'10\d{1,2}', t.strip()) for _, t in yaxis.labels)):
                continue
            ypitch = min(b - a for a, b in zip(yaxis.ticks, yaxis.ticks[1:]))
            boxes.append((yspan[1], yaxis.ticks[0] - .5 * ypitch, xrun[0][-1] + .5 * pitch, xrun[1][0]))
            break
    return boxes


PIE_NOTE = ('[Pie chart read from the drawn slices and the labels printed beside them; a share marked "by angle" '
            'is measured from the slice, not printed; verify against the page]')


def wedges(page):
    """Pie slices: (centre, radius, start angle, sweep in degrees, fill) for each filled slice bounded by an arc and two radii."""
    found = []
    for d in page.get_drawings():
        items, fill = d['items'], d.get('fill')
        curves = [i for i in items if i[0] == 'c']
        flat = [i for i in items if i[0] == 'l']
        if fill is None or len(flat) != 2 or not curves or len(items) != len(flat) + len(curves):
            continue
        a, b = flat
        shared = [p for p in (a[1], a[2]) for q in (b[1], b[2]) if abs(p.x - q.x) < .5 and abs(p.y - q.y) < .5]
        if not shared:
            continue
        cx, cy = shared[0].x, shared[0].y
        angle = lambda p: math.degrees(math.atan2(p.y - cy, p.x - cx))
        radius = math.hypot(curves[0][1].x - cx, curves[0][1].y - cy)
        if radius < 20 or any(abs(math.hypot(i[4].x - cx, i[4].y - cy) - radius) > .02 * radius + .5 for i in curves):
            continue
        sweep = 0.0
        for i in curves:
            step = (angle(i[4]) - angle(i[1]) + 180) % 360 - 180
            sweep += step
        if abs(sweep) < 1:
            continue
        found.append(((cx, cy), radius, angle(curves[0][1]), sweep, tuple(fill)))
    return found


def pie_charts(page, words):
    """One block for each complete pie: slices that share a centre and radius and together fill the circle."""
    slices = wedges(page)
    blocks = []
    while slices:
        first = slices[0]
        same = [w for w in slices if math.hypot(w[0][0] - first[0][0], w[0][1] - first[0][1]) <= 1.5
                and abs(w[1] - first[1]) <= .02 * first[1] + .5]
        slices = [w for w in slices if w not in same]
        if len(same) < 2 or len(same) > 14 or abs(sum(abs(w[3]) for w in same) - 360) > 3:
            continue
        # one direction for every slice
        if len({w[3] > 0 for w in same}) != 1:
            continue
        (cx, cy), radius = first[0], first[1]
        spans = []
        for w in same:
            mid = w[2] + w[3] / 2
            spans.append((mid, abs(w[3]) / 2))
        import structure  # label_runs joins the words of a line
        labels = structure.label_runs(structure.page_words(page))
        owned = defaultdict(list)
        for x0, y0, x1, y1, text in labels:
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            distance = math.hypot(mx - cx, my - cy)
            if not .25 * radius <= distance <= 1.3 * radius:
                continue
            angle = math.degrees(math.atan2(my - cy, mx - cx))
            hits = [i for i, (mid, half) in enumerate(spans) if abs((angle - mid + 180) % 360 - 180) <= half + 4]
            inner = [i for i, (mid, half) in enumerate(spans) if abs((angle - mid + 180) % 360 - 180) <= half]
            if len(inner) == 1:
                hits = inner
            if len(hits) == 1:
                owned[hits[0]].append((distance, text))
        legend_names = legend([(r[0], r[1], r[2], r[3], r[4]) for r in segments(page)[1]], [], [], words, [])
        lines = []
        for i, w in enumerate(same):
            mine = sorted(owned.get(i, []))
            values = [t for _, t in mine if number(t) is not None and NUMBER.fullmatch(t.strip())]
            names = [t for _, t in mine if number(t) is None and len(t) <= 40]
            name = names[0] if len(names) == 1 else (legend_names.get(colour_key(w[4])) if not names else None)
            share = abs(w[3]) / 3.6
            if len(values) > 1 or (not names and legend_names.get(colour_key(w[4])) is None and not values):
                continue
            if values:
                printed = number(values[0])
                text = values[0]
                if values[0].strip().endswith('%') and abs(printed - share) > 3:
                    text = values[0] + ' (printed; the slice looks different)'
            else:
                text = f'{share:.0f}% by angle'
            lines.append(f'- {name or "Unnamed slice"}: {text}')
        if len(lines) == len(same):
            blocks.append([PIE_NOTE, '- Kind: pie chart', *lines])
    return blocks


def bars_across(rects, words, xaxis, xspan, done):
    """Horizontal bars on a numeric scale along the foot of the plot, named by the words just left of each bar."""
    left, right = xaxis.ticks[0], xaxis.ticks[-1]
    low, high = min(left, right), max(left, right)
    top = xspan[0]
    bars = [r for r in rects if not pale(r[4]) and r[3] <= top + 3 and r[3] - r[1] >= 3 and r[2] - r[0] >= 1
            and low - 40 <= r[0] and r[2] <= high + 40 and r[3] - r[1] <= 40 and r[2] - r[0] > (r[3] - r[1]) * .5]
    if len(bars) < 3 or len({round(r[1]) for r in bars}) < 3:
        return None
    bars.sort(key=lambda r: r[1])
    edge = min(r[0] for r in bars)
    rows = []
    for r in bars:
        c = (r[1] + r[3]) / 2
        near = sorted((w for w in words if abs(centre(w)[1] - c) <= 4 and w[2] <= edge + 2 and edge - w[2] < 200), key=lambda w: w[0])
        text = ' '.join(w[4] for w in near)
        if not text:
            return None
        rows.append((text, fmt(bar_value(xaxis, r[0], r[2], low, high), xaxis.decimals)))
    return ['[Chart values read from the drawn shapes and the axis scale, to about the precision of the tick spacing; verify against the page]',
            '- Kind: barh chart', '- Values: ' + '; '.join(f'{a} = {b}' for a, b in rows)]


def chart(lines, rects, paths, dots, words, xaxis, yaxis, xspan, yspan):
    # A chart needs a numeric scale on at least one axis.
    if not ((yaxis and yaxis.scale) or (xaxis and xaxis.scale)):
        return []
    # The plot area: from the tick extents, widened by half a tick pitch for bars.
    if xaxis:
        xpitch = min(b - a for a, b in zip(xaxis.ticks, xaxis.ticks[1:]))
        left, right = xaxis.ticks[0] - .5 * xpitch, xaxis.ticks[-1] + .5 * xpitch
    else:
        left, right = yspan[0] - 1, yspan[1] + 400
    if yaxis:
        ypitch = min(b - a for a, b in zip(yaxis.ticks, yaxis.ticks[1:]))
        top, bottom = yaxis.ticks[0] - .5 * ypitch, yaxis.ticks[-1] + .5 * ypitch
    else:
        top, bottom = xspan[0] - 400, xspan[1] + 1
    if xaxis and yaxis:
        left, right = min(left, yspan[1]) - 0, max(right, xaxis.ticks[-1])
    inside = lambda x, y: left - 1 <= x <= right + 1 and top - 1 <= y <= bottom + 1
    names = legend(rects, lines, paths, words, [])
    # Axis origin (where bars start): the line a tick scale value of zero sits on, else the plot's bottom or left.
    out = []
    series = defaultdict(list)
    kind = None
    # Bars
    swatch = lambda r: r[2] - r[0] <= 30 and r[3] - r[1] <= 16 and colour_key(r[4]) in names
    bars = [r for r in rects if not pale(r[4]) and inside(*centre(r[:4])) and not swatch(r)
            and (r[2] - r[0]) * (r[3] - r[1]) < .6 * (right - left) * (bottom - top)]
    if len(bars) > 80:
        bars = []
    if len(bars) >= 2 and yaxis and yaxis.scale and not any(min(r[3] - r[1], r[2] - r[0]) < .5 for r in bars):
        vertical = sum((r[3] - r[1]) >= (r[2] - r[0]) for r in bars) >= len(bars) / 2
    else:
        vertical = None
    if bars and vertical is not None and (xaxis and yaxis):
        kind = 'bar'
        for r in bars:
            c = (r[0] + r[2]) / 2
            label = xaxis.name(c) if not xaxis.scale else fmt(xaxis.value(c), xaxis.decimals)
            if yaxis.scale:
                series[colour_key(r[4])].append((label, fmt(bar_value(yaxis, r[1], r[3], bottom, top, xspan[0]), yaxis.decimals)))
    elif bars and xaxis and xaxis.scale and yaxis and not xaxis.numeric is False and not yaxis.scale:
        kind = 'barh'
        for r in bars:
            c = (r[1] + r[3]) / 2
            series[colour_key(r[4])].append((yaxis.name(c), fmt(bar_value(xaxis, r[0], r[2], left, right, yspan[1]), xaxis.decimals)))
    # Lines
    if not series:
        for points, colour, width in paths:
            if len(points) < 3 or dark(colour) and width < .6 or max(y for _, y in points) - min(y for _, y in points) < .5:
                continue
            if max(x for x, _ in points) - min(x for x, _ in points) < 8 and max(y for _, y in points) - min(y for _, y in points) < 8:
                continue  # a marker, not a line
            pts = [(x, y) for x, y in points if inside(x, y)]
            if len(pts) < 3:
                continue
            kind = 'line'
            for x, y in pts:
                xl = fmt(xaxis.value(x), xaxis.decimals) if xaxis and xaxis.scale else (xaxis.name(x) if xaxis else None)
                yl = fmt(yaxis.value(y), yaxis.decimals) if yaxis and yaxis.scale else None
                if xl is not None and yl is not None:
                    series[colour_key(colour)].append((xl, yl))
    # Points
    if not series:
        for x, y, size, colour in dots:
            if inside(x, y) and xaxis and yaxis and xaxis.scale and yaxis.scale and colour_key(colour) not in ((0, 0, 0),) or False:
                kind = 'scatter'
                series[colour_key(colour)].append((fmt(xaxis.value(x), xaxis.decimals), fmt(yaxis.value(y), yaxis.decimals)))
    if any(label is None for points in series.values() for label, _ in points):
        return []  # a bar with no readable name: leave the chart to the other readers rather than write 'None'
    if not series or len(series) > 8 or any(len(p) > 60 for p in series.values()):
        return []  # a heat map, a dense scatter or many lines: too many marks to read as values
    # Axis titles: words beyond the tick labels, below the x labels and a column of letters left of the y labels.
    result = [NOTE, f'- Kind: {kind} chart']
    multiplier = [w[4] for w in words if MULTIPLIER.fullmatch(w[4]) and left - 70 <= centre(w)[0] <= right + 70
                  and top - 40 <= centre(w)[1] <= bottom + 40]
    if multiplier:
        result.append(f'- Axis multiplier printed on the plot: {multiplier[0]} (axis values are in units of it, '
                      'so the values below are not multiplied by it)')
    title_x = [w for w in words if xspan and xspan[1] + 12 < w[1] < xspan[1] + 40 and left <= centre(w)[0] <= right and w[3] - w[1] < 20 and not number(w[4])] if xspan else []
    title_y = sorted((w for w in words if yspan and yspan[0] - 60 < w[2] < yspan[0] - 12 and top - 5 <= centre(w)[1] <= bottom + 5
                      and w[3] - w[1] > w[2] - w[0] and w[3] - w[1] > 8), key=lambda w: -centre(w)[1])
    if title_x:
        first = min(title_x, key=lambda w: w[1])
        line = sorted((w for w in words if abs(w[1] - first[1]) < 3 and w[3] - w[1] < 20), key=lambda w: w[0])
        runs_ = [[line[0]]]
        for w in line[1:]:
            if w[0] - runs_[-1][-1][2] <= 8:
                runs_[-1].append(w)
            else:
                runs_.append([w])
        mid = (left + right) / 2
        row = next((r for r in runs_ if r[0][0] >= left - 10 and r[-1][2] <= right + 10), [])
    if title_x and row:
        result.append('- Horizontal axis title: ' + ' '.join(w[4] for w in row))
    if title_y:
        result.append('- Vertical axis title (read upward): ' + ' '.join(w[4] for w in title_y))
    if xaxis and yaxis:
        for axis, label in ((xaxis, 'Horizontal'), (yaxis, 'Vertical')):
            if axis.scale:
                result.append(f'- {label} tick labels run from {fmt(min(axis.value(t) for t in axis.ticks), axis.decimals)} '
                              f'to {fmt(max(axis.value(t) for t in axis.ticks), axis.decimals)}')
    for index, (colour, points) in enumerate(series.items(), 1):
        points = sorted(points, key=lambda p: order(p[0], xaxis if kind != 'barh' else yaxis)) if kind in ('bar', 'barh') else points
        name = names.get(colour) or (f'Series {index}' if len(series) > 1 else 'Values')
        points = list(dict.fromkeys(points))
        result.append(f'- {name}: ' + '; '.join(f'{x} = {y}' for x, y in points))
    return result
