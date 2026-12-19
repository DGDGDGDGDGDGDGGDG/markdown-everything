"""An underscore that the page draws as a short rule on the baseline (TeX's \\_) is read back as an underscore.
Pages are drawn here; no held-out page is used."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdf_pipeline  # noqa: E402

doc = pymupdf.open()
page = doc.new_page(width=612, height=792)
size = 10
page.insert_text((72, 100), 'Layers are named', fontsize=size)
font = pymupdf.Font('helv')
x = 72 + font.text_length('Layers are named ', size)
page.insert_text((x, 100), 'block2', fontsize=size)
x += font.text_length('block2', size)
page.draw_line((x + .3, 101.5), (x + 4.3, 101.5), width=.5)  # the drawn underscore
page.insert_text((x + 4.6, 100), 'x', fontsize=size)
page.insert_text((72, 130), 'plain gap here: mark up', fontsize=size)
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'under.pdf'
    doc.save(str(path))
    with contextlib.redirect_stdout(io.StringIO()):
        pdf_pipeline.extract_pdf(str(path), str(Path(folder) / 'out'))
    text = (Path(folder) / 'out' / 'extracted.md').read_text(encoding='utf-8')
assert 'block2\\_x' in text, text
assert 'mark up' in text and 'mark\\_up' not in text, text
print('Drawn underscore checks passed.')
