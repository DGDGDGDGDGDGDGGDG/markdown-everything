"""A table in one box with no inner rules, a contents list with dotted leaders, and a split row of program output."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import banded_tables  # noqa: E402
import structure  # noqa: E402

NAMES = [['Alpha', 'Beta', 'Gamma', 'Delta', 'Zeta'], ['Kappa', 'Lambda', 'Mu', 'Nu', 'Xi'],
         ['Rho', 'Sigma', 'Tau', 'Phi', 'Chi']]


def boxed(rows, arrow=False):
    page = pymupdf.open().new_page()
    page.draw_rect(pymupdf.Rect(70, 90, 530, 100 + 18 * len(rows)))
    if arrow:
        page.draw_line(pymupdf.Point(130, 110), pymupdf.Point(170, 110))
    for i, row in enumerate(rows):
        for k, cell in enumerate(row):
            page.insert_text((100 + 90 * k - pymupdf.get_text_length(cell, fontsize=11) / 2, 108 + 18 * i), cell, fontsize=11)
    return banded_tables.boxed_grids(page, structure.placed_words(page), page.get_drawings())


found = boxed(NAMES)
assert len(found) == 1, found
assert [found[0]['header'], *found[0]['rows']] == NAMES, found
assert not boxed(NAMES, arrow=True)  # shapes among the words make it a figure
assert not boxed([['This line is a sentence of boxed text.'] for _ in range(4)])

ENTRIES = ['Preface', 'Getting started', 'Binary search', 'A better way to search', 'Running time', 'Selection sort',
           'How memory works', 'Arrays and lists', 'Recursion', 'The call stack']
page = pymupdf.open().new_page()
for i, entry in enumerate(ENTRIES):
    page.insert_text((72, 100 + 18 * i), entry, fontsize=11)
    page.insert_text((300, 100 + 18 * i), '. . . . . . . . . . . . . . . . . . . .', fontsize=11)
    number = str(3 * i + 1)
    page.insert_text((450 - pymupdf.get_text_length(number, fontsize=11), 100 + 18 * i), number, fontsize=11)
listed = banded_tables.page_number_lists(page, structure.placed_words(page))
assert len(listed) == 1, listed
assert [listed[0]['header'], *listed[0]['rows']][1] == ['Getting started', '4'], listed

block = ['  gender decision     n\n1 male   not          3\n2 male   promoted    21']
assert structure.whole_source_rows('a\n1 male not\n\n3\n2 male promoted 21\nb', block) == 'a\n1 male not 3\n2 male promoted 21\nb'
assert structure.whole_source_rows('1 male not guilty\n3', block) == '1 male not guilty\n3'

print('boxed and listed table checks passed')
