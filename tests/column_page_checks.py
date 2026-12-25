"""Two columns of prose that a page number, a figure label or a table of figures keep from a clean gutter."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine_pages  # noqa: F401,E402  (lets the checks build pages with a test-only tool)
import pymupdf  # noqa: E402
import cross_check  # noqa: E402
import structure  # noqa: E402

LEFT = [f'left line {i} walks along the first column of this page' for i in range(14)]
RIGHT = [f'right line {i} walks along the second column of this page' for i in range(14)]


def page(table=False, number=True):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    for i, (a, b) in enumerate(zip(LEFT, RIGHT)):
        y = 80 + 14 * i
        p.insert_text((72, y), a, fontsize=10)
        p.insert_text((330, y), b, fontsize=10)
    if table:
        for i in range(6):
            p.insert_text((72, 300 + 14 * i), '  '.join(f'{3 + i + j}.{j}1' for j in range(6)), fontsize=10)
    if number:
        p.insert_text((290, 800), '7', fontsize=10)
    return p


def in_order(text):
    lines = text.splitlines()
    left = [i for i, l in enumerate(lines) if l.startswith('left line')]
    right = [i for i, l in enumerate(lines) if l.startswith('right line')]
    return max(left) < min(right)


for table in (False, True):
    p = page(table)
    text, columns = structure.page_text(p, [])
    assert in_order(text), text[:400]
    assert columns

# The gutter pairs of the page are found, and a reading that runs across the columns scores them.
p = page()
joins = structure.column_joins(p)
assert len(joins) >= 8, len(joins)
across = '\n'.join(f'{a} {b}' for a, b in zip(LEFT, RIGHT))
down = '\n'.join(LEFT + RIGHT)
assert cross_check.crossed(across, joins) >= 8 and cross_check.crossed(down, joins) == 0
verdict, _, _ = cross_check.compare(across, down, ' '.join(LEFT + RIGHT), 0, joins)
assert verdict == 'second', verdict
assert cross_check.compare(down, across, ' '.join(LEFT + RIGHT), 0, joins)[0] == 'first'

# One column, or rows of figures, have no gutter pairs.
single = pymupdf.open()
q = single.new_page(width=595, height=842)
for i in range(14):
    q.insert_text((72, 80 + 14 * i), f'a single column line {i} with enough words to look like running prose', fontsize=10)
assert not structure.column_joins(q)
tab = pymupdf.open()
r = tab.new_page(width=595, height=842)
for i in range(14):
    r.insert_text((72, 80 + 14 * i), 'name', fontsize=10)
    for j in range(5):
        r.insert_text((200 + 60 * j, 80 + 14 * i), f'{i}.{j}', fontsize=10)
assert not structure.column_joins(r)

# Three columns on an even grid are read one after the other though two of them are only lists of names.
def box(column, row, width, name):
    x = 45 + 177 * column
    return (x, 60 + 10 * row, x + width, 69 + 10 * row, name)


names = [box(c, i, 168 if c == 0 else 40 + i % 7, (c, i)) for c in range(3) for i in range(24)]
head = (45, 30, 567, 39, 'head')
assert structure.reading_order([head, *names])[0] == ['head', *((c, i) for c in range(3) for i in range(24))]
# Short cells on the same grid are a table, and lines at uneven places are no grid.
cells = [head, *(box(c, i, 40 + i % 7, (c, i)) for c in range(3) for i in range(24))]
assert structure.grid_cuts(cells) is None
uneven = [head, *((b[0] + 30 * (b[4][0] == 1), *b[1:]) for b in names)]
assert structure.grid_cuts(uneven) is None

# Columns set 10pt apart stay parted when a page number stands in the gutter under them.
narrow = [(x0, 60 + 12 * i, x0 + 244.4, 69 + 12 * i, (side, i)) for side, x0 in enumerate((56.7, 310.96)) for i in range(20)]
foot = (303.3, 758, 308.7, 768, 'foot')
ordered = structure.reading_order([*narrow, foot], 9.5)[0]
assert [item for item in ordered if item != 'foot'] == [(side, i) for side in range(2) for i in range(20)]
print('column page checks passed')
