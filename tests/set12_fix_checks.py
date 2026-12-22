"""Columns parted by short rule pieces, leader-dotted labels left of them, label-and-text rows, overlaid accents."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402
import textlayer  # noqa: E402


def page_of(draw, width=500):
    doc = pymupdf.open()
    draw(doc.new_page(width=width, height=500))
    return pdfengine.open(stream=doc.tobytes())[0]


def text(page, x, y, value, size=8):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


# 1. Column rules drawn as one short piece per row, row labels dotted out to the first of them, last column open.
def dotted(page):
    for x in (260, 320, 380):
        for i in range(12):
            page.draw_line((x, 70 + 8 * i), (x, 77.8 + 8 * i))
    for x, value in ((270, '2023'), (330, '2024'), (390, '2025')):
        text(page, x, 76, value)
    for i in range(1, 11):
        label = f'Item number {i} '
        while pymupdf.get_text_length(label + '.', 'helv', 8) < 200:
            label += '.'
        text(page, 57, 77 + 8 * i, label)
        for x, value in ((270, f'{i},100'), (330, f'{i},200'), (390, f'{i},300')):
            text(page, x, 77 + 8 * i, value)


tables = structure.checked_tables(page_of(dotted))[0]
assert len(tables) == 1 and any(row[0].startswith('Item number 3') and row[1:] == ['3,100', '3,200', '3,300']
                                for row in tables[0]['rows']), tables


# 2. A label column beside running text, the rows parted by rules of one width.
def labelled(page):
    for y in (60, 80, 130, 150):
        page.draw_line((60, y), (440, y))
    text(page, 65, 73, 'Prompt')
    text(page, 150, 73, 'Can you tell me what started the long argument about the harbour wall?')
    text(page, 65, 93, 'Answer')
    for i in range(3):
        text(page, 150, 93 + 12 * i, 'The wall was first proposed after the storm damaged the older jetty badly.')
    text(page, 65, 143, 'Truth')
    text(page, 150, 143, 'A storm.')


tables = structure.checked_tables(page_of(labelled))[0]
assert tables and tables[0]['header'][0] == 'Prompt' and [r[0] for r in tables[0]['rows']] == ['Answer', 'Truth'], tables
assert tables[0]['rows'][1][1] == 'A storm.'


# 3. An accent sign drawn over the letter after it is joined to that letter; a quoted `name` in code is left alone.
def span(*chars):
    return [{'chars': [(ord(c), 0, (x0, 100), (x0, 92, x1, 102)) for c, x0, x1 in chars]}]


fixes = textlayer.overlaid_accents(span(('m', 10, 17), ('\u00b4', 17.5, 20.5), ('e', 17, 21)), {'m\u00b4edecin', 'other'})
assert fixes == {'m\u00b4edecin': 'm\u00e9decin'}, fixes
assert textlayer.composed('Un m\u00b4edecin ici', fixes) == 'Un m\u00e9decin ici'
assert not textlayer.overlaid_accents(span(('`', 10, 14), ('e', 14, 18)), {'`e'})
print('set12 fix checks passed')
