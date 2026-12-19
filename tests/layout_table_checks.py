"""Fractions set in an exponent, tables whose cells run over several lines, and the same table scanned and turned.
Each has look-alikes that must stay as they are. Pages are constructed here; none is a held-out page."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

import pymupdf
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure  # noqa: E402


def width(value, size):
    return pymupdf.get_text_length(value, fontname='tiro', fontsize=size)


def text(page, x, y, value, size=13):
    page.insert_text((x, y), value, fontsize=size, fontname='tiro')
    return x + width(value, size)


def line(page, x0, y0, x1, y1):
    page.draw_line((x0, y0), (x1, y1), width=.6)


def stacked(page, middle, axis, top, bottom, size, top_power=None, bottom_power=None):
    """A bar at height axis with text centred above and below it, each side with an optional raised power."""
    wide = max(width(top, size) + (4 if top_power else 0), width(bottom, size) + (4 if bottom_power else 0)) + 2
    for value, power, base in ((top, top_power, axis - size * .35), (bottom, bottom_power, axis + size)):
        start = middle - (width(value, size) + (4 if power else 0)) / 2
        end = text(page, start, base, value, size)
        if power:
            text(page, end, base - size * .4, power, size * .7)
    line(page, middle - wide / 2, axis, middle + wide / 2, axis)
    return middle + wide / 2


def made(build):
    doc = pymupdf.open()
    page = doc.new_page()
    build(page)
    return doc, page


# 1. A fraction in an exponent: a normal density written with plain letters. The bottom row has a power, which sits
# nearer the bar than the digit it belongs to, and the base and the minus sign next to the bar are other sizes.
def density(page):
    x = text(page, 60, 100, 'f(x) = ')
    stacked(page, x + 25, 97, '1', 's*r(2p)', 13)
    x = text(page, x + 55, 100, 'e')
    x = text(page, x + 1, 94.5, '-', 9) + 1.5
    stacked(page, x + 14, 92.2, '(x-m)', '2s', 9, '2', '2')


doc, page = made(density)
found = structure.stacked_fractions(page)
assert '((x-m)<sup>2</sup>)/(2s<sup>2</sup>)' in found, found
assert any(f.endswith('(1)/(s*r(2p))') for f in found), found
assert len(found) == 2, found

# Look-alike: prose carrying on at the fraction's own size along its row is still not a fraction.
def prose_row(page):
    stacked(page, 100, 97, '1', '2', 13)
    text(page, 112, 94, 'and then the', 13)
    text(page, 112, 110, 'rest of it', 13)
    text(page, 40, 94, 'so', 13)

assert structure.stacked_fractions(made(prose_row)[1]) == []

# Look-alike: a column sum with a total underlined is not a fraction, whatever sizes sit beside it.
def column_sum(page):
    for y, value in ((90, '125'), (103, '340')):
        text(page, 100, y, value, 12)
    line(page, 98, 108, 124, 108)
    text(page, 100, 121, '465', 12)
    text(page, 130, 121, 'x', 8)

assert structure.stacked_fractions(made(column_sum)[1]) == []


# 2. A table between rules whose labels sit halfway down cells of several lines.
def architecture(page, rows=None, rules=True):
    columns = [90, 170, 260, 370, 480]
    for x, heading in zip(columns, ['layer name', 'output size', '18-layer', '34-layer', '50-layer']):
        text(page, x, 80, heading, 9)
    if rules:
        line(page, 80, 68, 560, 68)
        line(page, 80, 85, 560, 85)
    rows = rows or [('conv1', '112x112', [['7x7, 64, stride 2']] * 3),
                    ('conv2_x', '56x56', [['3x3, 64', '3x3, 64'], ['3x3, 64', '3x3, 64'], ['1x1, 64', '3x3, 64', '1x1, 256']]),
                    ('conv3_x', '28x28', [['3x3, 128', '3x3, 128'], ['3x3, 128', '3x3, 128'], ['1x1, 128', '3x3, 128', '1x1, 512']]),
                    ('', '1x1', [['average pool, 1000-d fc']] * 3)]
    y = 100
    for name, size, cells in rows:
        lines = max(len(c) for c in cells)
        middle = y + (lines - 1) * 4.5
        text(page, columns[0], middle, name, 9)
        text(page, columns[1], middle, size, 9)
        for index, cell in enumerate(cells):
            for step, value in enumerate(cell):
                text(page, columns[2 + index], y + step * 9, value, 9)
        y += lines * 9 + 9
    if rules:
        line(page, 80, y - 6, 560, y - 6)


EXPECTED = [['layer name', 'output size', '18-layer', '34-layer', '50-layer'],
            ['conv1', '112x112', '7x7, 64, stride 2', '7x7, 64, stride 2', '7x7, 64, stride 2'],
            ['conv2_x', '56x56', '3x3, 64\n3x3, 64', '3x3, 64\n3x3, 64', '1x1, 64\n3x3, 64\n1x1, 256'],
            ['conv3_x', '28x28', '3x3, 128\n3x3, 128', '3x3, 128\n3x3, 128', '1x1, 128\n3x3, 128\n1x1, 512'],
            ['', '1x1', 'average pool, 1000-d fc', 'average pool, 1000-d fc', 'average pool, 1000-d fc']]
doc, page = made(architecture)
tables = structure.checked_tables(page)[0]
assert len(tables) == 1 and tables[0].get('rule'), tables
assert [tables[0]['header'], *tables[0]['rows']] == EXPECTED, tables

with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    doc.save(folder / 'a.pdf')
    subprocess.run([sys.executable, str(ROOT / 'pdf_pipeline.py'), str(folder / 'a.pdf'), str(folder / 'out')],
                   check=True, capture_output=True)
    body = (folder / 'out' / 'extracted.md').read_text(encoding='utf-8')
    for expected in ('| conv2\\_x | 56x56 | 3x3, 64<br>3x3, 64 | 3x3, 64<br>3x3, 64 | 1x1, 64<br>3x3, 64<br>1x1, 256 |',
                     '| conv1 | 112x112 | 7x7, 64, stride 2 |'):
        assert ' '.join(expected.split()) in ' '.join(body.split()), body
    assert 'Supplemental native table grid' not in body, body
    assert (folder / 'out' / 'page-1-first-reading.md').exists()

# Look-alikes: a ruled table of one-line rows, prose between two rules, and two columns of prose between two rules.
def plain(page):
    architecture(page, [(f'row{i}', f'{i * 11}x{i * 11}', [[f'value {i}a'], [f'value {i}b'], [f'value {i}c']]) for i in range(1, 5)])

def prose_between(page):
    line(page, 80, 68, 520, 68)
    for i in range(10):
        text(page, 90, 85 + i * 12, 'the quick brown fox jumps over the lazy dog and keeps running', 9)
    line(page, 80, 215, 520, 215)

def two_columns(page):
    line(page, 80, 68, 520, 68)
    for i in range(10):
        text(page, 90, 85 + i * 11, 'a column of ordinary words runs', 9)
        text(page, 320, 85 + i * 11, 'beside another one with more', 9)
    line(page, 80, 200, 520, 200)

for build in (prose_between, two_columns):
    assert structure.rule_tables(made(build)[1]) == [], build.__name__
# The table of one-line rows is read with a row to each printed line.
document, page = made(plain)
[found] = structure.rule_tables(page)
assert found['rows'] == [[f'row{i}', f'{i * 11}x{i * 11}', f'value {i}a', f'value {i}b', f'value {i}c'] for i in range(1, 5)], found


# A glossary (terms in one column, two-line definitions in the other) is a table, whatever float rounding does to line
# heights; a numbered list between the same rules is a list.
def glossary(page):
    line(page, 80, 68, 520, 68)
    y = 85
    for term, first, second in (('alpha', 'first letter of the Greek alphabet', 'used in many formulas'),
                                ('beta', 'second letter of the Greek', 'used in statistics too'),
                                ('gamma', 'third letter of the Greek', 'used for the photon'),
                                ('delta', 'fourth letter of the Greek', 'used for small changes')):
        text(page, 90, y + 4.5, term, 9)
        text(page, 200, y, first, 9)
        text(page, 200, y + 10, second, 9)
        y += 30
    line(page, 80, y - 8, 520, y - 8)

def numbered_list(page):
    line(page, 80, 68, 520, 68)
    y = 85
    for i in range(1, 5):
        text(page, 90, y, f'{i}.', 9)
        text(page, 130, y, f'item number {i} of the list runs on', 9)
        text(page, 130, y + 10, f'and carries onto a second line {i}', 9)
        y += 30
    line(page, 80, y - 8, 520, y - 8)

found = structure.rule_tables(made(glossary)[1])
assert len(found) == 1 and found[0]['rows'][-1][0] == 'delta' and found[0]['header'][0] == 'alpha', found
assert structure.rule_tables(made(numbered_list)[1]) == [], 'numbered list read as a table'


# A ruled table inside a larger bordered table that already passed does not replace it or drop its other rows.
def table_in_table(page):
    ys = [60, 90, 120, 260, 290, 320]
    for y in ys:
        line(page, 60, y, 540, y)
    for x in (60, 200, 540):
        line(page, x, 60, x, 320)
    for i, (a, b) in enumerate(zip(ys, ys[1:])):
        text(page, 70, a + 18, f'name{i}', 9)
        if i != 2:
            text(page, 210, a + 18, f'value for row {i}', 9)
    line(page, 215, 133, 525, 133)
    y = 145
    for term, first, second in (('alpha', 'first letter of the Greek alphabet', 'used in many formulas'),
                                ('beta', 'second letter of the Greek', 'used in statistics too'),
                                ('gamma', 'third letter of the Greek', 'used for the photon'),
                                ('delta', 'fourth letter', 'used for small changes')):
        text(page, 220, y + 4.5, term, 9)
        text(page, 330, y, first, 9)
        text(page, 330, y + 10, second, 9)
        y += 28
    line(page, 215, y - 8, 525, y - 8)

found = structure.checked_tables(made(table_in_table)[1])[0]
assert len(found) == 1 and found[0]['bbox'][2] >= 539, found
assert [row[0] for row in [found[0]['header']] + found[0]['rows']][:2] == ['name0', 'name1'], found
assert sum(row[0].startswith('name') for row in [found[0]['header']] + found[0]['rows']) == 5, found


# 3. The same table scanned and turned a quarter. A fake OCR engine reads a picture by its shape: tall pictures give
# lines running up the page, wide ones the lines upright.
def boxes(x, rows):
    return [((x, y, x + 60, y + 14), value) for y, value in rows]


upright = (boxes(20, [(10, 'layer'), (40, 'conv1'), (84, 'conv2_x'), (144, 'conv3_x')])
           + boxes(120, [(10, 'size'), (40, '112x112'), (84, '56x56'), (144, '28x28')])
           + boxes(240, [(10, '18-layer'), (40, '7x7, 64'), (70, '3x3, 64'), (84, '3x3, 64'), (98, 'x 2'),
                         (130, '3x3, 128'), (144, '3x3, 128'), (158, 'x 2')])
           + boxes(360, [(10, '34-layer'), (40, '7x7, 64'), (70, '3x3, 64'), (84, '3x3, 64'), (98, 'x 3'),
                         (130, '3x3, 128'), (144, '3x3, 128'), (158, 'x 4')]))


def result_of(items, turned):
    out = []
    for (x0, y0, x1, y1), value in items:
        points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        if turned:  # drawn on a picture turned a quarter, the box is tall
            points = [[y0, x0], [y1, x0], [y1, x1], [y0, x1]]
        out.append((points, value, .8 if turned else .9))
    return out


table = structure.ocr_table(result_of(upright, False))
assert [row[0] for row in table['rows']] == ['conv1', 'conv2_x', 'conv3_x'], table
assert table['rows'][1][2] == '3x3, 64\n3x3, 64\nx 2', table


def engine(path):
    with Image.open(path) as picture:
        tall = picture.height > picture.width
    return result_of(upright, tall), None


with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'scan.png')
    Image.new('L', (150, 450), 255).save(path)
    result, turned = structure.upright_ocr(engine, path)
    assert turned and structure.ocr_table(result), (turned, result)
    Image.new('L', (450, 150), 255).save(path)
    result, turned = structure.upright_ocr(engine, path)
    assert not turned and structure.ocr_table(result), (turned, result)

# A page title above the table is not the header row: it stays plain text, and the header is the first full row.
titled = result_of([((20, -30, 300, -16), 'Network architectures for scanned pages')] + upright, False)
table = structure.ocr_table(titled)
assert table['header'][:2] == ['layer', 'size'], table
assert table['lead'] == ['Network architectures for scanned pages'], table

# Look-alike: ordinary lines of scanned prose are not a table.
prose = [(([[20, 10 + i * 18], [400, 10 + i * 18], [400, 24 + i * 18], [20, 24 + i * 18]]), 'a line of ordinary scanned text here', .9)
         for i in range(14)]
assert structure.ocr_table(prose) is None

print('Layout and table checks passed.')
