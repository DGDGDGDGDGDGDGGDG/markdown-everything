"""Table and heading faults found on a held-out set of real pages, rebuilt here as drawn pages:
a caption or note between two ruled tables is not the heading of the second, a label printed once over
its rows is written on each, words in a small font stay in one cell, and a bold run-in heading stays in front of its text. No held-out page is used."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402
import pdfengine  # noqa: E402

XS = [80, 125, 185, 225, 265, 305, 345, 385, 420]
HEAD = ['Kind', 'Dataset', 'Metric', 'Base', 'Small', 'Large', 'Huge', 'Tiny', 'Mixed']
TAIL = ['77.1', '78.2', '79.3']
BODY = [['Plants', 'Maple', 'P', '81.2', '82.5', '84.1', *TAIL], ['', '', 'R', '80.4', '83.0', '85.2', *TAIL],
        ['', '', 'F', '80.8', '82.7', '84.6', *TAIL], ['', 'Birch', 'P', '70.3', '71.9', '73.0', *TAIL],
        ['', '', 'R', '69.8', '72.2', '74.4', *TAIL], ['Animals', 'Heron', 'P', '90.1', '91.0', '92.3', *TAIL],
        ['', '', 'R', '88.7', '89.9', '91.8', *TAIL], ['', '', 'F', '89.4', '90.4', '92.0', *TAIL]]
FULL = [['Plants', 'Maple', *r[2:]] if i < 3 else ['Plants', 'Birch', *r[2:]] if i < 5 else ['Animals', 'Heron', *r[2:]]
        for i, r in enumerate(BODY)]


def draw_table(page, top, title, head, rows, rule_x=(72, 440)):
    page.insert_text((72, top - 10), title, fontsize=9)
    ys = [top, top + 24, top + 24 + 13 * len(rows) + 6]
    for y in ys:
        page.draw_line((rule_x[0], y), (rule_x[1], y), width=.6)
    for x, text in zip(XS, head):
        page.insert_text((x, top + 15), text, fontsize=9)
    for r, row in enumerate(rows):
        for x, cell in zip(XS, row):
            if cell:
                page.insert_text((x, top + 36 + r * 13), cell, fontsize=9)
    return ys[-1]


with tempfile.TemporaryDirectory() as temporary:
    folder = Path(temporary)

    # Two tables, a note between them: the note heads neither and the second keeps its own heading.
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 50), 'Running title of the paper', fontsize=9)
    page.draw_line((72, 56), (440, 56), width=.6)
    end = draw_table(page, 90, 'Table 1. Results on the first group of datasets', HEAD, BODY)
    note = ('Notes: The scores of each dataset are reported here, and the best scores of every row are in bold and '
            'the second best are underlined in the table above.')
    page.insert_text((72, end + 14), note[:75], fontsize=8)
    page.insert_text((72, end + 24), note[75:], fontsize=8)
    end2 = draw_table(page, end + 66, 'Table 2. Results on the second group of datasets', HEAD, BODY[:3])
    doc.save(str(folder / 'two.pdf'))
    found = structure.checked_tables(pdfengine.open(str(folder / 'two.pdf'))[0])[0]
    found.sort(key=lambda t: t['bbox'][1])
    assert len(found) == 2, [t['bbox'] for t in found]
    for t in found:
        assert t['header'] == HEAD, t['header']
        assert not any('Notes' in c or 'Table' in c for row in [t['header'], *t['rows']] for c in row), t
    assert [r[:3] for r in found[0]['rows']] == [r[:3] for r in FULL], found[0]['rows']
    assert [r[:3] for r in found[1]['rows']] == [r[:3] for r in FULL[:3]], found[1]['rows']

    # A label printed once over several rows is written on each (checked on the first table above):
    # the fact "Maple|R|80.4" then sits on one row. Figures in a column are never filled down.
    assert structure.filled_down([['A', '1.0', '2.0'], ['', '3.0', '']]) == [['A', '1.0', '2.0'], ['A', '3.0', '']]

    # Words of a small font are one cell: the space between two words is less than two points.
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    head = ['Method', 'FID', 'IS', 'Recall', 'Params', 'Notes']
    xs = [72, 150, 200, 250, 300, 360]
    for y in (70, 88, 140):
        page.draw_line((72, y), (460, y), width=.6)
    for x, text in zip(xs, head):
        page.insert_text((x, 83), text, fontsize=5)
    rows = [['Alpha', '6.95', '203.6', '0.28', '340M', '-'], ['Beta', '10.94', '100.9', '0.63', '554M', '250 DDIM steps'],
            ['Gamma', '4.59', '186.7', '0.52', '608M', '250 DDIM steps'],
            ['Delta', '3.60', '247.6', '0.48', '400M', '250 steps, c.f.g [32], s = 1.5']]
    for r, row in enumerate(rows):
        for x, cell in zip(xs, row):
            page.insert_text((x, 102 + r * 10), cell, fontsize=5)
    doc.save(str(folder / 'small.pdf'))
    found = structure.checked_tables(pdfengine.open(str(folder / 'small.pdf'))[0])[0]
    assert len(found) == 1, found
    assert [r[-1] for r in found[0]['rows']] == [r[-1] for r in rows], [r[-1] for r in found[0]['rows']]


    # A bold run-in heading and the text after it are one line, in that order.
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 100), 'We elaborate on three effects of the choice.', fontsize=10)
    page.insert_text((72, 120), 'Variable Spacing.', fontsize=10, fontname='hebo')
    width = pymupdf.get_text_length('Variable Spacing.', fontname='hebo', fontsize=10)
    page.insert_text((72 + width + 10, 120), 'Selectivity allows filtering out noise.', fontsize=10, fontname='tiro')
    page.insert_text((72, 134), 'This is shown by the copying task and by others.', fontsize=10)
    doc.save(str(folder / 'runin.pdf'))
    page = pdfengine.open(str(folder / 'runin.pdf'))[0]
    text = structure.page_text(page, structure.checked_tables(page)[0])[0]
    assert 'Variable Spacing. Selectivity allows filtering out noise.' in text, text
    # The first reading may write the pair apart and the wrong way round; it is put back as one line.
    first = 'We elaborate on three effects of the choice.\nSelectivity allows filtering out noise.\nVariable Spacing.\nThis is shown by the copying task and by others.'
    again = structure.joined_run_ins(first, page)
    assert 'Variable Spacing. Selectivity allows filtering out noise.' in again.split('\n'), again
    assert structure.joined_run_ins('A line.\nOther text here.', page) == 'A line.\nOther text here.'

print('set 7 table checks passed')
