"""Two columns whose lines do not stand level, repeated lines, group names parted by faint rules, leaning acute signs."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import heldout_score  # noqa: E402
import pdfengine  # noqa: E402
import structure  # noqa: E402
import textlayer  # noqa: E402


def document(draw):
    doc = pymupdf.open()
    draw(doc.new_page(width=600, height=800))
    return doc


def page_of(draw):
    return pdfengine.open(stream=document(draw).tobytes())[0]


def text(page, x, y, value, size=9):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


# 1. Two columns of prose, the right one set a few points lower, with rows of figures in the left one.
def columns(page):
    text(page, 200, 40, 'R U N N I N G   H E A D', 9)
    for i in range(30):
        text(page, 40, 80 + 13 * i, f'left line {i} holds the words of the first column here')
        if i < 24:
            text(page, 320, 86 + 13 * i, f'right line {i} holds the words of the second column here')
    for i in range(7):
        for k in range(5):
            text(page, 325 + 45 * k, 420 + 13 * i, f'{i}{k}.5')


page = page_of(columns)
parts = structure.column_parts(structure.page_words(page), page.rect.width)
assert parts and len(parts[0]) >= 300 and len(parts[1]) >= 240, parts and [len(p) for p in parts]
written, _ = structure.page_text(page, [])
assert written.index('left line 29') < written.index('right line 0'), written[:600]
assert all(f'left line {i} holds the words of the first column here' in written for i in range(30))
assert '00.5 01.5 02.5 03.5 04.5' in written


# 2. A table of figures set across the whole page keeps its rows, and the columns round it are still read as columns.
def across(page):
    for i in range(12):
        text(page, 40, 80 + 13 * i, f'left line {i} holds the words of the first column here')
        text(page, 320, 80 + 13 * i, f'right line {i} holds the words of the second column here')
    for i in range(6):
        for k in range(8):
            text(page, 60 + 65 * k, 300 + 13 * i, f'{i}{k}.5')


page = page_of(across)
parts = structure.column_parts(structure.page_words(page), page.rect.width)
assert parts and sum(w[4].endswith('.5') for w in parts[2]) == 48, parts and [len(p) for p in parts]
written, _ = structure.page_text(page, [])
assert written.index('left line 11') < written.index('right line 0'), written
assert all(' '.join(f'{i}{k}.5' for k in range(8)) in written for i in range(6)), written


# 2b. Row names of several words do not let the two halves of such a table be taken for columns of prose.
def wordy_table(page):
    for i in range(6):
        text(page, 40, 80 + 13 * i, f'Large model trained on everything {i}', 9)
        for k in range(6):
            text(page, 240 + 55 * k, 80 + 13 * i, f'{i}{k}.5')
    for i in range(30):
        text(page, 40, 200 + 13 * i, f'left line {i} holds the words of the first column here')
        text(page, 320, 206 + 13 * i, f'right line {i} holds the words of the second column here')


page = page_of(wordy_table)
written, _ = structure.page_text(page, [])
assert all(f'Large model trained on everything {i} ' + ' '.join(f'{i}{k}.5' for k in range(6)) in written for i in range(6)), written
assert written.index('left line 29') < written.index('right line 0'), written


# 2c. Columns under a full-width figure whose labels reach across the page.
def under_figure(page):
    for i in range(10):
        text(page, 90, 60 + 13 * i, f'label {i} inside the drawn figure that runs right across the page from side to side here')
    for i in range(30):
        text(page, 40, 220 + 13 * i, f'left line {i} holds the words of the first column here')
        text(page, 320, 226 + 13 * i, f'right line {i} holds the words of the second column here')


page = page_of(under_figure)
written, _ = structure.page_text(page, [])
assert written.index('left line 29') < written.index('right line 0'), written

# 3. A line the page prints twice is not dropped as the empty heading of a table, one already written twice is.
content = 'a relationship with the parent of a\nother words\n| a relationship with the parent of a |\n| --- |\nend'
printed = 'a  relationship with the parent of a\nother words\na relationship with the parent of a\nend'
assert structure.drop_empty_tables(content, printed).count('a relationship with the parent of a') == 2
assert structure.drop_empty_tables(content, 'a relationship with the parent of a').count('a relationship') == 1


# 4. Groups of rows parted by pale rules, each named once half way down.
def grouped(page):
    for y, shade in ((100, 0), (118, 0), (133, .9), (163, .9), (193, .9), (223, .9), (253, 0)):
        page.draw_line((100, y), (460, y), color=(shade, shade, shade), width=.6)
    for x, value in ((105, 'Model'), (200, 'Size'), (280, 'First'), (360, 'Second')):
        text(page, x, 112, value)
    for x, value in ((105, 'Single'), (200, '6B'), (280, '5.1'), (360, '5.2')):
        text(page, x, 128, value)
    for group in range(4):
        text(page, 105, 152 + 30 * group, f'Name{group}')
        for row in range(2):
            y = 145 + 30 * group + 13 * row
            for x, value in ((200, f'{row + 7}B'), (280, f'{group}{row}.1'), (360, f'{group}{row}.2')):
                text(page, x, y, value)


tables = structure.checked_tables(page_of(grouped))[0]
names = ['Single'] + [f'Name{g}' for g in range(4) for _ in range(2)]
assert len(tables) == 1 and [row[0] for row in tables[0]['rows']] == names, tables


# 5. An acute sign typed as an apostrophe leans on the letter after it; an accent sits over its middle.
def span(*chars):
    return [{'chars': [(ord(c), 0, (x0, 10), (x0, 0, x1, 10)) for c, x0, x1 in chars]}]


assert not textlayer.overlaid_accents(span(('O', 10, 17), ('\u00b4', 17, 20), ('C', 18, 25)), {'O\u00b4Connor'})
assert textlayer.overlaid_accents(span(('\u00b4', 18, 21), ('c', 17, 22)), {'Vi\u00b4c'}) == {'Vi\u00b4c': 'Vi\u0107'}

# 6. The reading-order count of the scorer: columns written line by line across the page split neighbours.
def two_columns(page):
    for x, side in ((40, 'left'), (320, 'right')):
        for i in range(24):
            text(page, x, 80 + 13 * i, f'{side} line {i} holds the words of the {side} column')


folder = ROOT / 'tmp'
folder.mkdir(exist_ok=True)
document(two_columns).save(str(folder / 'column-parts.pdf'))
by_column = '\n'.join(f'{side} line {i} holds the words of the {side} column' for side in ('left', 'right') for i in range(24))
across_page = '\n'.join(f'left line {i} holds the words of the left column right line {i} holds the words of the right column'
                        for i in range(24))
good = heldout_score.broken_neighbours(folder / 'column-parts.pdf', [by_column])
bad = heldout_score.broken_neighbours(folder / 'column-parts.pdf', [across_page])
assert good[0] == 0 and good[1] >= 40 and bad[0] >= 20, (good, bad)
assert heldout_score.lost_lines(folder / 'column-parts.pdf', [by_column])[0] == 0
assert heldout_score.lost_lines(folder / 'column-parts.pdf', [by_column.split('right line 0')[0]])[0] == 24
(folder / 'column-parts.pdf').unlink()

# 7. Three columns of a gazette, parted by gutters narrower than the usual cut asks for.
boxes = [(166, 20, 447, 28, 'head')]
for column, x in enumerate((45, 221, 397)):
    boxes += [(x, 40 + 10 * i, x + 168, 49 + 10 * i, (column, i)) for i in range(40)]
items, columns = structure.reading_order(boxes)
assert columns and items == ['head'] + [(c, i) for c in range(3) for i in range(40)], items[:8]

print('column parts checks passed')
