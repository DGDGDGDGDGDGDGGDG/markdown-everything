"""A screenshot of numbered source code, read by OCR, put back together line by line."""
import re
from statistics import median

LINES = 5  # the fewest numbered lines that make a listing
MARKS = set('<>{}()[];=#:"\'')


def noise(text, score):
    """A repeated letter read with some doubt ("zz" off a photograph's texture) is not a word."""
    word = text.strip().lower()
    return 2 <= len(word) <= 3 and word.isalpha() and len(set(word)) == 1 and score < .9


def listing(ocr_result):
    """The code lines of a picture whose left gutter numbers its lines; [] when it is anything else."""
    boxes = []
    for points, text, _ in ocr_result or []:
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        boxes.append((min(xs), min(ys), max(xs), max(ys), text.strip()))
    numbers = [b for b in boxes if re.fullmatch(r'\d{1,4}', b[4])]
    if len(numbers) < LINES:
        return []
    height = median(b[3] - b[1] for b in numbers)
    gutter = max(([b for b in numbers if abs(b[2] - a[2]) <= height] for a in numbers), key=len)
    gutter.sort(key=lambda b: b[1])
    values = [int(b[4]) for b in gutter]
    steps = [b - a for a, b in zip(values, values[1:])]
    if len(gutter) < LINES or min(steps) < 1 or sum(s == 1 for s in steps) < .6 * len(steps):
        return []
    edge = max(b[2] for b in gutter)
    pitch = median((b[1] - a[1]) / s for a, b, s in zip(gutter, gutter[1:], steps))
    if pitch <= 0:
        return []
    top, first = (gutter[0][1] + gutter[0][3]) / 2, values[0]
    rows = {value: [] for value in values}
    code = [b for b in boxes if b not in gutter]
    for box in code:
        if box[0] < edge - height:
            return []  # words left of the numbers: a table or a form, not a listing
        number = first + round(((box[1] + box[3]) / 2 - top) / pitch)
        rows.setdefault(number, []).append(box)
    marked = [row for row in rows.values() if row]
    if not marked or sum(any(MARKS & set(b[4]) for b in row) for row in marked) < .4 * len(marked):
        return []
    width = median((b[2] - b[0]) / max(len(b[4]), 1) for b in code)
    left = min(b[0] for b in code)
    lines = []
    for number in range(min(rows), max(rows) + 1):
        line = ''
        for box in sorted(rows.get(number, [])):
            line += ' ' * max(round((box[0] - left) / width) - len(line), 1 if line else 0) + box[4]
        lines.append(line)
    return lines
