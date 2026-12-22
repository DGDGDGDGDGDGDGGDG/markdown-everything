"""A scanned page with small, faded print is read from a picture sharp enough to keep its letters.
The page is drawn here, blurred and noised, and read by the bundled OCR engine; no held-out or real scan is used."""
import contextlib
import io
from pathlib import Path
import re
import sys
import tempfile

import numpy as np
from PIL import Image, ImageFilter
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ocr_prepare  # noqa: E402
import pdf_pipeline  # noqa: E402
import flagcodes
import structure  # noqa: E402

LINES = [
    'The harbour commission reported that seventeen vessels entered during October.',
    'Each master was required to declare the tonnage, the cargo and the port of origin.',
    'Receipts from wharfage amounted to 4,382 dollars, against 3,915 in the year before.',
    'A further sum of 627 dollars was collected for storage in the northern warehouse.',
    'Repairs to the breakwater were postponed until the spring tides had passed.',
    'The engineer estimated that 2,450 cubic yards of stone would be needed.',
    'Several merchants petitioned for a second crane near the eastern landing.',
    'The commission resolved to lay the petition before the council at its next meeting.',
    'No fire, collision or serious accident was recorded within the limits of the harbour.',
    'Signed at the office of the secretary on the ninth day of November, 1931.',
]


def make_scan(folder, hidden=True):
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for i, line in enumerate(LINES):
        page.insert_text((72, 90 + i * 15), line, fontname='tiro', fontsize=6)
    sharp = folder / 'sharp.png'
    page.get_pixmap(matrix=pymupdf.Matrix(200 / 72, 200 / 72), alpha=False).save(str(sharp))
    image = Image.open(sharp).convert('L').filter(ImageFilter.GaussianBlur(.9))
    array = 70 + np.array(image).astype(np.float32) * .68  # faded ink on grey paper
    array += np.random.default_rng(3).normal(0, 9, array.shape)
    scan = folder / 'scan.png'
    Image.fromarray(np.clip(array, 0, 255).astype(np.uint8)).save(scan)
    out = pymupdf.open()
    sheet = out.new_page(width=612, height=792)
    sheet.insert_image(pymupdf.Rect(0, 0, 612, 792), filename=str(scan))
    # A useless hidden text layer, as a bad earlier OCR leaves: such pages are read here, not by ocr_prepare.
    if hidden:
        sheet.insert_text((72, 700), 'qzv kxj wpf', fontsize=8, render_mode=3)
    out.save(str(folder / 'scan.pdf'))
    return folder / 'scan.pdf'


def squashed(text):
    return re.sub(r'\W', '', text).casefold()


# A scan is cleaned by ocr_prepare only when it has no hidden text layer: the layer check matches its lines
# against the reading of the page as it is.
cleaned, read_page = [], ocr_prepare.read_page
ocr_prepare.read_page = lambda *args: cleaned.append(True) or read_page(*args)
for hidden, expected in ((True, 0), (False, 1)):
    cleaned.clear()
    with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
        pdf_pipeline.extract_pdf(make_scan(Path(folder), hidden), Path(folder) / 'out')
    assert len(cleaned) == expected, (hidden, len(cleaned))
ocr_prepare.read_page = read_page

with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    with contextlib.redirect_stdout(io.StringIO()):
        record = pdf_pipeline.extract_pdf(make_scan(folder), folder / 'out')[0]
    words = [w for line in LINES for w in line.split()]
    text = squashed(record['markdown'])
    missed = [w for w in words if squashed(w) not in text]
    print(f'{len(words) - len(missed)}/{len(words)} words read; missed {missed}')
    assert len(missed) <= len(words) // 20, 'small faded print on a scan was misread'
    for number in ('4,382', '3,915', '627', '2,450', '1931'):
        assert squashed(number) in text, number
    assert (folder / 'out' / 'page-1.png').exists()
    assert Image.open(folder / 'out' / 'page-1.png').width == 918, 'the review picture keeps its size'
    assert not list((folder / 'out').glob('*.ocr.png*')), 'the OCR picture is removed'
# A scan's flag is not coded as a table because a word holds 'table'.
assert structure.flag_codes([flagcodes.coded('scan', 'little extractable text; possible scan or short visual page')]) == ['scan']
assert structure.flag_codes([flagcodes.coded('table', 'reworded sentence')]) == ['table']
print('PASS')
