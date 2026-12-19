"""Scanned tables that were turned a quarter or are slightly crooked are read upright, row by row.
Pages are drawn here and read by the bundled OCR engine; no held-out or real scan is used."""
from pathlib import Path
import sys
import tempfile

from PIL import Image
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ocr_guard
import pdf_pipeline  # noqa: E402
import structure  # noqa: E402

TABLE = [['District', 'Houses', 'Males', 'Females', 'Total'],
         ['Agra', '1204', '5531', '4980', '10511'],
         ['Delhi', '2310', '9120', '8042', '17162'],
         ['Lahore', '3351', '12874', '11250', '24124'],
         ['Madras', '1987', '7745', '7201', '14946'],
         ['Patna', '845', '3320', '3105', '6425'],
         ['Poona', '1432', '6013', '5890', '11903']]
PROSE = ['The census was taken on the night of the eighteenth of March.',
         'Enumerators visited every house in the village before dawn,',
         'and the numbers were copied into the schedules by hand.',
         'Where a family was away the neighbours gave the count,',
         'and the total was checked against the village register.',
         'Doubtful entries were marked in red for the supervisor.']


def page_picture(path, rows=None, lines=None, columns=None):
    doc = pymupdf.open()
    page = doc.new_page(width=560, height=300)
    for r, row in enumerate(rows or []):
        for c, cell in enumerate(row):
            page.insert_text((30 + c * 105, 40 + r * 30), cell, fontname='helv', fontsize=14)
    for r, value in enumerate(lines or []):
        page.insert_text((30, 40 + r * 30), value, fontname='helv', fontsize=13)
    for r, (left, right) in enumerate(columns or []):
        page.insert_text((30, 40 + r * 30), left, fontname='helv', fontsize=13)
        page.insert_text((300, 40 + r * 30), right, fontname='helv', fontsize=13)
    page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(path)


def tilted(source, target, angle):
    with Image.open(source) as image:
        image.convert('RGB').rotate(angle, Image.BICUBIC, expand=True, fillcolor=(255, 255, 255)).save(target)


def read(engine, path):
    result, turned = structure.upright_ocr(engine, path)
    return structure.ocr_table(result), turned, result


def check_table(found, name):
    assert found, f'{name}: no table'
    assert found['header'] == TABLE[0], (name, found['header'])
    for row in TABLE[1:]:
        assert row in found['rows'], (name, row, found['rows'])


if not ocr_guard.installed():
    print('skipped: the optional OCR package is not installed')
    raise SystemExit(0)

with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    from rapidocr_onnxruntime import RapidOCR
    engine = pdf_pipeline.FlipCounting(RapidOCR())

    flat = str(folder / 'table.png')
    page_picture(flat, rows=TABLE)
    # An upright table of one-line cells is a table.
    found, turned, _ = read(engine, flat)
    check_table(found, 'upright')
    assert not turned

    # Turned a quarter either way, with and without a few degrees of tilt, and tilted on its own either way.
    for name, angle in [('quarter', 90), ('three quarters', 270), ('quarter and tilt', 93), ('three quarters and tilt', 268),
                        ('tilt left', 3), ('tilt right', -4)]:
        target = str(folder / f'{angle}.png')
        tilted(flat, target, angle)
        found, turned, _ = read(engine, target)
        check_table(found, name)
        assert turned == (angle >= 45), (name, turned)

    # A dense table (seven columns, eleven rows) tilted by 1.0 to 1.4 degrees either way is read in full: the tilt is
    # measured from lines of boxes, and the cut is below those angles.
    dense = [['District', 'Houses', 'Males', 'Females', 'Total', 'Births', 'Deaths']] + [
        [name] + [str(1000 + 937 * (i + 1) * (c + 2) % 19000) for c in range(6)]
        for i, name in enumerate(['Agra', 'Delhi', 'Lahore', 'Madras', 'Patna', 'Poona', 'Surat', 'Kanpur', 'Meerut', 'Ajmer'])]
    big = str(folder / 'dense.png')
    document = pymupdf.open()
    sheet = document.new_page(width=600, height=420)
    for r, row in enumerate(dense):
        for c, cell in enumerate(row):
            sheet.insert_text((20 + c * 80, 30 + r * 30), cell, fontname='helv', fontsize=12)
    sheet.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(big)
    for angle in (1.0, 1.2, 1.4, -1.0, -1.2, -1.4):
        target = str(folder / f'dense{angle}.png')
        tilted(big, target, angle)
        found, _, _ = read(engine, target)
        assert found, ('dense table lost at', angle)
        got = sum(row in found['rows'] for row in dense[1:])
        assert got >= 9, ('dense table rows read at', angle, got)

    # Look-alikes that must stay as they were: prose, and prose set in two columns, upright or turned, are not tables.
    prose = str(folder / 'prose.png')
    page_picture(prose, lines=PROSE)
    two = str(folder / 'two.png')
    page_picture(two, columns=[(a, b) for a, b in zip(PROSE, PROSE[::-1])])
    for source in (prose, two):
        for angle in (0, 90, 3):
            target = str(folder / f'{Path(source).stem}{angle}.png')
            tilted(source, target, angle)
            found, turned, result = read(engine, target)
            assert found is None, (source, angle, found)
    # An upright, level page is read in one pass: no turn, no second picture.
    calls = []
    structure.upright_ocr(lambda p: (calls.append(p), engine(p))[1], prose)
    assert len(calls) == 1, calls
    # A prose page turned a quarter is still turned upright.
    target = str(folder / 'prose90.png')
    tilted(prose, target, 90)
    result, turned = structure.upright_ocr(engine, target)
    assert turned and any('census' in text for _, text, _ in result), (turned, [t for _, t, _ in result])

print('Rotated scan checks passed.')
