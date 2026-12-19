"""Hair-thin pictures used as rules, long subscripts and table rules. Pages are built here."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402


def open_page(doc):
    return pdfengine.open(stream=doc.tobytes())[0]


# A picture half a point thick is a rule: it is listed as a drawing and not as a picture.
doc = pymupdf.open()
page = doc.new_page()
black = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 2))
black.clear_with(0)
page.insert_image(pymupdf.Rect(72, 100, 172, 100.5), pixmap=black, keep_proportion=False)
read = open_page(doc)
assert read.get_image_info() == [], read.get_image_info()
assert any(d['rect'].width > 99 and d['rect'].height <= 1 for d in read.get_drawings()), read.get_drawings()

# A five-letter subscript is marked.
doc = pymupdf.open()
page = doc.new_page()
page.insert_text((72, 100), 'T', fontsize=11)
page.insert_text((72 + pymupdf.Font('helv').text_length('T', 11), 102.5), 'total', fontsize=7)
lines = structure.superscript_lines(open_page(doc))
assert lines == ['T<sub>total</sub>'], lines


# Text far along a rule is another table cell; text close by is the rest of a fraction top.
def span(x0, x1, text):
    return {'bbox': (x0, 90, x1, 102), 'origin': (x0, 100), 'size': 10, 'text': text}


mine = [span(100, 120, 'a +')]
near, far = span(126, 140, 'b'), span(200, 220, '12')
assert not structure.under_other_text(mine, [mine, [near]], 98, 230, 103)
assert structure.under_other_text(mine, [mine, [far]], 98, 230, 103)
print('Thin rule checks passed.')
