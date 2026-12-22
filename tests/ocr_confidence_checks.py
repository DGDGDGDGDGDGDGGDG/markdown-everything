"""A page read by OCR carries the engine's confidence, and a weak reading is flagged. The engine is a stand-in."""
import json
import os
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['MARKDOWN_OCR_MEDIUM'] = '0'
os.environ.pop('MARKDOWN_OCR_CONFIDENCE', None)
import pdf_pipeline  # noqa: E402
from ocr_guard import OcrNotInstalled  # noqa: E402


def run(load):
    folder = Path(tempfile.mkdtemp())
    doc = pymupdf.open()
    page = doc.new_page()
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 100))
    picture.clear_with(200)
    page.insert_image(page.rect, pixmap=picture)
    doc.save(folder / 'in.pdf')
    pdf_pipeline.load_engine = load
    record = pdf_pipeline.extract_pdf(folder / 'in.pdf', folder / 'out')[0]
    return record, json.loads((folder / 'out' / 'report.json').read_text(encoding='utf-8'))['pages'][0]


def reading(score):
    lines = [[[[10, 10 + 30 * i], [200, 10 + 30 * i], [200, 30 + 30 * i], [10, 30 + 30 * i]], text, score]
             for i, text in enumerate(('Scanned words here', 'and a second line'))]
    return lambda: (lambda *a, **k: (lines, None))


record, report = run(reading(0.5))
assert record['ocr_status'] == 'read' and record['ocr_confidence'] == {'mean': 0.5, 'min_line': 0.5, 'low_lines': 2, 'lines': 2}
assert report['ocr_confidence'] == record['ocr_confidence'] and 'low_confidence' in record['flags']

record, _ = run(reading(0.97))
assert record['ocr_confidence']['mean'] == 0.97 and 'low_confidence' not in record['flags']


def absent():
    raise OcrNotInstalled()


record, report = run(absent)
assert record['ocr_status'] == report['ocr_status'] == 'not_run'
assert 'ocr_confidence' not in record and 'ocr_confidence' not in report and 'scan' in record['flags']
print('ocr confidence checks passed')
