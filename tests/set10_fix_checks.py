"""Tables of dotted leaders, tables with no rules, wrapped row labels, figure rows with minus signs, as constructed pages."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402


def page_of(draw, height=500):
    doc = pymupdf.open()
    draw(doc.new_page(width=500, height=height))
    return pdfengine.open(stream=doc.tobytes())[0]


def text(page, x, y, value, size=8):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


# 1. A citation dotted out to a control number, two blocks side by side: each block is a two-column table with its heading.
def leaders(page):
    for x in (60, 270):
        text(page, x + 10, 60, 'Citation')
        text(page, x + 120, 60, 'Control No.')
        for i in range(12):
            text(page, x, 80 + 9 * i, f'721.{10378 + i + (x > 100) * 100}' + ' ' + '.' * 40)
            text(page, x + 120, 80 + 9 * i, '2070-0012')


tables = structure.checked_tables(page_of(leaders))[0]
assert len(tables) == 2 and all(len(t['rows']) == 12 and t['header'] == ['Citation', 'Control No.'] for t in tables), tables
assert tables[0]['rows'][0] == ['721.10378', '2070-0012'] and all(t.get('leaders') for t in tables), tables


# 1b. Eight dotted lines of a table of contents (labels of several words, page numbers at the right margin) are no table.
def contents(page):
    for i in range(12):
        text(page, 60, 80 + 9 * i, f'Chapter {i + 1} of the long story about something' + ' ' + '.' * 30)
        text(page, 400, 80 + 9 * i, str(5 + 10 * i))


assert not [t for t in structure.checked_tables(page_of(contents))[0] if t.get('leaders')]


# 2. A small table with no rules: cells set apart by wide gaps, one over another in columns, two heading lines.
def loose(page):
    text(page, 150, 80, 'Code tokens')
    text(page, 250, 80, 'Code web docs')
    text(page, 150, 92, 'Total code')
    text(page, 215, 92, 'Python')
    for i, row in enumerate((('LaMDA 137B', '-', '-', '18B'), ('Codex 12B', '100B', '100B', '-'),
                             ('PaLM 540B', '39B', '2.7B', '-'), ('PaLM-Coder 540B', '46.8B', '8.7B', '-'))):
        for x, v in zip((60, 150, 215, 290), row):
            text(page, x, 110 + 12 * i, v)


tables = [t for t in structure.checked_tables(page_of(loose))[0] if t.get('loose')]
assert len(tables) == 1 and ['PaLM 540B', '39B', '2.7B', '-'] in tables[0]['rows'], tables
assert ['', 'Total code', 'Python', ''] in tables[0]['rows'] or ['', 'Total code', 'Python', ''] == tables[0]['header'], tables


# 2b. Three columns of prose set apart by gutters are no table.
def prose(page):
    words = 'the committee reported that the amendment was agreed to after a long debate on the floor'.split()
    for c in range(3):
        for i in range(15):
            text(page, 50 + 150 * c, 80 + 10 * i, ' '.join(words[(i + c) % 5:(i + c) % 5 + 9]))


assert not [t for t in structure.checked_tables(page_of(prose))[0] if t.get('loose')]


# 3. A row label that wraps: its last word stands indented on the next line and the first reading left it loose.
def wrapped(page):
    for i, (n, label, tail, a, b) in enumerate((('175', 'GAMING TECHNOLOGY IN SUPPORT OF ARMY', 'TRAINING.', '1,950', '1,950'),
                                                 ('176', 'CALIBRATION SETS', None, '2,511', '2,511'),
                                                 ('177', 'INTEGRATED FAMILY OF TEST EQUIPMENT', '(IFTE).', '78,578', '77,214'),
                                                 ('178', 'MODIFICATION OF EQUIP-', 'MENT.', '32,485', '32,485'))):
        y = 100 + 30 * i
        text(page, 60, y, n)
        text(page, 90, y, label)
        text(page, 350, y, a)
        text(page, 420, y, b)
        if tail:
            text(page, 97, y + 9, tail)


content = '\n'.join(['| 175 | GAMING TECHNOLOGY IN SUPPORT OF ARMY | | 1,950 | 1,950 |', 'TRAINING.',
                     '| 176 | CALIBRATION SETS | | 2,511 | 2,511 |',
                     '| 177 | INTEGRATED FAMILY OF TEST EQUIPMENT | | 78,578 | 77,214 |', '(IFTE).',
                     '| 178 | MODIFICATION OF EQUIP- | | 32,485 | 32,485 |', 'MENT.'])
fixed = structure.wrapped_item_labels(content, page_of(wrapped))
assert '| 175 | GAMING TECHNOLOGY IN SUPPORT OF ARMY TRAINING. |' in fixed and '\nTRAINING.' not in fixed, fixed
assert 'TEST EQUIPMENT (IFTE). |' in fixed and 'MODIFICATION OF EQUIPMENT. |' in fixed and '(IFTE).\n' not in fixed, fixed


# 4. A row of four figures with minus signs written as en dashes counts as a figure row (word tuples as page_words gives them).
def word(x, y, value):
    return (x, y, x + 20, y + 8, value, 0, 0, 0)


rows = [[word(40, 100 + 12 * i, '4030'), word(225, 100 + 12 * i, '\u201322'), word(258, 100 + 12 * i, '\u201316'), word(291, 100 + 12 * i, '\u201316')]
        for i in range(6)]
assert structure.figure_rows([w for row in rows for w in row]) == 6


# 2c. The same cells among drawn boxes and arrows are the labels of a figure, not a table.
def figure(page):
    loose(page)
    page.draw_rect((140, 70, 380, 160), width=.8)


assert not [t for t in structure.checked_tables(page_of(figure))[0] if t.get('loose')]
print('ok')
