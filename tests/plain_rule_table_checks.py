"""A table of figures set between horizontal rules, one printed line to a row, keeps its rows.
Pages are drawn here; no held-out page is used."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402
import pdfengine  # noqa: E402
import pdf_pipeline  # noqa: E402

HEAD = ['Station', 'Spring', 'Summer', 'Autumn', 'Winter']
ROWS = [['Northfield', '12.4', '18.9', '11.2', '3.1'], ['Eastbrook', '13.0', '19.5', '12.8', '4.4'],
        ['Southgate', '14.7', '21.2', '13.9', '5.0'], ['Westmere', '11.8', '17.6', '10.4', '2.2']]
XS = [80, 190, 260, 330, 400]


def page_with(folder, name, rows, head=HEAD, uprights=(), rules=(100, 118, 190), extra=None, note=None):
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 60), 'The readings below were taken at four stations over one year of work.', fontsize=10)
    for y in rules:
        page.draw_line((72, y), (460, y), width=.6)
    for x, text in zip(XS, head):
        page.insert_text((x, 113), text, fontsize=9)
    for r, row in enumerate(rows):
        for x, cell in zip(XS, row):
            page.insert_text((x, 133 + r * 15), cell, fontsize=9)
    for x in uprights:
        page.draw_line((x, 100), (x, 190), width=.6)
    if extra:
        extra(page)
    doc.save(str(folder / name))
    return pdfengine.open(str(folder / name))[0]


def tables(page):
    return structure.checked_tables(page)[0]


with tempfile.TemporaryDirectory() as temporary:
    folder = Path(temporary)
    for name, uprights in (('open.pdf', ()), ('split.pdf', (180,))):
        found = tables(page_with(folder, name, ROWS, uprights=uprights))
        assert len(found) == 1, (name, found)
        assert found[0]['header'] == HEAD, (name, found[0]['header'])
        assert found[0]['rows'] == ROWS, (name, found[0]['rows'])

    # A raised figure inside a name stays with its word.
    def raised(page):
        page.insert_text((72 + 8, 178), 'Ridge L', fontsize=9)
        width = pymupdf.get_text_length('Ridge L', fontsize=9)
        page.insert_text((80 + width, 175), '2', fontsize=6)
        for x, cell in zip(XS[1:], ROWS[0][1:]):
            page.insert_text((x, 178), cell, fontsize=9)
    found = tables(page_with(folder, 'raised.pdf', ROWS[:3], extra=raised))
    assert found and found[0]['rows'][-1][0] == 'Ridge L2', found

    # Words only, two columns of prose, and powers of ten are not read as such a table.
    words = [['Northfield', 'open', 'ground', 'near', 'the'], ['river', 'and', 'the', 'old', 'mill'],
             ['beside', 'a', 'long', 'stone', 'wall'], ['under', 'the', 'tall', 'elm', 'trees']]
    assert not tables(page_with(folder, 'words.pdf', words))
    prose = [['The survey began in the spring of', '', '', 'and the second party followed in'],
             ['that year with two parties of men,', '', '', 'June, after the floods had gone.']]
    assert not tables(page_with(folder, 'prose.pdf', prose, head=['First part', '', '', 'Second part']))

    def power(page):
        page.insert_text((XS[1], 178), '10', fontsize=9)
        page.insert_text((XS[1] + pymupdf.get_text_length('10', fontsize=9), 174), '3', fontsize=6)
        for x, cell in zip([XS[0]] + XS[2:], ROWS[0][:1] + ROWS[0][2:]):
            page.insert_text((x, 178), cell, fontsize=9)
    found = tables(page_with(folder, 'power.pdf', ROWS[:3], extra=power))
    assert not any('103' in cell.replace(' ', '') for t in found for row in t['rows'] for cell in row), found
    # One row of small stacked fractions under its heading: each fraction stays in its cell, on the row's line.
    def stacked(tops, bottoms, shift=0):
        def draw(page):
            page.insert_text((80, 133), 'g(k)', fontsize=10)
            for x, top, bottom in zip(XS[1:], tops, bottoms):
                width = pymupdf.get_text_length(bottom, fontsize=7)
                page.draw_line((x, 129.5), (x + width, 129.5), width=.4)
                for text, base in ((top, 127.2), (bottom, 136)):
                    left = x + (width - pymupdf.get_text_length(text, fontsize=7)) / 2
                    page.insert_text((left - (shift if text == top else 0), base), text, fontsize=7)
        return draw
    head = ['k', '3', '5', '7', '9']
    found = tables(page_with(folder, 'stacked.pdf', [], head=head, rules=(100, 118, 142),
                             extra=stacked(['2', '3', '6', '5'], ['16'] * 4)))
    assert len(found) == 1 and found[0]['header'] == head, found
    assert found[0]['rows'] == [['g(k)', '(2)/(16)', '(3)/(16)', '(6)/(16)', '(5)/(16)']], found
    assert found[0]['fractions'] == 4, found
    # A fraction that cannot be read for certain (its top off centre) leaves no table rather than a wrong one.
    found = tables(page_with(folder, 'unsure.pdf', [], head=head, rules=(100, 118, 142),
                             extra=stacked(['2', '3', '6', '5'], ['1600'] * 4, shift=6)))
    assert not found, found

    # A short rule drawn above a total is no fraction bar.
    def total(page):
        page.draw_line((XS[1] - 4, 181), (XS[1] + 36, 181), width=.4)
    found = tables(page_with(folder, 'total.pdf', ROWS, extra=total))
    assert len(found) == 1 and found[0]['rows'] == ROWS and not found[0]['fractions'], found
    # Nor is a rule as wide as the figures, between two rows: no other text is level with it.
    def underline(page):
        for x in XS[1:]:
            page.draw_line((x, 167.5), (x + pymupdf.get_text_length('13.9', fontsize=9), 167.5), width=.4)
    found = tables(page_with(folder, 'underline.pdf', ROWS, extra=underline))
    assert len(found) == 1 and found[0]['rows'] == ROWS and not found[0]['fractions'], found
    # Nor when a note far to the side happens to stand level with the rule, or a tall one runs up the margin.
    def beside(page):
        underline(page)
        page.insert_text((XS[-1] + 120, 170), 'see note', fontsize=9)
        page.insert_text((XS[-1] + 190, 260), 'Downloaded from a library', fontsize=9, rotate=90)
    found = tables(page_with(folder, 'beside.pdf', ROWS, extra=beside))
    assert len(found) == 1 and found[0]['rows'] == ROWS and not found[0]['fractions'], found
    # A plain table is added below the page's text; the page is not rebuilt, so columns of prose stay as read.
    def columns(page):
        for i in range(12):
            page.insert_text((72, 230 + i * 12), f'left column line {i} of the report', fontsize=9)
        for i in range(12):
            page.insert_text((320, 230 + i * 12), f'right column line {i} of the report', fontsize=9)
    page_with(folder, 'columns.pdf', ROWS, extra=columns)
    with contextlib.redirect_stdout(io.StringIO()):
        record = pdf_pipeline.extract_pdf(folder / 'columns.pdf', folder / 'out')[0]
    body = ' '.join(record['markdown'].split())
    assert '| Northfield | 12.4 | 18.9 | 11.2 | 3.1 |' in body, record['markdown']
    assert not (folder / 'out' / 'page-1-first-reading.md').exists(), record['reasons']
print('PASS')
