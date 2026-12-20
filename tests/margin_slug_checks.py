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
assert not any('off-page' in r for r in page['reasons']), page['reasons']
assert '2005' in page['markdown'] and 'slug_file' not in page['markdown'].split('[PDF annotations')[0], page['markdown']

# a layer that is off still counts
page = reasons_of(page_with_marks(True))
assert any('optional-content' in r for r in page['reasons']), page['reasons']

# leaders: runs of unreadable characters between a label and its figures are one space; a lone one is kept as it was
assert textlayer.without_leaders('1997 \ufffd\ufffd\ufffd\ufffd\ufffd 8,577.6') == '1997 8,577.6', repr(
    textlayer.without_leaders('1997 \ufffd\ufffd\ufffd\ufffd\ufffd 8,577.6'))
assert textlayer.without_leaders('2000 \ufffd \ufffd \ufffd \ufffd') == '2000 '
assert textlayer.without_leaders('na\ufffdve') == 'na\ufffdve'

# an entry that breaks inside its title is one line; an entry that stands alone, and a heading, are not touched
text = ('I  Office of Management and Budget Guidance for\n\nGrants and Agreements (Parts 2\u2014199)\n'
        'II  Other Office (Parts 200\u2014299)\nXVIII  National Aeronautics and\n\nSpace Administration (Parts 1800\u2014\n'
        'III  Next (Parts 300\u2014399)\nIV  Short title\nSUBTITLE B (PARTS 1)')
out = textlayer.joined_entries(text).split('\n')
assert out[0] == 'I Office of Management and Budget Guidance for Grants and Agreements (Parts 2\u2014199)', out
assert out[1] == 'II  Other Office (Parts 200\u2014299)', out
assert out[2].startswith('XVIII  National Aeronautics and'), out  # no closing bracket follows: left alone
assert 'IV  Short title' in out and out[-1] == 'SUBTITLE B (PARTS 1)', out
print('margin slug checks passed')
