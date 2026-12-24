"""Faults seen on lecture decks, on made-up pages: text beyond the page, grids with no rules, binomial coefficients,
roots under a fraction bar, a formula with a condition after it, and connectors with bends or oval ends."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import equation_layout  # noqa: E402
import pdf_pipeline  # noqa: E402
import picture_text  # noqa: E402
import structure  # noqa: E402

# hundreds of words beyond the page are one short note, not a line each
page = pymupdf.open().new_page()
page.insert_text((72, 100), 'Visible slide text', fontsize=11)
for i in range(400):
    page.insert_text((2000, 100 + i % 50), f'ghost{i}', fontsize=8)
body, extras = pdf_pipeline.visible_native_text(engine_pages.engine(page))
assert body == 'Visible slide text', body
assert len(extras) == 1 and extras[0].startswith('Off-page PDF source text: ghost'), extras[:3]
assert len(extras[0]) < 800 and 'more pieces not written' in extras[0], extras[0]

# two grids with no rules, of different widths, are not one table full of blank cells
page = pymupdf.open().new_page()
for row in range(4):
    for col in range(5):
        page.insert_text((180 + 45 * col, 100 + 14 * row), f'{row + 7}.{col}', fontsize=10)
    for col in range(6):
        page.insert_text((200 + 25 * col, 220 + 14 * row), str((row + col) % 9 + 1), fontsize=10)
text = structure.page_text(page, [])[0]
assert '| |' not in text and '7.0 7.1 7.2 7.3 7.4' in text, text
def figure_row(*cells):
    return [(x - 20, 0, x, 10, text) for x, text in cells]


# rows of two grids with no column in common are not one table full of blank cells
apart = [figure_row(*((100 + 90 * col, str(row + col)) for col in range(4))) for row in range(6)]
apart += [figure_row(*((145 + 90 * col, str(row + col)) for col in range(4))) for row in range(6)]
assert structure.blank_cell_rows(apart) == {}
# a table whose two label columns are never both filled (a year, or a month) still keeps its blank cells
stubs = [figure_row((60 if row % 2 else 100, str(2000 + row)), (160, '1.5'), (220, '2.5'),
                    *([(280, '3.5')] if row != 3 else []), (340, '4.5')) for row in range(12)]
assert structure.blank_cell_rows(stubs)[3] == '2003 |  | 1.5 | 2.5 |  | 4.5'

copy = '| 7.0 7.1 | 7.2 7.3 | 7.4 |\n| --- | --- | --- |'
assert structure.merged_copy(copy, '7.0 7.1 7.2 7.3 7.4')
assert not structure.merged_copy('| 7.0 | 7.1 |\n| --- | --- |', '7.0 7.1')

# a binomial coefficient left in pieces in the body is written in its place
body, missed = equation_layout.write_binomials('(n )px(1 - p)\nx\nnext line', [('n', 'x')])
assert body == 'binom(n, x)px(1 - p)\nnext line' and not missed, (body, missed)
call = 'The cost T(n) is high.\n(n )=\nk\nnext line'
assert equation_layout.write_binomials(call, [('n', 'k')])[0] == 'The cost T(n) is high.\nbinom(n, k)=\nnext line'
assert equation_layout.write_binomials('f(n)\nk', [('n', 'k')]) == ('f(n)\nk', [('n', 'k')])
assert equation_layout.write_binomials('nothing here', [('n', 'k')])[1] == [('n', 'k')]

# the condition after a formula stays behind the whole line, on its own line or at the end of the last one
whole = 'f(x)=1/2a, x>0'
assert equation_layout.put_in_place('1\nf(x) = 2a, x > 0', ['f(x)=1/2a']) == 'f(x)=1/2a, x > 0'
assert equation_layout.put_in_place('1\nf(x) = 2a,\nelsewhere\nx > 0', [whole]) == 'f(x)=1/2a,\nelsewhere\nx > 0'

# connectors: an elbow, and a straight one that ends on an oval's outline
page = pymupdf.open().new_page()


def box(x, y, label, oval=False):
    shape = page.new_shape()
    (shape.draw_oval if oval else shape.draw_rect)(pymupdf.Rect(x, y, x + 100, y + 36))
    shape.finish(color=(0, 0, 0))
    shape.commit()
    page.insert_text((x + 30, y + 22), label, fontsize=10)


def arrow(points, head):
    shape = page.new_shape()
    for a, b in zip(points, points[1:]):
        shape.draw_line(a, b)
    shape.finish(color=(0, 0, 0), closePath=False)
    shape.commit()
    shape = page.new_shape()
    shape.draw_polyline([*head, head[0]])
    shape.finish(color=(0, 0, 0), fill=(0, 0, 0))
    shape.commit()


box(60, 120, 'Sales')
box(400, 120, 'Store')
box(250, 260, 'Billing', oval=True)
arrow([(450, 156), (450, 200), (300, 200), (300, 260)], [(300, 260), (297, 253), (303, 253)])
arrow([(110, 156), (265, 265)], [(265, 265), (258, 264), (262, 258)])
found = [line for line, _ in picture_text.arrows(page)]
assert found == ['Store -> Billing', 'Sales -> Billing'], found
# a grid of figures with no rules beside a slide's text is its own table, not the ends of the text's lines
page = pymupdf.open().new_page(width=720, height=405)
for row in range(6):
    page.insert_text((40, 100 + 18 * row), f'Point {"abcdef"[row]} about the block', fontsize=14)
    for col in range(5):
        page.insert_text((400 + 30 * col, 102 + 18 * row), str(10 * row + col), fontsize=10)
grids = structure.value_grids(page, structure.placed_words(page))
assert [len(grids), grids[0]['header'], len(grids[0]['rows'])] == [1, ['0', '1', '2', '3', '4'], 5], grids
text = structure.page_text(page, grids)[0]
assert 'Point a about the block\n' in text + '\n' and '10 11 12' not in text, text

# a full stop set against one side of a fraction, or a sum sign beside it, does not leave the fraction flat
word = lambda x0, top, x1, bottom, text, n: (x0, top, x1, bottom, text, 0, n, 0)
folded = structure.fold_fractions([word(100, 100, 130, 110, 'are', 0), word(141, 97, 145, 104, 'p', 1),
                                   word(137, 100, 154, 113, '1−p.', 2)], [(136, 150, 105)], 600)[0]
assert [w[4] for w in folded] == ['are', '(p)/(1−p).'], folded
folded = structure.fold_fractions([word(100, 100, 130, 110, 'is', 0), word(141, 96, 145, 103, '1', 1),
                                   word(141, 106, 145, 113, 'n', 2), word(148, 97, 162, 109, '∑n', 3)],
                                  [(140, 146, 105)], 600)[0]
assert [w[4] for w in folded] == ['is', '(1)/(n)', '∑n'], folded

# an accent printed as a character of its own does not stop a whole equation taking the place of its pieces
assert equation_layout.put_in_place('ˆθ = a\nb', ['θ̂=a/b']) == 'θ̂=a/b'

# open arrowheads, and a bent connector
page = pymupdf.open().new_page()
box(60, 120, 'Client')
box(400, 120, 'Server')
box(400, 300, 'Database')
shape = page.new_shape()
shape.draw_line((160, 138), (400, 138))
shape.finish(color=(0, 0, 0), closePath=False)
shape.commit()
shape = page.new_shape()
shape.draw_polyline([(395, 135), (400, 138), (395, 141)])
shape.finish(color=(0, 0, 0), closePath=False)
shape.commit()
shape = page.new_shape()
shape.draw_bezier((470, 156), (490, 200), (490, 260), (470, 300))
shape.finish(color=(0, 0, 0), closePath=False)
shape.commit()
shape = page.new_shape()
shape.draw_polyline([(470, 300), (469, 293), (475, 294), (470, 300)])
shape.finish(color=(0, 0, 0), fill=(0, 0, 0))
shape.commit()
found = [line for line, _ in picture_text.arrows(page)]
assert found == ['Client -> Server', 'Server -> Database'], found
print('slide fault checks passed')

# but a plain table with no rules keeps each row's label with its figures
for heading in (('2021', '2022', '2023'), ('North', 'South', 'West')):
    page = pymupdf.open().new_page(width=720, height=405)
    for row, (label, *figures) in enumerate([('', *heading), ('Revenue', '120', '135', '150'), ('Costs', '80', '85', '90'),
                                             ('Staff count', '12', '14', '15')]):
        for x, value in zip((60, 300, 400, 500), (label, *figures)):
            if value:
                page.insert_text((x, 120 + 24 * row), value, fontsize=14)
    assert structure.value_grids(page, structure.placed_words(page)) == []
