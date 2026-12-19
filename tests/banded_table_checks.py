"""Tables marked by vertical rules with one horizontal rule, or by shaded alternate rows and no lines; a note under
the table stays out of it. Constructed pages; none is held out. Negative pages must give no table."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402

ROWS = (('Alpha', '71.2', '90.1'), ('Bravo', '74.8', '92.3'), ('Charlie', '78.5', '94.0'), ('Delta', '80.1', '95.2'))
XS = (90, 200, 300)


def tables_of(draw):
    doc = pymupdf.open()
    draw(doc.new_page(width=500, height=500))
    return structure.checked_tables(pdfengine.open(stream=doc.tobytes())[0])[0]


def text(page, x, y, value, size=10):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def fill_rows(page, y0, pitch):
    for x, v in zip(XS, ('Model', 'Top-1', 'Top-5')):
        text(page, x, y0 - 6, v)
    for i, row in enumerate(ROWS):
        for x, v in zip(XS, row):
            text(page, x, y0 + 18 + pitch * i, v)


def vertical_rules(page, note=False):
    for x in (80, 190, 290, 390):
        page.draw_line((x, 100), (x, 200), width=.8)
    page.draw_line((80, 120), (390, 120), width=.8)
    fill_rows(page, 120, 17)
    if note:
        text(page, 80, 215, 'Note: results are averaged over three runs.', 8)


t = tables_of(vertical_rules)
assert len(t) == 1 and t[0]['header'] == ['Model', 'Top-1', 'Top-5'] and t[0]['rows'][3] == ['Delta', '80.1', '95.2'], t
t = tables_of(lambda p: vertical_rules(p, True))
assert len(t) == 1 and len(t[0]['rows']) == 4 and not any('Note' in c for r in t[0]['rows'] for c in r), t


def zebra(page, note=False):
    for i in range(0, 5, 2):
        page.draw_rect((80, 100 + 20 * i, 390, 120 + 20 * i), color=None, fill=(.88, .88, .88))
    fill_rows(page, 120, 20)
    if note:
        text(page, 80, 214, 'Note: averaged over three runs.', 8)


t = tables_of(zebra)
assert len(t) == 1 and t[0]['header'] == ['Model', 'Top-1', 'Top-5'] and t[0]['rows'][1] == ['Bravo', '74.8', '92.3'], t
t = tables_of(lambda p: zebra(p, True))
assert len(t) == 1 and len(t[0]['rows']) == 4 and t[0]['bbox'][3] < 212, t


# Negative: shaded lines of prose are not a table.
def shaded_prose(page):
    lines = ('The method averages the results of three separate runs',
             'and reports the best value found on each of the data sets,',
             'which keeps the comparison fair between the models that',
             'were trained for different lengths of time overall today')
    for i in range(0, 4, 2):
        page.draw_rect((80, 100 + 14 * i, 400, 114 + 14 * i), color=None, fill=(.88, .88, .88))
    for i, line in enumerate(lines):
        text(page, 84, 111 + 14 * i, line)


assert tables_of(shaded_prose) == []


# Negative: two vertical rules around prose (a side bar) are not a table.
def sidebar(page):
    for x in (80, 300, 390):
        page.draw_line((x, 100), (x, 200), width=.8)
    for i in range(8):
        text(page, 84, 112 + 11 * i, 'A line of running text in a box')


assert tables_of(sidebar) == []
# A note in a last row of a drawn grid is text under the table, not a row; a total row stays.
def grid(page, last, full=False):
    for i in range(6):
        page.draw_line((80, 100 + 20 * i), (390, 100 + 20 * i), width=.8)
    for x in (80, 190, 290, 390):
        page.draw_line((x, 100), (x, 220 if full else 200), width=.8)
    page.draw_line((80, 220), (390, 220), width=.8)
    for x in (80, 390):
        page.draw_line((x, 200), (x, 220), width=.8)
    for i, row in enumerate((('Model', 'Top-1', 'Top-5'),) + ROWS):
        for x, v in zip(XS, row):
            text(page, x, 114 + 20 * i, v)
    for x, v in zip(XS, last):
        if v:
            text(page, x, 214, v, 9)


t = tables_of(lambda p: grid(p, ('Note: averaged over three runs.', '', '')))
assert len(t) == 1 and len(t[0]['rows']) == 4 and t[0]['bbox'][3] < 208, t
t = tables_of(lambda p: grid(p, ('Total', '300.0', '400.0'), True))
assert len(t) == 1 and t[0]['rows'][-1] == ['Total', '300.0', '400.0'], t

# Built by LaTeX: interior vertical rules and one \\hline; then a table with shaded alternate rows and a note.
page = pdfengine.open(ROOT / 'tests' / 'data' / 'banded_tables.pdf')[0]
t = structure.checked_tables(page)[0]
assert len(t) == 2 and t[0]['header'] == ['Model', 'Top-1', 'Top-5'] and len(t[0]['rows']) == 4, t
assert t[1]['header'] == ['Model', 'Top-1', 'Top-5'] and t[1]['rows'][-1] == ['Echo', '81.0', '96.0'], t
print('banded table checks passed')
