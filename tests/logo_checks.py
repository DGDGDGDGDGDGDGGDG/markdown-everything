"""Conservative repeated-image discovery and explicit approval checks.

Synthetic fixtures give known answers; OCR and Markdown conversion are stubbed
in pipeline tests so these checks do not download or depend on OCR models.
"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pymupdf
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import decorations
import pdf_pipeline
import pages


def artwork(colour='navy'):
    image = Image.new('RGB', (100, 40), 'white')
    ImageDraw.Draw(image).rectangle((4, 4, 94, 34), fill=colour)
    data = io.BytesIO()
    image.save(data, format='PNG')
    return data.getvalue()


def document(count=3, bounds=(20, 15, 70, 35), extra=False, overlap=False):
    doc = pymupdf.open()
    for number in range(count):
        page = doc.new_page(width=600, height=800)
        page.insert_textbox((60, 150, 540, 300),
                            'These ordinary document words are all extractable and carry the body content. '
                            'This paragraph contains enough words to avoid treating it as a scan or short visual page.')
        page.insert_image(bounds, stream=artwork())
        if extra:
            page.insert_image((120, 400, 420, 520), stream=artwork('green'))
        if overlap:
            page.insert_text((22, 28), 'DRAFT', fontsize=8)
    return doc


class Output(io.StringIO):
    def reconfigure(self, **kwargs):
        pass


class LogoChecks(unittest.TestCase):
    def test_exact_repeats_are_candidates_not_semantic_approvals(self):
        with document() as doc:
            images, candidates = decorations.discover(doc)
        self.assertEqual(len(images), 3)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]['pages'], [1, 2, 3])
        self.assertNotIn('ignored', candidates[0])

    def test_body_images_short_documents_and_text_overlaps_are_not_candidates(self):
        for kwargs in [{'bounds': (120, 400, 170, 420)}, {'count': 2}, {'overlap': True}]:
            with self.subTest(kwargs=kwargs), document(**kwargs) as doc:
                self.assertEqual(decorations.discover(doc)[1], [])

    def test_changed_artwork_never_inherits_approval(self):
        with document() as doc:
            old_id = decorations.discover(doc)[1][0]['id']
        with document() as doc:
            for page in doc:
                page.insert_image((20, 15, 70, 35), stream=artwork('red'))
            changed = decorations.discover(doc)[1]
        self.assertTrue(changed)
        self.assertNotIn(old_id, {item['id'] for item in changed})

    def run_pipeline(self, source, out, *options):
        class Converter:
            def convert(self, path):
                with pymupdf.open(path) as doc:
                    return types.SimpleNamespace(text_content=doc[0].get_text())
        fake_ocr = types.SimpleNamespace(RapidOCR=lambda: lambda *_: ([], None))
        with patch.object(pdf_pipeline, 'MarkItDown', Converter), patch.dict(sys.modules, {'rapidocr_onnxruntime': fake_ocr}):
            pdf_pipeline.main([str(source), str(out), *options])
        return json.loads((out / 'report.json').read_text(encoding='utf-8'))

    def test_default_flags_then_explicit_approval_skips_only_the_candidate(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            source = folder / 'source.pdf'
            with document() as doc:
                doc.save(source)
            strict = self.run_pipeline(source, folder / 'strict')
            self.assertTrue(all('embedded image may contain meaningful content' in p['reasons'] for p in strict['pages']))
            candidate = strict['decorations'][0]
            self.assertFalse(candidate['ignored'])
            self.assertTrue((folder / 'strict' / candidate['preview']).exists())
            approved = self.run_pipeline(source, folder / 'approved', '--ignore-decoration', candidate['id'])
            self.assertTrue(all(not p['reasons'] for p in approved['pages']))
            self.assertTrue(all(p['ignored_decorations'] == [candidate['id']] for p in approved['pages']))
            structured = json.loads((folder / 'approved' / 'pages.json').read_text(encoding='utf-8'))
            self.assertEqual(len(structured), 3)
            self.assertTrue(all(p['ignored_decorations'] == [candidate['id']] for p in structured))
            self.assertTrue(all(any('Review policy:' in note for note in p['notes']) for p in structured))
            with document(extra=True) as doc:
                doc.save(folder / 'extra.pdf')
            other = self.run_pipeline(folder / 'extra.pdf', folder / 'other', '--ignore-decoration', candidate['id'])
            self.assertTrue(all('embedded image may contain meaningful content' in p['reasons'] for p in other['pages']))
            self.assertTrue(all(len(p['regions']) == 1 for p in other['pages']))
            output = Output()
            with contextlib.redirect_stdout(output):
                pages.main([str(folder / 'strict'), '--decorations'])
            self.assertEqual(output.getvalue().count('ID: ' + candidate['id']), 1)
            with contextlib.redirect_stderr(Output()), self.assertRaises(SystemExit) as stopped:
                self.run_pipeline(source, folder / 'unknown', '--ignore-decoration', 'unknown')
            self.assertEqual(stopped.exception.code, 2)

    def test_approval_preserves_superscript_content_notes_and_formula_warning(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with document() as doc:
                for page in doc:
                    base = 'v = x'
                    page.insert_text((60, 350), base, fontsize=12)
                    page.insert_text((60 + pymupdf.get_text_length(base, fontsize=12), 344), '2', fontsize=8)
                candidate = decorations.discover(doc)[1][0]['id']
                doc.save(folder / 'formula.pdf')
            report = self.run_pipeline(folder / 'formula.pdf', folder / 'out', '--ignore-decoration', candidate)
            records = json.loads((folder / 'out/pages.json').read_text(encoding='utf-8'))
            for page, review in zip(records, report['pages']):
                self.assertIn('<sup>2</sup>', page['markdown'])
                self.assertTrue(any('Superscript/subscript text:' in note and '<sup>2</sup>' in note for note in page['notes']))
                self.assertIn('formula', page['flags'])
                self.assertTrue(any('Review policy:' in note for note in page['notes']))
                self.assertNotIn('embedded image may contain meaningful content', review['reasons'])
                self.assertEqual(page['ignored_decorations'], [candidate])


if __name__ == '__main__':
    unittest.main()
