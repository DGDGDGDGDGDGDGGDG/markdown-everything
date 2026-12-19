"""Tables seen on real pages, rebuilt as constructed pages: a ruled grid whose rows have no rules between them,
ruled columns with a heading above the first rule and group rows, a wide heading row over a table of figures, and
a page of figure rows that the first reading wrote one column at a time. None of these pages is held out."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402


def text(page, x, y, value, size=9):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def page_of(draw, width=500, height=500):
    doc = pymupdf.open()
    draw(doc.new_page(width=width, height=height))
    return pdfengine.open(stream=doc.tobytes())[0]


def tables_of(draw):
    return structure.checked_tables(page_of(draw))[0]


# 1. Grid with column rules drawn per row and a double rule under the heading, no rules between the rows: every
# column is one tall cell of stacked lines.
def stacked(page):
    values = (('10', '67.3%'), ('20', '81.4%'), ('30', '83.9%'), ('50', '85.5%'), ('70', '86.1%'), ('90', '86.5%'))
    top, step = 72, 12
    for x in (78, 114, 157):
        page.draw_line((x, top), (x, 84), width=.7)
        for i in range(len(values)):
            page.draw_line((x, 87 + step * i), (x, 99 + step * i), width=.7)
    for y in (top, 85, 87, 87 + step * len(values)):
        page.draw_line((78, y), (157, y), width=.7)
    text(page, 82, 82, 'jpeg q')
    text(page, 118, 82, 'val-rate')
    for i, (a, b) in enumerate(values):
        text(page, 82, 97 + step * i, a)
        text(page, 118, 97 + step * i, b)


t = tables_of(stacked)
assert len(t) == 1 and t[0]['header'] == ['jpeg q', 'val-rate'] and t[0]['rows'][0] == ['10', '67.3%'] \
    and t[0]['rows'][3] == ['50', '85.5%'] and len(t[0]['rows']) == 6, t


# 2. Heading above the first rule, rules only under groups of rows, group names crossing the column rules.
def grouped(page):
    for x in (160, 240):
        page.draw_line((x, 100), (x, 230), width=.7)
    for y in (116, 134, 176, 194):
        page.draw_line((90, y), (330, y), width=.7)
    for x, v in ((100, 'Unit'), (170, '# of Units'), (250, '# of Parameters')):
        text(page, x, 110, v)
    text(page, 120, 128, 'First group of models')
    for i, (a, b, c) in enumerate((('LSTM', '36', '19.8'), ('GRU', '46', '20.2'), ('tanh', '100', '20.1'))):
        for x, v in ((100, a), (170, b), (250, c)):
            text(page, x, 148 + 13 * i, v)
    text(page, 120, 188, 'Second group of models')
    for i, (a, b, c) in enumerate((('LSTM', '195', '169.1'), ('GRU', '227', '168.9'), ('tanh', '400', '168.4'))):
        for x, v in ((100, a), (170, b), (250, c)):
            text(page, x, 208 + 13 * i, v)


t = tables_of(grouped)
assert len(t) == 1 and t[0]['header'] == ['Unit', '# of Units', '# of Parameters'], t
rows = [r for r in t[0]['rows']]
assert ['LSTM', '36', '19.8'] in rows and ['tanh', '400', '168.4'] in rows and ['GRU', '227', '168.9'] in rows, rows
assert ['First group of models', '', ''] in rows, rows


# 3. A label set halfway down a cell of two lines is one row, not two.
def centred(page):
    for x in (110, 180, 240):
        page.draw_line((x, 100), (x, 190), width=.7)
    for y in (116, 150, 190):
        page.draw_line((40, y), (280, y), width=.7)
    text(page, 50, 110, 'settings')
    text(page, 120, 110, 'scales')
    text(page, 190, 110, 'ratios')
    text(page, 250, 110, 'mAP')
    for k, (label, a, b, c, d) in enumerate((('1 scale, 1 ratio', '128', '256', '1:1', '65.8'),
                                             ('3 scales, 1 ratio', '512', '1024', '1:1', '69.8'))):
        y = 126 + 34 * k
        text(page, 45, y + 10, label)
        text(page, 125, y + 4, a)
        text(page, 125, y + 17, b)
        text(page, 195, y + 10, c)
        text(page, 250, y + 10, d)


t = tables_of(centred)
assert len(t) == 1 and t[0]['header'] == ['settings', 'scales', 'ratios', 'mAP'], t
assert t[0]['rows'] == [['1 scale, 1 ratio', '128 256', '1:1', '65.8'], ['3 scales, 1 ratio', '512 1024', '1:1', '69.8']], t[0]['rows']


# 4. A heading row of many words over a table of figures stays one line with the rows below it.
def wide_head(page):
    names = ['method', 'size', 'data', 'mAP', 'areo', 'bike', 'bird', 'boat', 'bottle', 'bus', 'car', 'cat', 'chair',
             'cow', 'table', 'dog', 'horse', 'mbike', 'person', 'plant']
    xs = [20 + 24 * i for i in range(len(names))]
    for x, n in zip(xs, names):
        text(page, x, 70, n, 5)
    for r in range(8):
        for x, n in zip(xs, names):
            text(page, x, 80 + 10 * r, 'SS' if x == xs[0] else '%d.%d' % (50 + r + x // 24, r), 5)


page = page_of(wide_head, 520, 200)
body, bands = structure.figure_bands(structure.page_words(page))
assert sum(any(w[4] == 'method' for w in band) for band in bands) == 1 and not any(w[4] == 'method' for w in body), len(bands)
lines = structure.page_text(page, [])[0].splitlines()
assert lines[0].startswith('method size data mAP') and lines[1].startswith('SS 5'), lines[:3]

# 5. A page of figure rows written one column at a time is rebuilt row by row.
page = page_of(wide_head, 520, 200)
columns = '\n'.join(w[4] for w in sorted(structure.page_words(page), key=lambda w: (w[0], w[1])))
assert structure.figure_rows_scattered(page, columns)
assert not structure.figure_rows_scattered(page, structure.page_text(page, [])[0])
print('table row checks passed')
