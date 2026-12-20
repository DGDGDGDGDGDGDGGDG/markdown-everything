"""Print-shop marks do not switch off the page readers: a layer that is on and a slug line outside the page box hide
nothing; dotted leaders (glyphs with no character value) are spaces; a numbered entry broken across lines is one line.
Everything is drawn here; no held-out page is used."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdf_pipeline  # noqa: E402
import textlayer  # noqa: E402


def page_with_marks(hidden_layer):
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=300)
    mark = doc.add_ocg('Marks & Bleeds', on=not hidden_layer)
    page.insert_text((20, 40), 'Table B-1. Rates', fontsize=9)
    for r, year in enumerate(range(2001, 2010)):
        y = 70 + r * 14
        page.insert_text((20, y), str(year), fontsize=8)
        for c in range(5):
            page.insert_text((120 + c * 60, y), f'{r * 5 + c + 1}.{r}{c}', fontsize=8)
    page.insert_text((10, 320), 'slug_file.pdf 7/2/20', fontsize=6, oc=mark)  # below the page box, in a layer
    page.insert_text((10, 330), 'proof run', fontsize=6)
    page.set_cropbox(pymupdf.Rect(0, 0, 420, 300))
    return doc


def reasons_of(doc):
    folder = Path(tempfile.mkdtemp())
    path = folder / 'in.pdf'
    doc.save(path)
    out = folder / 'out'
    out.mkdir()
    return pdf_pipeline.extract_pdf(path, out)[0]


# a layer that is on, and slug text outside the page: neither is a reason to skip the table readers
page = reasons_of(page_with_marks(False))
assert any('outside the page box' in r for r in page['reasons']), page['reasons']  # still flagged for a look
assert '2005' in page['markdown'] and 'slug_file' not in page['markdown'].split('[PDF annotations')[0], page['markdown']

# a layer that is off still counts
page = reasons_of(page_with_marks(True))
assert any('optional-content' in r for r in page['reasons']), page['reasons']

# leaders: runs of unreadable characters between a label and its figures are one space; a lone one is kept as it was
assert textlayer.without_leaders('1997 \ufffd\ufffd\ufffd\ufffd\ufffd 8,577.6') == '1997 8,577.6', repr(
    textlayer.without_leaders('1997 \ufffd\ufffd\ufffd\ufffd\ufffd 8,577.6'))
assert textlayer.without_leaders('2000 \ufffd \ufffd \ufffd \ufffd') == '2000 '
assert textlayer.without_leaders('na\ufffdve') == 'na\ufffdve'
# an unreadable word among words is not a leader: it stays, and the page is flagged for it
word = 'the \ufffd\ufffd\ufffd\ufffd value'
assert textlayer.without_leaders(word) == word
assert textlayer.fix_text(word) == word
assert textlayer.without_leaders('Total \ufffd\ufffd\ufffd\ufffd | 12') == 'Total | 12'

# an entry that breaks inside its title is one line; an entry that stands alone, and a heading, are not touched
text = ('I  Office of Management and Budget Guidance for\n\nGrants and Agreements (Parts 2\u2014199)\n'
        'II  Other Office (Parts 200\u2014299)\nXVIII  National Aeronautics and\n\nSpace Administration (Parts 1800\u2014\n'
        'III  Next (Parts 300\u2014399)\nIV  Short title\nSUBTITLE B (PARTS 1)')
out = textlayer.joined_entries(text).split('\n')
assert out[0] == 'I Office of Management and Budget Guidance for Grants and Agreements (Parts 2\u2014199)', out
assert out[1] == 'II  Other Office (Parts 200\u2014299)', out
assert out[2].startswith('XVIII  National Aeronautics and'), out  # no closing bracket follows: left alone
assert 'IV  Short title' in out and out[-1] == 'SUBTITLE B (PARTS 1)', out
# a range split at its dash is closed up again
out = textlayer.joined_entries('XVIII  National Aeronautics and\n\nSpace Administration (Parts 1800\u2014 1899)')
assert out == ['XVIII National Aeronautics and Space Administration (Parts 1800\u20141899)'] or out == 'XVIII National Aeronautics and Space Administration (Parts 1800\u20141899)', out


# a table of figures with blank cells keeps its columns (words as the page reader gives them: x0, y0, x1, y1, text)
import structure  # noqa: E402


def word(x1, y, text, width=18):
    return (x1 - width, y, x1, y + 8, text, 0, 0, 0)


rows = []
for r in range(10):
    y = 60 + r * 14
    row = [word(40, y, str(1950 + r), 20)]
    if r < 3:  # a dotted leader stands where the first two cells are blank
        row.append(word(80, y, '\ufffd' * 12, 30))
    for c in range(5):
        if r >= 3 or c >= 2:
            row.append(word(120 + c * 40, y, f'{r + 1}.{c}{r}'))
    rows.append(row)
aligned = structure.blank_cell_rows(rows)
assert aligned[0] == '1950 |  |  | 1.20 | 1.30 | 1.40', aligned
assert aligned[0].count('|') == 5 and aligned[5].count('|') == 5 and aligned[5].split(' | ')[1] == '6.05', aligned
assert structure.blank_cell_rows([row for row in rows if len(row) == 6]) == {}  # no blank cell: rows stay as they were
# words of one cell stay together: a label of two words, a figure with its unit, a name with its value
tight = []
for r in range(10):
    y = 60 + r * 14
    row = [(10, y, 40, y + 8, 'Inception', 0, 0, 0), (42, y, 54, y + 8, 'V3', 0, 0, 0)]
    if r < 3:
        row += [(86, y, 98, y + 8, '(1', 0, 0, 0), (100, y, 112, y + 8, 'km)', 0, 0, 0)]
    elif r != 4:
        row += [word(112, y, f'{r}.5')]
    row += [word(150, y, f'{r}.6'), word(190, y, f'{r}.7'), word(230, y, f'{r}.8')]
    tight.append(row)
aligned = structure.blank_cell_rows(tight)
assert aligned, 'the rows with a blank cell keep their columns'
for row in aligned.values():
    assert not any(cell in ('V3', 'km)') for cell in row.split(' | ')), row
assert aligned[0].startswith('Inception V3 | (1 km) | 0.6'), aligned[0]
print('margin slug checks passed')
