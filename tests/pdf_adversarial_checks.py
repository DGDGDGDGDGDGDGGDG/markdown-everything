"""Regression checks for PDF metadata, visibility and directional fallbacks."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unicodedata
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pymupdf
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import pdf_pipeline


class Checks(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[1] / 'tmp'
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix='pdf-adversarial-', dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def extract(self, doc, **options):
        source = self.folder / 'source.pdf'
        doc.save(source)
        doc.close()
        # Deliberately wrong converter text tests that native visibility/direction
        # safeguards replace it, rather than relying on a dependency accident.
        converter = types.SimpleNamespace(convert=lambda _: types.SimpleNamespace(text_content='WRONG COPY'))
        self.ocr_calls = 0
        def read_ocr(*_):
            self.ocr_calls += 1
            return [], None
        ocr = types.SimpleNamespace(RapidOCR=lambda: read_ocr)
        with patch.object(pdf_pipeline, 'MarkItDown', lambda: converter), patch.dict(sys.modules, {'rapidocr_onnxruntime': ocr}):
            rows = pdf_pipeline.extract_pdf(source, self.folder / 'out', **options)
        return rows, (self.folder / 'out' / 'extracted.md').read_text(encoding='utf-8')

    def document(self):
        d = pymupdf.open()
        d.new_page().insert_text((60, 60), 'Visible body text')
        return d

    def test_attachment_metadata_flagged_and_available_on_flagged_page(self):
        d = self.document()
        d.embfile_add('../prices.csv', b'PRIVATE_PAYLOAD', filename='prices.csv')
        rows, text = self.extract(d)
        self.assertIn('Embedded attachment', text)
        self.assertIn('prices.csv', text)
        self.assertTrue(rows[0]['flags'])
        self.assertTrue(any('Embedded attachment' in n for n in rows[0]['notes']))
        self.assertNotIn('PRIVATE_PAYLOAD', text)
        self.assertFalse((self.folder / 'prices.csv').exists())
        self.assertIn('[PDF annotations, form values and links', text)

    def test_optional_hidden_layer_never_becomes_main_body(self):
        d = self.document()
        oc = d.add_ocg('Answers', on=False)
        d[0].insert_text((60, 100), 'SECRET-HIDDEN-742', oc=oc)
        rows, text = self.extract(d)
        self.assertIn('Visible body text', text)
        self.assertNotIn('SECRET-HIDDEN-742', text)
        self.assertNotIn('WRONG COPY', text)
        self.assertTrue(any('optional-content' in s for s in rows[0]['reasons']))

    def test_visible_layer_text_is_preserved(self):
        d = self.document()
        oc = d.add_ocg('Visible annotations', on=True)
        d[0].insert_text((60, 100), 'VISIBLE-LAYER-951', oc=oc)
        _, text = self.extract(d)
        self.assertIn('VISIBLE-LAYER-951', text)

    def test_right_to_left_uses_native_logical_order(self):
        d = self.document()
        d[0].insert_htmlbox(pymupdf.Rect(60, 110, 450, 200), '<p dir="rtl">مرحبا بالعالم English 742</p>')
        second_word = d[0].get_text().split()[1]
        rows, text = self.extract(d)
        # Each word reads first letter first. Where lines break in mixed-direction text is not promised.
        read = unicodedata.normalize('NFKC', text)
        # NFKC turns the font's shaped forms into plain letters; the second word holds an unmapped ligature.
        self.assertIn('مرحبا', read)
        second = unicodedata.normalize('NFKC', second_word)
        self.assertIn(second, read)
        self.assertIn('English', read)
        self.assertIn('742', read)
        self.assertNotIn('WRONG COPY', text)
        self.assertTrue(any('right-to-left' in s for s in rows[0]['reasons']))

    def test_dominant_sideways_text_has_coherent_native_words(self):
        d = pymupdf.open(); p = d.new_page()
        p.insert_text((100, 600), 'SIDEWAYS VALUE 80610', rotate=90)
        rows, text = self.extract(d)
        self.assertIn('SIDEWAYS VALUE 80610', text)
        self.assertTrue(any('sideways text normalized' in s for s in rows[0]['reasons']))

    def test_normal_pdf_is_not_rejected_as_damaged(self):
        rows, _ = self.extract(self.document())
        self.assertEqual(len(rows), 1)

    def test_explicit_vertical_cjk_column_order(self):
        def line(x, y, text):
            return {'wmode': 1, 'dir': (0, 1), 'bbox': (x, y, x + 10, y + 10), 'spans': [{'text': text}]}
        runs = [line(20, 20, '本'), line(40, 20, 'い'), line(20, 10, '日'), line(40, 10, 'あ')]
        self.assertEqual(pdf_pipeline.vertical_native_text(runs), 'あい\n日本')
        self.assertEqual(pdf_pipeline.vertical_native_text([line(20, 10, 'ASCII')]), '')

    def test_native_table_rows_retain_associations_and_literal_cells(self):
        text = pdf_pipeline.native_table_markdown({'header': ['', 'plain', 'ResNet'], 'rows': [
            ['18 layers', '27.94', '27.88'], ['34 layers', '28.54', '25.03'], ['a|b', '<x>', '**literal**']]})
        self.assertIn('| 34 layers | 28.54 | 25.03 |', text)
        self.assertIn(r'a\|b', text)
        self.assertIn('&lt;x&gt;', text)
        self.assertIn(r'\*\*literal\*\*', text)

    def test_nonpainted_and_offpage_text_separated(self):
        d = self.document()
        d[0].insert_text((60, 100), 'INVISIBLE-742', render_mode=3)
        d[0].insert_text((60, 1500), 'OFFPAGE-951')
        rows, text = self.extract(d)
        body, extras = text.split('[PDF annotations, form values and links', 1)
        self.assertNotIn('INVISIBLE-742', body)
        self.assertNotIn('OFFPAGE-951', body)
        self.assertNotIn('INVISIBLE-742', rows[0]['text'])
        self.assertIn('Non-painted PDF source text', extras)
        self.assertIn('INVISIBLE-742', extras)
        self.assertIn('OFFPAGE-951', extras)

    def test_visible_duplicate_at_same_origin_survives(self):
        d = self.document()
        d[0].insert_text((60, 100), 'DUPLICATE-742', render_mode=3)
        d[0].insert_text((60, 100), 'DUPLICATE-742')
        rows, _ = self.extract(d)
        self.assertIn('DUPLICATE-742', rows[0]['text'])

    def test_white_on_dark_is_not_filtered(self):
        d = self.document()
        d[0].draw_rect(pymupdf.Rect(50, 75, 400, 120), fill=(0, 0, 0))
        d[0].insert_text((60, 100), 'VISIBLE WHITE', color=(1, 1, 1))
        self.assertEqual(pdf_pipeline.visible_native_text(d[0]), (None, []))
        rows, _ = self.extract(d)
        self.assertIn('VISIBLE WHITE', rows[0]['text'])

    def test_searchable_scan_layer_retained_as_nonvisual_metadata(self):
        d = self.document()
        image = d[0].get_pixmap().tobytes('png')
        d.close()
        d = pymupdf.open(); p = d.new_page()
        p.insert_image(p.rect, stream=image)
        p.insert_text((60, 100), 'SEARCHABLE OCR LAYER 742', render_mode=3)
        body, extras = pdf_pipeline.visible_native_text(p)
        self.assertEqual(body, '')
        self.assertTrue(any('SEARCHABLE OCR LAYER 742' in text for text in extras))
        rows, text = self.extract(d)
        self.assertIn('SEARCHABLE OCR LAYER 742', text)
        self.assertTrue(rows[0]['flags'])

    def test_requested_ocr_runs_when_vertical_native_skips_automatic_ocr(self):
        with patch.object(pdf_pipeline, 'vertical_native_text', return_value='日本語' * 20):
            self.extract(self.document(), ocr_pages=['1'])
        self.assertEqual(self.ocr_calls, 1)

    def test_nonvisible_layers_cannot_enter_layout_rewriters(self):
        d = self.document()
        oc = d.add_ocg('Hidden', on=False)
        d[0].insert_text((60, 100), 'HIDDEN-742', oc=oc)
        d[0].insert_text((60, 130), 'INVISIBLE-951', render_mode=3)
        with contextlib.ExitStack() as stack:
            for helper in ('tidy_tables', 'stacked_fractions', 'mark_in_place', 'join_fractions'):
                stack.enter_context(patch.object(pdf_pipeline.structure, helper, side_effect=AssertionError('unsafe layout rewrite')))
            _, text = self.extract(d)
        self.assertNotIn('HIDDEN-742', text)
        self.assertNotIn('INVISIBLE-951', text.split('[PDF annotations, form values and links')[0])

    def test_structurally_repaired_file_is_refused(self):
        d = self.document(); data = d.tobytes(); d.close()
        source = self.folder / 'damaged.pdf'
        source.write_bytes(data[:data.rfind(b'startxref')])
        with self.assertRaisesRegex(ValueError, 'damaged.*repair'):
            pdf_pipeline.extract_pdf(source, self.folder / 'out')
        self.assertFalse((self.folder / 'out' / 'pages.json').exists())

    def test_expected_invalid_pdf_cli_has_no_traceback(self):
        source = self.folder / 'empty.pdf'; source.write_bytes(b'')
        with contextlib.redirect_stderr(io.StringIO()) as out:
            code = pdf_pipeline.main([str(source), str(self.folder / 'out')])
        self.assertEqual(code, 2)
        self.assertNotIn('Traceback', out.getvalue())


if __name__ == '__main__':
    unittest.main()
