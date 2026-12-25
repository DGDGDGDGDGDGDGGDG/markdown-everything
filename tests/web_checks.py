"""The browser page's conversion path: only the built files and the page's packages."""
import ast
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'web')]

from openpyxl import Workbook
from PIL import Image
from pptx import Presentation

import serve
import zipfile

# Modules that shipped code imports only on paths the page never takes.
LEFT_OUT = {
    'glyphcodes', 'glyphshape', 'pdfengine', 'pdfgeometry', 'pdftext', 'textlayer',  # reading PDFs
    'pdf_pipeline', 'first_reading', 'structure', 'parallel',  # PDFs and the review copy
    'legacy_office',  # .doc, .ppt and .xls
    'ocr_guard',  # words in pictures
    'vlm',  # vision model review
}
# Installed here, but not loaded by the page.
ABSENT = ('markitdown', 'pymupdf', 'fitz', 'pypdfium2', 'pdfplumber', 'pdfminer', 'numpy', 'cv2',
          'rapidocr', 'onnxruntime', 'olefile', 'xlrd')


def local_imports(path):
    """Names of the repository's modules imported anywhere in the file, inside functions too."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split('.')[0])
    return {name for name in names if (ROOT / f'{name}.py').is_file()}


def check_file_list():
    shipped = {Path(name).stem for name in serve.MODULES}
    for path in (*(ROOT / name for name in serve.MODULES), ROOT / 'web' / 'web_convert.py'):
        unknown = local_imports(path) - shipped - LEFT_OUT
        assert not unknown, (f'{path.name} imports {sorted(unknown)}: add each to MODULES in web/serve.py, '
                             'or to LEFT_OUT here if the page never reaches that import')


def block_what_the_page_lacks():
    """Import only the built files, so a module the page needs but does not ship fails here too."""
    built = {Path(name).stem for name in serve.MODULES}
    for name in (*ABSENT, *(p.stem for p in ROOT.glob('*.py') if p.stem not in built)):
        sys.modules[name] = None  # a None entry makes a later import of the name fail
    sys.path[:] = [p for p in sys.path if p not in (str(ROOT), str(ROOT / 'web'))]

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
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    table = slide.shapes.add_table(1, 1, 0, 0, 914400, 914400).table
    table.cell(0, 0).text = 'Browser table sample'
    slide.notes_slide.notes_text_frame.text = 'Browser note sample'
    deck.save(folder / 'notes.pptx')
    book = Workbook()
    book.active.append(['Browser sheet sample', 2])
    book.active.append(['=B1*2'])  # no saved result, so this one is flagged
    book.save(folder / 'book.xlsx')
    (folder / 'table.csv').write_text('name,value\nBrowser csv sample,3\n', encoding='utf-8')


check_file_list()
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp) / 'files'
    folder.mkdir()
    samples(folder)
    serve.DIST = Path(tmp) / 'dist'
    built = serve.build()
    listed = json.loads((built / 'py' / 'modules.json').read_text(encoding='utf-8'))
    assert sorted(listed) == sorted(p.name for p in (built / 'py').glob('*.py')), listed
    block_what_the_page_lacks()
    sys.path.insert(0, str(built / 'py'))
    import web_convert
    assert Path(web_convert.__file__).parent == built / 'py'

    for file, expected in (('word.docx', 'Browser word sample'), ('deck.pptx', 'Browser slide sample'),
                           ('book.xlsx', 'Browser sheet sample'), ('table.csv', 'Browser csv sample'),
                           ('notes.pptx', 'Browser table sample'), ('notes.pptx', 'Browser note sample')):
        result = json.loads(web_convert.convert_upload(folder / file))
        assert expected in result['markdown'], (file, result)
        assert 'check.txt' not in result['markdown'], (file, result)
        for item in result['flags']:
            assert f"> - {item['where']}: {item['reason']}" in result['markdown'], (file, item)
    assert json.loads(web_convert.convert_upload(folder / 'book.xlsx'))['flags'], 'expected a flag'
    flags = json.loads(web_convert.convert_upload(folder / 'deck.pptx'))['flags']
    assert [f['reason'] for f in flags] == ['picture: code cannot tell what it shows'], flags
    assert sorted(p.name for p in folder.iterdir()) == ['book.xlsx', 'deck.pptx', 'notes.pptx', 'table.csv', 'word.docx']
    try:
        web_convert.convert_upload(folder / 'paper.pdf')
    except ValueError:
        pass
    else:
        raise AssertionError('PDF was accepted')

print('web checks passed')
