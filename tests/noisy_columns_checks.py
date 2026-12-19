"""A dense scanned table whose dotted leaders were read as stray symbols still reads as a table, one row per line.
Boxes are constructed here (no real scan, no held-out page)."""
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402

random.seed(3)
PLACES = ['Amberley', 'Birchfield', 'Cedarholm', 'Dunmore', 'Elmstead', 'Fernleigh', 'Gorseby', 'Hazelton',
          'Ivybridge', 'Juniper', 'Kingsmere', 'Larchmont']
XS = [400, 500, 600, 700, 800]  # five number columns
JUNK_XS = [150, 230, 310]  # leader dots between the label and the numbers, each read as a symbol in a few rows


def box(text, x, y, score=.97):
    width = 9 * len(text)
    return [[x, y], [x + width, y], [x + width, y + 20], [x, y + 20]], text, score


boxes = [box('Table', 40, 10), box('Part B', 300, 10)]
numbers = {}
for r, place in enumerate(PLACES):
    y = 80 + r * 34
    boxes.append(box(place, 40, y))
    numbers[place] = [f'{random.randrange(1000, 99999):,}' for _ in XS]
    for x, text in zip(XS, numbers[place]):
        boxes.append(box(text, x, y))
    if r % 3 == 0:  # a stray symbol where the leader dots are, at a different place in each such row
        boxes.append(box(random.choice(['**4', '…', 't14', '0+*']), JUNK_XS[(r // 3) % 3], y + 3, .55))
# Two more stray symbols, so that more than sixteen columns would be found if each stray box made a column.
for k, x in enumerate((120, 190, 270, 350, 450, 560, 660, 760, 860, 920, 960, 1010, 1060, 1110, 1160, 1210)):
    boxes.append(box('…', x, 80 + (k * 3 % len(PLACES)) * 34 + 2, .55))

items = [(min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts), text)
         for pts, text, _ in boxes]
low = {item for item, (_, _, score) in zip(items, boxes) if score < structure.OCR_MINIMUM}
found = structure.body_table(items, low)
assert found, 'the table was not read'
rows = [[c for c in row if c] for row in found['rows']]
for place in PLACES:
    row = next((r for r in rows if r and r[0].startswith(place)), None)
    assert row, (place, rows)
    cells = [c.split()[0] for c in row[1:]]  # a stray symbol may share a cell with its figure
    assert cells == numbers[place], (place, row)

print('Noisy columns checks passed.')
