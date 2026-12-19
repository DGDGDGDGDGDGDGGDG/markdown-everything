"""A scanned table among a title and notes is read from its own stretch of lines, with the text around it kept.
Pages are drawn here, noised and tilted, and read by the bundled OCR engine; no held-out or real scan is used."""
from pathlib import Path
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

TABLE = [['District', 'Houses', 'Males', 'Females', 'Total'],
         ['Agra', '1204', '5531', '4980', '10511'],
         ['Delhi', '2310', '9120', '', '17162'],
         ['Lahore', '3351', '12874', '11250', '24124'],
         ['Madras', '1987', '7745', '7201', '14946'],
         ['Patna', '845', '3320', '3105', '6425']]
TOP = ['Table 4. Population by district, 1881.', 'The figures were taken from the schedules.']
BOTTOM = ['Note: Totals include persons of unknown sex.', 'Source: the census office returns, collated by hand.']


def draw(path, top, bottom, ruled):
    doc = pymupdf.open()
    page = doc.new_page(width=560, height=420)
    y = 40
    for line in top:
        page.insert_text((30, y), line, fontname='helv', fontsize=12)
        y += 20
    y += 10
    first = y
    for r, row in enumerate(TABLE):
        for c, cell in enumerate(row):
            page.insert_text((36 + c * 100, y + r * 28), cell, fontname='helv', fontsize=13)
    if ruled:
        for r in range(len(TABLE) + 1):
            page.draw_line((30, first - 18 + r * 28), (530, first - 18 + r * 28))
        for c in range(6):
            page.draw_line((30 + c * 100, first - 18), (30 + c * 100, first - 18 + len(TABLE) * 28))
    y = first + len(TABLE) * 28 + 20
    for line in bottom:
        page.insert_text((30, y), line, fontname='helv', fontsize=12)
        y += 18
    page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(path)


def degrade(source, target, angle):
    image = Image.open(source).convert('L').rotate(angle, Image.BICUBIC, expand=True, fillcolor=255)
    array = np.array(image.filter(ImageFilter.GaussianBlur(.8))).astype(np.int16)
    array += np.random.default_rng(1).normal(0, 12, array.shape).astype(np.int16)
    array = np.clip(array, 0, 255).astype(np.uint8)
    Image.fromarray(array).resize((array.shape[1] // 2, array.shape[0] // 2)).save(target)


if not ocr_guard.installed():
    print('skipped: the optional OCR package is not installed')
    raise SystemExit(0)

with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    from rapidocr_onnxruntime import RapidOCR
    engine = pdf_pipeline.FlipCounting(RapidOCR())
    for name, top, bottom, ruled, angle in [('title and notes', TOP, BOTTOM, False, 0), ('ruled', TOP, BOTTOM, True, 0),
                                            ('tilted', TOP, BOTTOM, False, 2), ('title only', TOP, [], False, 0),
                                            ('notes only', [], BOTTOM, False, 0)]:
        clean, noisy = str(folder / 'a.png'), str(folder / 'b.png')
        draw(clean, top, bottom, ruled)
        degrade(clean, noisy, angle)
        result, _ = structure.upright_ocr(engine, noisy)
        found = structure.ocr_table(result)
        assert found, f'{name}: no table'
        assert sum(row in found['rows'] for row in TABLE[1:]) >= 4, (name, found['rows'])
        assert len(found['rows']) == 5, (name, found['rows'])
        assert any('Population' in line or 'Populationby' in line for line in found['lead']) == bool(top), (name, found['lead'])
        assert any('Source' in line for line in found['trail']) == bool(bottom), (name, found['trail'])
        assert 'Source' in pdf_pipeline.ocr_trail(found) or not bottom

    # Prose with no stretch of rows is still not a table.
    prose = ['The census was taken on the night of the eighteenth of March.', 'Enumerators visited every house in the village before dawn,',
             'and the numbers were copied into the schedules by hand.', 'Where a family was away the neighbours gave the count,',
             'and the total was checked against the village register.', 'Doubtful entries were marked in red for the supervisor.']
    clean, noisy = str(folder / 'p.png'), str(folder / 'q.png')
    draw(clean, prose, prose, False)
    page = pymupdf.open()
    sheet = page.new_page(width=560, height=420)
    for r, line in enumerate(prose * 2):
        sheet.insert_text((30, 30 + r * 28), line, fontname='helv', fontsize=13)
    sheet.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(clean)
    degrade(clean, noisy, 1)
    result, _ = structure.upright_ocr(engine, noisy)
    assert structure.ocr_table(result) is None

print('Scan table block checks passed.')
