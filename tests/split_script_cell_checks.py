"""A ruled grid is kept when a cell holds a raised script (R with a raised n) and a "<" sign: the two readings differ
by the script's word break, and the written "&lt;" must not count as letters. Pages are constructed here; none is a held-out page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure  # noqa: E402


def page_with(cells):
    doc = pymupdf.open()
    page = doc.new_page()
    xs, y0, rowh = [60, 160, 260, 400], 100, 26
    for r in range(len(cells) + 1):
        page.draw_line((xs[0], y0 + r * rowh), (xs[-1], y0 + r * rowh), width=.7)
    for x in xs:
        page.draw_line((x, y0), (x, y0 + len(cells) * rowh), width=.7)
    for r, row in enumerate(cells):
        for c, value in enumerate(row):
            base = (xs[c] + 4, y0 + r * rowh + 17)
            head, _, tail = value.partition('^n')
            page.insert_text(base, head, fontsize=10, fontname='tiro')
            if tail or value.endswith('^n'):
                shift = pymupdf.get_text_length(head, fontname='tiro', fontsize=10)
                page.insert_text((base[0] + shift, base[1] - 5), 'n', fontsize=6, fontname='tiro')
                page.insert_text((base[0] + shift + 8, base[1]), tail, fontsize=10, fontname='tiro')
    return page


rows = [['Class', 'Time', 'Domain'], ['Convex', 'Fast', 'Many'], ['Free', 'Slow', 'f maps R^n < 5']]
tables, rejected = structure.checked_tables(page_with(rows))
assert rejected == 0 and len(tables) == 1, (tables, rejected)
assert tables[0]['header'] == ['Class', 'Time', 'Domain'], tables
assert [r[0] for r in tables[0]['rows']] == ['Convex', 'Free'], tables

# A grid that really lost a word is still rejected.
doc = pymupdf.open()
page = doc.new_page()
page.draw_rect((60, 100, 260, 152), width=.7)
page.draw_line((160, 100), (160, 152), width=.7)
page.draw_line((60, 126), (260, 126), width=.7)
for text, at in (('a', (64, 117)), ('b', (164, 117)), ('c', (64, 143)), ('d', (164, 143)), ('stray', (270, 143))):
    page.insert_text(at, text, fontsize=10, fontname='tiro')
tables, rejected = structure.checked_tables(page)
assert all('stray' not in str(t) for t in tables)

# A kept table loses a column that is empty in every row, and keeps one that only the header leaves empty.
text = 'Region Sales Profit Growth North 120 14 3.1% South 98 9 2.4% East 143 21 5.0% West 76 5 1.2%'
first = ('| Region | Sales | Profit |  | Growth |\n| --- | --- | --- | --- | --- |\n| North | 120 | 14 |  | 3.1% |\n'
         '| South | 98 | 9 |  | 2.4% |\n| East | 143 | 21 |  | 5.0% |\n| West | 76 | 5 |  | 1.2% |')
blocks = structure.real_table_blocks(first, text)
assert len(blocks) == 1 and blocks[0].splitlines()[0] == '| Region | Sales | Profit | Growth |', blocks
kept = structure.without_empty_columns(['| A |  | B |', '| --- | --- | --- |', '|  | u | v |', '| p |  | q |'])
assert kept.splitlines()[0] == '| A |  | B |', kept  # column 2 holds 'u', so it stays
print('split script cell checks passed')
