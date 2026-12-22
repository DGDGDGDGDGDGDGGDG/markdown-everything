"""Column rules that start at different heights under nested headings, and a booktabs table that fills the page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402


def page_of(draw):
    doc = pymupdf.open()
    draw(doc.new_page(width=600, height=800))
    return pdfengine.open(stream=doc.tobytes())[0]


def text(page, x, y, value, size=8):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


# 1. Rules under a nested heading start lower than the rules between its groups; row labels are dotted out.
def stepped(page):
    for x, top in ((100, 100), (170, 125), (240, 125), (310, 100), (380, 100), (450, 100)):
        page.draw_line((x, top), (x, 300))
    text(page, 50, 120, 'Period')
    text(page, 140, 115, 'Exchange indexes')
    for x, name in ((105, 'Composite'), (175, 'Financial'), (245, 'Energy'), (315, 'Industry'), (385, 'Dividend'), (455, 'Earnings')):
        text(page, x, 135, name)
    for i in range(10):
        text(page, 40, 155 + 13 * i, f'{2009 + i} ..............')
        for k in range(6):
            text(page, 115 + 70 * k, 155 + 13 * i, f'{i}{k}.25')


tables = structure.checked_tables(page_of(stepped))[0]
assert len(tables) == 1, tables
rows = [[c for c in row] for row in tables[0]['rows']]
assert len(rows) == 10 and len(rows[0]) == 7, rows
assert rows[3][0].startswith('2012') and rows[3][1:] == [f'3{k}.25' for k in range(6)], rows[3]


# 2. Booktabs whose body is more than six tenths of the page height.
def tall(page):
    for y in (80, 100, 700):
        page.draw_line((100, y), (500, y))
    for x, name in ((120, 'Name'), (280, 'First'), (420, 'Second')):
        text(page, x, 93, name)
    for i in range(20):
        for x, value in ((120, f'item{i}'), (290, str(i + 3)), (430, str(i + 50))):
            text(page, x, 118 + 30 * i, value)


tables = structure.checked_tables(page_of(tall))[0]
assert len(tables) == 1 and ['item7', '10', '57'] in tables[0]['rows'], tables
print('stepped and page-long rule tables passed')
