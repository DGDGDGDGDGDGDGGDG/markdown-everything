"""A scanned table with long labels keeps one row per printed row, ruled or not, upright or tilted.
OCR can read a long label and the figure beside it as one box; the box is cut so the figure sits in its column.
Pages are drawn here, noised and read by the bundled OCR engine; no held-out or real scan is used."""
import contextlib
import io
from pathlib import Path
import random
import sys
import tempfile

import numpy as np
from PIL import Image, ImageFilter
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ocr_guard
import pdf_pipeline  # noqa: E402
import structure  # noqa: E402

NAMES = ['Amberley', 'Birchfield', 'Cedarholm', 'Dunmore', 'Elmstead', 'Fernleigh', 'Gorseby', 'Hazelton',
         'Ivybridge', 'Juniper', 'Kingsmere', 'Larchmont']
random.seed(3)
ROWS = [[name + ' district council area'] + [f'{random.randrange(100, 99999):,}' for _ in range(3)] for name in NAMES]
XS = [40, 200, 320, 440]


def draw(path, ruled):
    doc = pymupdf.open()
    page = doc.new_page(width=560, height=60 + (len(ROWS) + 1) * 26)
    for r, row in enumerate([['Region', 'Males', 'Females', 'Total']] + ROWS):
        for c, cell in enumerate(row):
            page.insert_text((XS[c], 50 + r * 26), cell, fontname='helv', fontsize=12)
    if ruled:
        for r in range(len(ROWS) + 2):
            page.draw_line((30, 32 + r * 26), (530, 32 + r * 26), width=.6)
        for x in XS + [540]:
            page.draw_line((x - 10, 32), (x - 10, 32 + (len(ROWS) + 1) * 26), width=.6)
    page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(path)


def degrade(source, target, angle):
    image = Image.open(source).convert('L').rotate(angle, Image.BICUBIC, expand=True, fillcolor=255)
    array = np.array(image.filter(ImageFilter.GaussianBlur(.7))).astype(np.int16)
    array += np.random.default_rng(1).normal(0, 8, array.shape).astype(np.int16)
    image = Image.fromarray(np.clip(array, 0, 255).astype(np.uint8))
    image.resize((image.width * 2 // 3, image.height * 2 // 3)).save(target)


digits = lambda text: ''.join(c for c in text if c.isdigit())

if not ocr_guard.installed():
    print('skipped: the optional OCR package is not installed')
    raise SystemExit(0)

def as_pdf(png, pdf):
    image = Image.open(png)
    document = pymupdf.open()
    page = document.new_page(width=image.width * .72, height=image.height * .72)
    page.insert_image(page.rect, filename=str(png))
    document.save(pdf)


with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    clean, noisy = str(folder / 'a.png'), str(folder / 'b.png')
    for ruled in (True, False):
        draw(clean, ruled)
        for angle in (0, -2):
            degrade(clean, noisy, angle)
            as_pdf(noisy, folder / 's.pdf')
            with contextlib.redirect_stdout(io.StringIO()):
                pdf_pipeline.extract_pdf(folder / 's.pdf', folder / 'out', ocr_pages=['all'])
            lines = (folder / 'out' / 'extracted.md').read_text().splitlines()
            name = f'{"ruled" if ruled else "plain"}, tilt {angle}'
            kept = 0
            for row in ROWS:
                if any(row[0][:5] in l and l.count('|') >= 3 and sum(digits(v) in digits(l) for v in row[1:]) >= 3
                       for l in lines):
                    kept += 1
            print(name, 'rows kept:', kept, 'of', len(ROWS))
            assert kept >= 10, (name, kept)

    # A label and the number after it that are not in a table stay plain lines.
    from rapidocr_onnxruntime import RapidOCR
    engine = pdf_pipeline.FlipCounting(RapidOCR())
    lines = [(40, 50 + r * 22, f'Chapter {r + 1}. {NAMES[r]} and its people {7 + r * 11}') for r in range(12)]
    doc = pymupdf.open()
    page = doc.new_page(width=560, height=360)
    for x, y, text in lines:
        page.insert_text((x, y), text, fontname='helv', fontsize=11)
    page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(clean)
    degrade(clean, noisy, .5)
    assert structure.ocr_table(structure.upright_ocr(engine, noisy)[0]) is None

print('Scan table label checks passed.')
