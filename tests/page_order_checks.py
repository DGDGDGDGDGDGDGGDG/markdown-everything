"""Whole-page reading order: the halves of a spread, dates on a three-column page that look like a row of figures,
and the score that measures order. Pages are constructed here; none is a held-out page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import pdfengine  # noqa: E402
import structure  # noqa: E402
from reading_order_score import score_page  # noqa: E402


def opened(document):
    return pdfengine.open(stream=document.tobytes(), filetype='pdf')[0]


# 1. Two pages saved as one wide page, the right one on a dark background: the left is read whole, then the right.
def wide(width, height=600):
    document = pymupdf.open()
    page = document.new_page(width=1200, height=height)
    page.draw_rect((1200 - width, 0, 1200, height), color=None, fill=(.1, .15, .2))
    for i in range(6):
        page.insert_text((60, 100 + 40 * i), f'left page line number {i} of the list', fontsize=14)
        page.insert_text((660, 120 + 40 * i), f'right page figure {i} is {i}49,603', fontsize=14, color=(1, 1, 1))
    return opened(document)


spread = wide(600)
assert structure.spread(spread) == [(0, 0, 600, 600), (600, 0, 1200, 600)]
text = structure.page_text(spread, [])[0]
assert text.index('left page line number 5') < text.index('right page figure 0'), text
# A side bar that is not half the page, and a tall page, are not spreads.
assert structure.spread(wide(300)) == []
assert structure.spread(wide(600, height=900)) == []


# 2. Three columns of prose whose lines carry dates and notice numbers are not a table of figures.
def columns(line):
    document = pymupdf.open()
    page = document.new_page(width=612, height=792)
    for c in range(3):
        for i in range(30):
            page.insert_text((40 + 180 * c, 60 + 11 * i), line.format(c=c, i=i), fontsize=8)
    return opened(document)


dated = columns('col {c} row {i}: the notice at 84 FR 40213')
assert structure.figure_rows(dated.get_text('words')) >= 5  # read across the page, the rows look like figures
assert structure.set_in_three_columns(dated) and not structure.number_table(dated)
text = structure.page_text(dated, [])[0]
assert text.index('col 0 row 29') < text.index('col 1 row 0:'), text[:300]


# 3. The score: moved blocks cost pairs, a sidebar may sit anywhere in one piece, missing text is counted apart.
case = {'main': ['alpha one', 'beta two', 'gamma three'], 'float': [['side start', 'side end']]}
assert score_page(case, 'alpha one beta two gamma three side start side end') == (10, 10, 0)
assert score_page(case, 'side start side end alpha one beta two gamma three') == (10, 10, 0)
assert score_page(case, 'alpha one side start beta two side end gamma three') == (9, 10, 0)
assert score_page(case, 'beta two alpha one gamma three side start side end') == (9, 10, 0)
assert score_page(case, 'alpha one gamma three side start side end') == (6, 6, 1)
print('page order checks passed')
