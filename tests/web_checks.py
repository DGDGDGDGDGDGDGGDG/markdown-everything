"""The browser page's conversion path: no PDF, OCR or MarkItDown packages available."""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'web')]

from openpyxl import Workbook
from PIL import Image
from pptx import Presentation

# A None entry makes any later import of the name fail, as it would in the browser.
for name in ('markitdown', 'pymupdf', 'fitz', 'rapidocr_onnxruntime', 'ocr_guard'):
    sys.modules[name] = None

import serve
import web_convert
import zipfile

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def samples(folder):
    with zipfile.ZipFile(folder / 'word.docx', 'w') as z:
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>')
        z.writestr('word/document.xml', f'<w:document xmlns:w="{W}"><w:body><w:p><w:r>'
                   '<w:t>Browser word sample</w:t></w:r></w:p></w:body></w:document>')
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = 'Browser slide sample'
    Image.new('RGB', (64, 64), 'red').save(folder / 'picture.png')
    slide.shapes.add_picture(str(folder / 'picture.png'), 0, 0)
    (folder / 'picture.png').unlink()
    deck.save(folder / 'deck.pptx')
    book = Workbook()
    book.active.append(['Browser sheet sample', 2])
    book.active.append(['=B1*2'])  # no saved result, so this one is flagged
    book.save(folder / 'book.xlsx')
    (folder / 'table.csv').write_text('name,value\nBrowser csv sample,3\n', encoding='utf-8')


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    samples(folder)
    for file, expected in (('word.docx', 'Browser word sample'), ('deck.pptx', 'Browser slide sample'),
                           ('book.xlsx', 'Browser sheet sample'), ('table.csv', 'Browser csv sample')):
        result = json.loads(web_convert.convert_upload(folder / file))
        assert expected in result['markdown'], (file, result)
        assert 'check.txt' not in result['markdown'], (file, result)
        for item in result['flags']:
            assert f"> - {item['where']}: {item['reason']}" in result['markdown'], (file, item)
    assert json.loads(web_convert.convert_upload(folder / 'book.xlsx'))['flags'], 'expected a flag'
    flags = json.loads(web_convert.convert_upload(folder / 'deck.pptx'))['flags']
    assert [f['reason'] for f in flags] == ['picture: code cannot tell what it shows'], flags
    assert sorted(p.name for p in folder.iterdir()) == ['book.xlsx', 'deck.pptx', 'table.csv', 'word.docx']
    try:
        web_convert.convert_upload(folder / 'paper.pdf')
    except ValueError:
        pass
    else:
        raise AssertionError('PDF was accepted')

    serve.DIST = folder / 'dist'
    built = serve.build()
    worker = (built / 'worker.js').read_text(encoding='utf-8')
    for name in (*serve.MODULES, 'web_convert.py'):
        assert (built / 'py' / name).is_file() and f"'{name}'" in worker, name

print('web checks passed')
