"""Table faults the cell-order score does not see: a stack of nearly empty heading rows, a word cut over two
cells, a word that two cells share, two printed rows in one cell, and the stricter check that counts them.
Constructed pages; none is held out."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import pdfengine  # noqa: E402
import pdf_pipeline  # noqa: E402
import structure  # noqa: E402
import table_quality  # noqa: E402


def tables_of(draw):
    doc = pymupdf.open()
    draw(doc.new_page(width=500, height=500))
    return structure.checked_tables(pdfengine.open(stream=doc.tobytes())[0])[0]


def text(page, x, y, value, size=8):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


# 1. A heading of several printed lines becomes one row; a label over several columns is written in each of them
# and no word is cut at a column edge.
def stacked(page):
    xs = [40 + 45 * i for i in range(8)]
    page.draw_rect((xs[0], 60, xs[-1], 300), width=.8)
    for x in xs[1:-1]:
        page.draw_line((x, 60), (x, 300), width=.8)
    page.draw_line((xs[0], 74), (xs[-1], 74), width=.8)
    text(page, xs[0] + 3, 70, 'Year')
    text(page, xs[1] + 3, 70, 'Total')
    text(page, xs[2] + 8, 70, 'By sex and age')
    text(page, xs[5] + 4, 70, 'By race')
    for j, lines in enumerate((('Men', '20', 'years'), ('Women', '20', 'years'), ('Both', 'sexes'), ('White', 'Men', '20'),
                               ('Black', 'Men', '20'))):
        for k, value in enumerate(lines):
            text(page, xs[2 + j] + 3, 84 + 10 * k, value)
    for i in range(12):
        text(page, xs[0] + 3, 125 + 14 * i, str(1975 + i))
        for j in range(1, 7):
            text(page, xs[j] + 3, 125 + 14 * i, f'{1000 + i * 17 + j * 5:,}')


t = tables_of(stacked)
assert len(t) == 1 and len(t[0]['rows']) == 12 and t[0]['rows'][0][:3] == ['1975', '1,005', '1,010'], t
assert t[0]['header'][:4] == ['Year', 'Total', 'By sex and age Men 20 years', 'By sex and age Women 20 years'], t[0]['header']
assert not any(r[0] == '' for r in t[0]['rows']), t[0]['rows']


# 2. Rows under vertical rules: a word that runs over a rule is cut there, and a label over two printed lines of
# figures gives two rows with the label repeated.
def banded(page):
    for y in (100, 120, 150, 172, 190):
        page.draw_line((30, y), (280, y), width=.8)
    for x in (100, 170, 235):
        page.draw_line((x, 100), (x, 190), width=.8)
    for x, v in ((40, 'setting'), (110, 'scales'), (180, 'ratios'), (245, 'score')):
        text(page, x, 114, v)
    text(page, 40, 138, 'one scale')
    for y, a, b, c in ((133, '128', '1:1', '65.8'), (144, '256', '1:1', '66.7')):
        text(page, 110, y, a)
        text(page, 180, y, b)
        text(page, 245, y, c)
    text(page, 40, 168, 'three scales')
    text(page, 135, 168, '{128,256}{2:1,')  # one word over the rule at x = 170
    text(page, 180, 168, '1:2}')
    text(page, 245, 168, '69.9')
    text(page, 40, 180, 'last row')
    text(page, 110, 180, '9')
    text(page, 180, 180, '8')
    text(page, 245, 180, '70.1')


t = tables_of(banded)
assert t, t
rows = [r for r in t[0]['rows']]
assert ['one scale', '128', '1:1', '65.8'] in rows and ['one scale', '256', '1:1', '66.7'] in rows, rows
assert not any('65.8 66.7' in c for r in rows for c in r), rows
assert not any('{2:1,' in r[1] for r in rows), rows


# 3. The check counts what the score does not.
good = [['a', 'b', 'c'], ['1', '2', '3'], ['4', '5', '6']]
assert table_quality.faults(good)['empty'] == 0 and not table_quality.faults(good)['split'] and not table_quality.faults(good)['merged']
bad = [['Year', 'By', 'sex and a', 'ge', '', ''], ['', '', '', '', '', ''], ['', '', 'Men', '', '', ''],
       ['1975', '1', '2', '3', '4', '5'], ['1976', '1', '2', '3', '4', '5'], ['1977', '1', '65.8 66.7', '3', '4', '5']]
found = table_quality.faults(bad)
assert found['empty'] == 1 and found['sparse'] >= 1 and found['split'] and found['merged'], found
assert table_quality.faults([['a', '{2:1,'], ['b', '1:2}']])['split']
assert len(table_quality.tables_in('| a | b |\n| --- | --- |\n| 1 | 2 |\ntext\n')) == 1


# 4. A page of figure rows read again is flagged only when the text changed.
src = (ROOT / 'pdf_pipeline.py').read_text(encoding='utf-8')
assert 'if content != before:' in src and "figure rows rebuilt" in src
print('table fault checks passed')
