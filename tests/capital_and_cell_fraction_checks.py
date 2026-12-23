"""Capitals that keep a lowercase code, stacked fractions in ruled table cells, and a flat fraction left in its line."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import banded_tables  # noqa: E402
import structure  # noqa: E402
import textlayer  # noqa: E402


class Drawn:
    """A page whose glyphs stand as tall as given."""

    def __init__(self, glyphs):
        self.chars = [{'c': c, 'origin': (0, 10), 'ink': (0, 10 - height, 1, 10)} for c, height in glyphs]

    def get_text(self, kind):
        return {'blocks': [{'lines': [{'spans': [{'chars': self.chars}]}]}]}


assert textlayer.capital_case('TAx rules', Drawn([('T', 6), ('a', 6), ('x', 6)])) == 'TAX rules'
assert textlayer.capital_case('mAP score', Drawn([('m', 4.5), ('A', 7), ('P', 7)])) == 'mAP score'
assert textlayer.capital_case('MeV beam', Drawn([('M', 7), ('e', 4.5), ('V', 7)])) == 'MeV beam'

page = pymupdf.open().new_page()
for x in (210, 290, 370):
    page.draw_line(pymupdf.Point(x, 90), pymupdf.Point(x, 210))
page.draw_line(pymupdf.Point(100, 112), pymupdf.Point(500, 112))


def put(x, y, text):
    page.insert_text((x, y), text, fontsize=10)


for x, text in ((110, 'Outcome'), (220, 'Payout'), (300, 'Chance'), (380, 'Change')):
    put(x, 105, text)
for i, (name, paid, top, change) in enumerate((('Death', '900', '1', '(900 - 20) = 880'),
                                               ('Injury', '500', '2', '(500 - 20) = 480'),
                                               ('Neither', '0', '97', '(0 - 20) = -20'))):
    y = 135 + 28 * i
    put(110, y, name)
    put(220, y, paid)
    put(380, y, change)
    put(320, y - 7, top)
    page.draw_line(pymupdf.Point(315, y - 4), pymupdf.Point(345, y - 4))
    put(320, y + 6, '100')
drawings = page.get_drawings()
upright, flat, _ = banded_tables.pieces(page, drawings)
tables = banded_tables.ruled_columns(page, structure.placed_words(page), upright, flat)
assert len(tables) == 1, tables
assert tables[0]['rows'][1] == ['Injury', '500', '(2)/(100)', '(500 - 20) = 480'], tables

page = pymupdf.open().new_page()
page.insert_text((72, 100), 'Half circle =', fontsize=10)
page.insert_text((137, 94), '1', fontsize=10)
page.draw_line(pymupdf.Point(136, 97), pymupdf.Point(145, 97))
page.insert_text((137, 106), '2', fontsize=10)
page.insert_text((148, 100), 'pi or about 1.57', fontsize=10)
assert structure.mend_inline_fractions('Half circle = 1 2 pi or about 1.57', page) == 'Half circle = (1)/(2) pi or about 1.57'
assert structure.mend_inline_fractions('rows 1 2 pi', page) == 'rows 1 2 pi'

print('capital and cell fraction checks passed')
