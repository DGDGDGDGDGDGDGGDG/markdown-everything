"""Headings are written as Markdown headings, ruled two-column tables are tables, and tables stay apart."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import headings  # noqa: E402
import pdfengine  # noqa: E402
import structure  # noqa: E402

page = '## Page 1\n\n2.1 Method\nText of the section.\n\n| 2.1 Method |\n\n4\n\nResults\nMore text.\n\nA long title that is\nset over two lines'
marked, changes = headings.mark(page, [(1, '2.1 Method'), (0, '4 Results'), (0, 'A long title that is set over two lines')])
assert '\n#### 2.1 Method\n' in marked and '| 2.1 Method |' in marked
assert '\n### 4 Results\n' in marked and marked.endswith('### A long title that is set over two lines')
assert [c[2] for c in changes] == [1, 3, 2]
assert all(marked.split('\n')[at] == text for at, text, _ in changes)

one = '| a | b |\n| --- | --- |\n| 1 | 2 |'
assert structure.parted_tables(f'{one}\n{one}') == f'{one}\n\n{one}'
assert structure.parted_tables(f'{one}\n\n{one}') == f'{one}\n\n{one}'

junk = '| Some prose | | | | | | 1 | 118.5 |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n| | | | | | | 2 | 123.7 |'
table = {'header': ['Trial', 'Distance'], 'rows': [['1', '118.5'], ['2', '123.7']]}
assert structure.unframed_leftovers(junk, [table]) == 'Some prose 1 118.5\n2 123.7'
assert structure.unframed_leftovers(junk, []) == junk

# the same table badly split, as wide as the found one, stays a table
split = '| | 1 2 3 | | | | |\n| --- | --- | --- | --- | --- | --- |\n| Ours | 70.7 83.4 78.5 | | | | |'
found = {'header': [''] + ['x'] * 5, 'rows': [['Ours', '70.7 83.4 78.5', '', '', '', '']]}
assert structure.unframed_leftovers(split, [found]) == split


def headed(text, title):
    return [line for line in headings.mark(text, [(0, title)])[0].split('\n') if line.startswith('#')]


assert headed('The office said costs\nincreased, and will\ncontinue to do so.', 'increased, and will') == []
assert headed('Changes between the\n2015 and 2018 releases\n\nText.', 'Changes between the') \
    == ['### Changes between the 2015 and 2018 releases']
assert headed('GENERAL INFOR-\nMATION\n\nText.', 'MATION') == ['### GENERAL INFORMATION']
assert headed('Base\n\n1x1', 'Base') == []
assert headings.mark('MISSION\n\nVISION', [(0, 'MISSION'), (0, 'VISION')])[0] == '### MISSION\n\n### VISION'


def rows_read(rows, rules, xs):
    doc = pymupdf.open()
    sheet = doc.new_page()
    for i, row in enumerate(rows):
        for x, text in zip(xs, row):
            sheet.insert_text((x, 100 + 20 * i), text, fontsize=10)
    for y in rules:
        sheet.draw_line((70, y), (440, y), width=.5)
    with pdfengine.open(stream=doc.tobytes()) as document:
        return [[t['header']] + t['rows'] for t in structure.rule_tables(document[0])]


FIGURES = [('', 'Number of areas'), ('First list', '14'), ('Areas added', '33'), ('Areas removed', '18'), ('List today', '27')]
assert rows_read(FIGURES, (86, 106, 126, 146, 166, 186), (80, 340)) == [[list(r) for r in FIGURES]]
SETTINGS = [('Param', 'Value'), ('Optimizer', 'AdamW'), ('Schedule', 'constant through each phase'),
            ('Activation', 'GeLU'), ('Heads', 'two heads only')]
assert rows_read(SETTINGS, (86, 106, 186), (80, 220)) == [[list(r) for r in SETTINGS]]
# two columns of prose between rules are no table
PROSE = [('The first column of the page says', 'and the second column carries on'),
         ('that the text of one column is read', 'with words of another kind beside it'),
         ('before the other one is started and', 'so nothing here is a label and value'),
         ('a reader would follow it downwards', 'until the end of the printed column.'),
         ('This is the usual way of a journal.', 'It is not to be written as a table.')]
assert rows_read(PROSE, (86, 106, 186), (80, 270)) == []
print('table and heading shape checks passed')
