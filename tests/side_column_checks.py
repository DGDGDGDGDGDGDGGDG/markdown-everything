"""Three columns with a name list or lines run over a gutter, a figure the text runs beside, the split-line count."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import cross_check  # noqa: E402
import heldout_score  # noqa: E402
import pdfengine  # noqa: E402
import structure  # noqa: E402

# 1. A list of names makes most lines of the third column short; the three columns are still read one by one.
boxes = []
for column, x in enumerate((45, 221, 397)):
    boxes += [(x, 40 + 10 * i, x + 168, 49 + 10 * i, (column, i)) for i in range(40)]
boxes += [(400, 440 + 10 * i, 425, 449 + 10 * i, (2, 40 + i)) for i in range(60)]
items, columns = structure.reading_order(boxes)
assert columns and items.index((0, 39)) < items.index((1, 0)) < items.index((1, 39)) < items.index((2, 0))


# 1b. The lines that follow one another on such a page include the step from the foot of a column to the next.
words = [(x, 40 + 10 * i, x + 168, 49 + 10 * i, f'c{c}l{i}', 3 * c, i, 0) for c, x in enumerate((45, 221, 397))
         for i in range(40)]
pairs = structure.column_pairs(words)
assert ('c0l39', 'c1l0') in pairs and ('c1l39', 'c2l0') in pairs and len(pairs) == 119, len(pairs)
assert structure.column_pairs(words[:80]) == []

# 2. A line that runs on over a gutter is cut where the next column begins; a heading across the page is not.
def line(x0, x1, y, key):
    return [(x0, y, x1, y + 9, key)]


lines = {(c, i): line(x, x + 168, 40 + 10 * i, f'{c}-{i}') for c, x in enumerate((45, 221, 397)) for i in range(20)}
lines['run'] = line(45, 130, 300, 'end of') + line(132, 213, 300, 'left') + line(221, 300, 300, 'next')
lines['head'] = line(150, 300, 20, 'ACROSS') + line(304, 450, 20, 'PAGE')
cut = structure.at_column_gutters(lines)
assert [w[4] for w in cut['run']] == ['end of', 'left'] and [w[4] for w in cut[('run', 1)]] == ['next']
assert cut['head'] == lines['head']


# 3. A narrow figure with its caption that the body runs beside is written after the body.
def beside(page):
    for i in range(30):
        page.insert_text((60, 80 + 12 * i), f'body line {i} of the text that runs beside the figure', fontsize=10)
    for i, label in enumerate(('first legend entry', 'second legend entry', 'third legend entry')):
        page.insert_text((380, 86 + 12 * i), label, fontsize=9)
    page.insert_text((372, 200), 'Figure 5: the caption of it', fontsize=9)
    page.insert_text((372, 212), 'goes on for a second line', fontsize=9)


doc = pymupdf.open()
beside(doc.new_page(width=600, height=800))
page = pdfengine.open(stream=doc.tobytes())[0]
side, pairs = structure.side_figure(structure.page_words(page), page.rect.width)
assert side and len(pairs) >= 20, (len(side), len(pairs))
written, _ = structure.page_text(page, [])
assert written.index('body line 29') < written.index('first legend entry') < written.index('Figure 5'), written
assert cross_check.parted(written, pairs) == 0
assert cross_check.parted(written.replace('\n', '\nfirst legend entry\n'), pairs) == len(pairs)

# 3b. The caption of a figure in the right-hand column of an ordinary two-column page stays in that column.
def two_wide_columns(page):
    for i in range(30):
        page.insert_text((45, 80 + 12 * i), f'left line {i} holds the words of the first column here', fontsize=10)
    page.insert_text((360, 250), 'Figure 9: a panel', fontsize=9)
    for i in range(18):
        page.insert_text((312, 290 + 12 * i), f'right line {i} holds the words of the other column', fontsize=10)


doc = pymupdf.open()
two_wide_columns(doc.new_page(width=600, height=800))
page = pdfengine.open(stream=doc.tobytes())[0]
assert not structure.side_figure(structure.page_words(page), page.rect.width)[0]
written, _ = structure.page_text(page, [])
assert written.index('Figure 9') < written.index('right line 0'), written

# 4. The split-line count judges what follows a line of the page that starts with "[", and stops at the notes.
doc = pymupdf.open()
p = doc.new_page(width=600, height=800)
for i, text in enumerate(('[FR Doc. filed under seal today]', 'one two three four five', 'six seven eight nine ten')):
    p.insert_text((60, 80 + 12 * i), text, fontsize=10)
folder = ROOT / 'tmp'
folder.mkdir(exist_ok=True)
doc.save(str(folder / 'side-column.pdf'))
apart = '[FR Doc. filed under seal today]\none two three four five\nelsewhere\nsix seven eight nine ten'
assert heldout_score.broken_neighbours(folder / 'side-column.pdf', [apart])[0] == 1
assert heldout_score.broken_neighbours(folder / 'side-column.pdf', ['x\n\n[Table rows kept: ' + apart])[1] == 0
(folder / 'side-column.pdf').unlink()

print('side column checks passed')
