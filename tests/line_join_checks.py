"""Faults of the joining of PDF lines that make one printed line, rebuilt here as drawn pages and small cases:
raised and lowered marks stay when their line was joined to others, a figure's labels already read in the text are
not listed again, the end of a column is not joined to what stands beside it, turned text is no part of a line,
and a table of a normal font keeps columns that stand a few points apart. No held-out page is used."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402
import pdfengine  # noqa: E402
import pdf_pipeline  # noqa: E402

# A marked PDF line that is a part of a longer printed line is marked in it; once-only and two words at least.
text = 'The step is |Δt|≤α · (1 −β1)/√1 −β2 in the case that holds.\nOther line'
marked = ['|Δ<sub>t</sub>|≤α · (1 −β<sub>1</sub>)/√1 −β<sub>2</sub>']
out = structure.mark_in_place(text, marked)
assert '|Δ<sub>t</sub>|≤α · (1 −β<sub>1</sub>)/√1 −β<sub>2</sub> in the case' in out, out
assert structure.mark_in_place('a b c\na b c', ['a<sub>x</sub> b']) == 'a b c\na b c'  # twice: left alone
assert structure.mark_in_place('p q1 r', ['q<sub>1</sub>']) == 'p q1 r'  # one word: left alone
assert structure.mark_in_place('p q1 r', ['p q<sub>1</sub>']) == 'p q<sub>1</sub> r'

# A figure's label already inside a short line of the text is not listed again; a sentence does not hold a tick number.
content = '\n'.join(['map 392 x 392 390 x 390', '3.8 Model Analysis', 'conv 3x3, ReLU',
                     'Table 1 shows that the model reaches a good score on all of the tasks in the set, as shown.',
                     'The long line that has the words input image tile in the middle of a sentence of prose, and goes on and on.'])
assert pdf_pipeline.novel_labels(['390 x 390', 'Model Analysis', 'conv 3x3, ReLU', '1', 'input image tile'], content) \
    == ['1', 'input image tile']
assert pdf_pipeline.novel_labels(['3.8'], content) == ['3.8']  # a tick-sized label is held only by figure-like lines
assert pdf_pipeline.novel_labels(['392', 'x'], content) == []

# The end of a column is not joined to a caption beside it, but a run-in heading is joined to its text.
word = lambda x0, x1, text, y=100, line=0, block=0: (x0, y, x1, y + 12, text, block, line, 0)
body = {(0, i): [word(108, 355, 'text', 100 + 12 * i, i)] for i in range(6)}
body[(0, 0)][0] = word(108, 355, 'text', 100, 0)
caption = {(1, 0): [word(365, 400, 'Figure', 100, 0, 1)]}
joined = structure.same_baseline_lines({**body, **caption}, scripts_apart=True)
assert len(joined) == 7, joined.keys()
runin = {(0, 0): [word(72, 140, 'Spacing.')], (0, 1): [word(144, 300, 'Selectivity', line=1)]}
assert len(structure.same_baseline_lines(runin, scripts_apart=True)) == 1

# Turned text (a title down the side of a plot, one tall box) is no part of a line.
turned = {(0, 0): [(368, 195, 380, 229, 'GSM8K solve rate (%)', 4, 0, 0)], (1, 0): [word(300, 355, 'words', 200, 0, 1)]}
assert len(structure.same_baseline_lines(turned)) == 2

with tempfile.TemporaryDirectory() as temporary:
    folder = Path(temporary)
    # Columns that stand four points apart in a normal font stay columns of a ruled table.
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    head = ['Model', 'A', 'B', 'C', 'D', 'E', 'F', 'G']
    xs = [72, 150] + [150 + 21.6 * i for i in range(1, 7)]
    for y in (70, 90, 190):
        page.draw_line((72, y), (400, y), width=.6)
    for x, text in zip(xs, head):
        page.insert_text((x, 84), text, fontsize=9)
    rows = [[f'Row{r}', *[f'{80 + r + c / 10:.1f}' for c in range(7)]] for r in range(6)]
    for r, row in enumerate(rows):
        for x, cell in zip(xs, row):
            page.insert_text((x, 106 + r * 14), cell, fontsize=9)
    doc.save(str(folder / 'tight.pdf'))
    found = structure.checked_tables(pdfengine.open(str(folder / 'tight.pdf'))[0])[0]
    assert len(found) == 1 and len(found[0]['rows'][0]) == 8, [len(r) for r in found[0]['rows']] if found else found
    assert [r[3] for r in found[0]['rows']] == [r[3] for r in rows], found[0]['rows']

print('line join checks passed')
