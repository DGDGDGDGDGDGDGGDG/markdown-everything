"""OCR is optional: without the package, conversion still runs and says what was not read; with it, words are read."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import pymupdf
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import convert  # noqa: E402
import ocr_guard  # noqa: E402
import office  # noqa: E402
import pdf_pipeline  # noqa: E402

WORD = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


class Samples(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        # An engine cached by an earlier conversion would hide the missing package.
        for module, name in ((convert, '_image_engine'), (office, '_engine')):
            patcher = patch.object(module, name, None)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.picture = self.folder / 'scan.png'
        image = Image.new('RGB', (1200, 300), 'white')
        ImageDraw.Draw(image).text((60, 100), 'Scanned walrus sentence', fill='black',
                                   font=ImageFont.load_default(size=64))
        image.save(self.picture)

    def scanned_pdf(self):
        source = self.folder / 'scanned.pdf'
        with pymupdf.open() as document:
            page = document.new_page(width=600, height=150)
            page.insert_image(page.rect, filename=str(self.picture))
            document.save(source)
        return source

    def extract(self, source, **options):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            records = pdf_pipeline.extract_pdf(source, self.folder / 'out', **options)
        return records, (self.folder / 'out' / 'extracted.md').read_text(encoding='utf-8'), out.getvalue()


class WithoutOcr(Samples):
    def setUp(self):
        super().setUp()
        # A None entry makes the import fail, as it does when the package is not installed.
        patcher = patch.dict(sys.modules, {'rapidocr_onnxruntime': None})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_package_counts_as_absent(self):
        self.assertFalse(ocr_guard.installed())
        with self.assertRaises(ocr_guard.OcrNotInstalled):
            ocr_guard.load_engine()

    def test_scanned_page_is_marked_unread(self):
        records, text, printed = self.extract(self.scanned_pdf())
        self.assertIn('Page not read by OCR', text)
        self.assertIn('pip install ".[ocr]"', text)
        self.assertTrue(any('unread scan' in r for r in records[0]['reasons']), records[0]['reasons'])
        self.assertIn('not read', printed)
        report = json.loads((self.folder / 'out' / 'report.json').read_text(encoding='utf-8'))
        self.assertTrue((self.folder / 'out' / report['pages'][0]['image']).is_file())

    def test_pictures_beside_text_are_marked_unread(self):
        source = self.folder / 'mixed.pdf'
        with pymupdf.open() as document:
            page = document.new_page()
            for line in range(5):
                page.insert_text((72, 72 + 20 * line), 'Plain native words about harbours and their many boats')
            page.insert_image(pymupdf.Rect(72, 300, 400, 400), filename=str(self.picture))
            document.save(source)
        records, text, _ = self.extract(source)
        self.assertIn('harbours', text)
        self.assertIn('Words inside the pictures on this page were not read', text)
        self.assertTrue(any('unread' in r for r in records[0]['reasons']), records[0]['reasons'])

    def test_requested_ocr_says_it_did_not_run(self):
        source = self.folder / 'native.pdf'
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), 'Plain native words about harbours and their many boats')
            document.save(source)
        _, text, _ = self.extract(source, ocr_pages=['1'])
        self.assertIn('harbours', text)
        self.assertIn('Requested OCR did not run', text)

    def test_picture_file(self):
        text, _, flags = convert.convert_image(self.picture)
        self.assertIn('Words in this image were not read', text)
        self.assertNotIn('[Local OCR;', text)
        self.assertIn('unread', flags[0]['reason'])

    def test_picture_in_an_office_file(self):
        flags = []
        office.Pictures(self.folder, flags).add('Picture 1', 'word/media/image1.png', self.picture.read_bytes())
        self.assertIn('words were not read', flags[0]['reason'])

    def test_word_file_still_converts(self):
        source = self.folder / 'word.docx'
        with zipfile.ZipFile(source, 'w') as archive:
            archive.writestr('_rels/.rels',
                             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>')
            archive.writestr('word/document.xml', f'<w:document xmlns:w="{WORD}"><w:body><w:p><w:r>'
                             '<w:t>Paragraph about lighthouses</w:t></w:r></w:p></w:body></w:document>')
        text, _ = office.convert(source, self.folder)
        self.assertIn('lighthouses', text)


@unittest.skipUnless(ocr_guard.installed(), 'the optional OCR package is not installed')
class WithOcr(Samples):
    def test_scanned_page_is_read(self):
        records, text, _ = self.extract(self.scanned_pdf())
        self.assertIn('walrus', text.lower())
        self.assertNotIn(ocr_guard.MISSING, text)

    def test_picture_file_is_read(self):
        text, _, flags = convert.convert_image(self.picture)
        self.assertIn('walrus', text.lower())
        self.assertNotIn(ocr_guard.MISSING, flags[0]['reason'])


if __name__ == '__main__':
    unittest.main()
