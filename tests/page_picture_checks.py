"""Page pictures: flagged pages by default, every page on request, never changing the reading."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pymupdf  # test-only: builds the sample PDFs
from PIL import Image

import convert
import pdf_pipeline
import pdfengine


def quiet(function, *args, **kwargs):
    stream = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')  # convert.main reconfigures it
    with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
        try:
            code = function(*args, **kwargs) or 0
        except SystemExit as exc:
            code = exc.code
    stream.flush()
    return code, stream.buffer.getvalue().decode('utf-8')


class PictureChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.source = self.folder / 'two pages.pdf'
        document = pymupdf.open()
        page = document.new_page(width=600, height=800)
        for row in range(6):
            page.insert_text((72, 90 + 24 * row), f'Plain sentence number {row} about the harbour and its boats today.')
        swatch = io.BytesIO()
        Image.new('RGB', (80, 80), 'navy').save(swatch, 'PNG')
        document.new_page(width=600, height=800).insert_image(pymupdf.Rect(72, 90, 472, 490),
                                                             stream=swatch.getvalue())  # flagged: a picture
        document.save(self.source)

    def extract(self, name, **options):
        out = self.folder / name
        quiet(pdf_pipeline.extract_pdf, self.source, out, **options)
        pages = json.loads((out / 'report.json').read_text(encoding='utf-8'))['pages']
        return out, pages, (out / 'extracted.md').read_text(encoding='utf-8')

    def test_default_pictures_flagged_pages_only(self):
        out, pages, text = self.extract('default')
        self.assertEqual([p['image'] for p in pages], [None, 'page-2.png'])
        self.assertEqual(sorted(p.name for p in out.glob('page-?.*')), ['page-2.png'])
        self.assertNotIn('![Page', text)

    def test_all_pages_at_the_chosen_size_and_format(self):
        _, plain_pages, plain_text = self.extract('plain')
        for name, options, size in (('default', {}, (900, 1200)), ('big', {'image_scale': 2}, (1200, 1600)),
                                    ('jpg', {'image_scale': 1, 'image_format': 'jpg'}, (600, 800))):
            with self.subTest(name):
                out, pages, text = self.extract(name, page_images='all', **options)
                kind = options.get('image_format', 'png')
                self.assertEqual([p['image'] for p in pages], [f'page-1.{kind}', f'page-2.{kind}'])
                self.assertEqual(sorted(p.name for p in out.glob('page-?.*')), [f'page-1.{kind}', f'page-2.{kind}'])
                for page in pages:
                    with Image.open(out / page['image']) as picture:
                        self.assertEqual(picture.size, size)
                self.assertEqual([p['flags'] for p in pages], [p['flags'] for p in plain_pages])
                if kind == 'png':
                    self.assertEqual(text, plain_text)

    def test_each_picture_is_saved_once(self):
        saved = []
        original = pdfengine._Pixmap.save

        def counting(pixmap, target):
            saved.append(Path(target).name)
            return original(pixmap, target)

        with mock.patch.object(pdfengine._Pixmap, 'save', counting):
            self.extract('once', page_images='all')
        self.assertEqual(sorted(n for n in saved if n in ('page-1.png', 'page-2.png')), ['page-1.png', 'page-2.png'])

    def test_ocr_reads_the_same_picture_whatever_is_saved(self):
        read = []

        def reading(engine, page, path, *args):
            with Image.open(path) as picture:
                read.append(picture.size)
            return [], False

        with mock.patch.object(pdf_pipeline, 'load_engine', return_value=lambda *a, **k: ([], None)), \
                mock.patch.object(pdf_pipeline.ocr_prepare, 'read_page', reading):
            self.extract('read', image_scale=3, image_format='jpg', ocr_pages=['2'])
        self.assertEqual(read, [(900, 1200)])

    def test_links_in_the_folder_and_beside_the_original(self):
        out, _, text = self.extract('linked', page_images='all', link_pages=True)
        self.assertIn('## Page 1\n\n![Page 1](page-1.png)\n', text)
        records = json.loads((out / 'pages.json').read_text(encoding='utf-8'))
        self.assertNotIn('![Page', records[0]['markdown'])
        code, printed = quiet(convert.main, [str(self.source), '--page-images', 'all', '--link-pages'])
        self.assertEqual(code, 0, printed)
        markdown = self.source.with_suffix('.md').read_text(encoding='utf-8')
        self.assertIn('![Page 2](two%20pages%20-%20PDF%20check/page-2.png)', markdown)
        self.assertTrue((self.folder / 'two pages - PDF check' / 'page-2.png').is_file())

    def test_bad_settings_and_other_files(self):
        with self.assertRaises(ValueError):
            pdf_pipeline.extract_pdf(self.source, self.folder / 'bad', image_scale=9)
        self.assertEqual(quiet(convert.main, [str(self.source), '--image-scale', '9'])[0], 2)
        note = self.folder / 'note.txt'
        note.write_text('hello', encoding='utf-8')
        code, printed = quiet(convert.main, [str(note), '--page-images', 'all'])
        self.assertEqual(code, 0, printed)
        self.assertIn('PDFs only', printed)


if __name__ == '__main__':
    unittest.main()
