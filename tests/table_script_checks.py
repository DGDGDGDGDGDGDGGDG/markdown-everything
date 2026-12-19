"""A raised exponent inside a table cell is kept (1.8×10<sup>9</sup>, not 1.8×109), also when the table's bottom rule
runs just under the last row. Pages are drawn here; no held-out page is used."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdf_pipeline  # noqa: E402

HEAD = ['model', 'small', 'medium', 'large']
ROWS = [['depth', '18', '34', '50'], ['width', '64', '128', '256']]
XS = [80, 180, 280, 380]
POWERS = ['1.8', '3.6', '7.6']

doc = pymupdf.open()
page = doc.new_page(width=612, height=792)
page.insert_text((72, 60), 'The architectures compared in the study are listed below with their sizes.', fontsize=10)
for y in (100, 118, 176):
    page.draw_line((72, y), (460, y), width=.6)
for x, text in zip(XS, HEAD):
    page.insert_text((x, 113), text, fontsize=9)
for r, row in enumerate(ROWS):
    for x, cell in zip(XS, row):
        page.insert_text((x, 133 + r * 15), cell, fontsize=9)
page.insert_text((XS[0], 171), 'FLOPs', fontsize=9)
for x, base in zip(XS[1:], POWERS):
    page.insert_text((x, 171), f'{base}×10', fontsize=9)
    page.insert_text((x + 9 * (len(base) + 3) * .5 + 1, 165), '9', fontsize=6.3)
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'powers.pdf'
    doc.save(str(path))
    with contextlib.redirect_stdout(io.StringIO()):
        pdf_pipeline.extract_pdf(str(path), str(Path(folder) / 'out'))
    text = (Path(folder) / 'out' / 'extracted.md').read_text(encoding='utf-8')
for base in POWERS:
    assert f'{base}×10<sup>9</sup>' in text.split('[Supplemental')[0] or any(
        line.startswith('|') and f'{base}×10<sup>9</sup>' in line for line in text.splitlines()), (base, text)
print('Table script checks passed.')
