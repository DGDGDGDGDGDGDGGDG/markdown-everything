"""Visible-text rebuild: split-ligature letters survive, and a stray off-page glyph does not switch off subscript marking."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pymupdf  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import pdf_pipeline
import structure  # noqa: E402


class FakePage:
    rect = pymupdf.Rect(0, 0, 600, 800)

    def get_texttrace(self):
        # one span wholly off the page makes the function rebuild the text
        return [{'type': 0, 'bbox': (-300, 10, -200, 20), 'chars': [(111, 0, (-300, 20), (-300, 10, -295, 20))]}]

    def get_text(self, mode):
        def char(c, x0, x1):
            return {'c': c, 'origin': (x0, 100), 'bbox': (x0, 90, x1, 102)}
        chars = [char('D', 10, 17), char('e', 17, 23), char('f', 23, 28),
                 char('i', 28, 28),   # ligature second letter: empty box
                 char('n', 28, 34), char('Z', -400, -390)]  # last one is off the page
        return {'blocks': [{'lines': [{'spans': [{'chars': chars}]}]}]}


class Ligature(unittest.TestCase):
    def test_empty_box_letter_kept_and_off_page_letter_dropped(self):
        text, extras = pdf_pipeline.visible_native_text(FakePage())
        self.assertEqual(text, 'Defin')
        self.assertTrue(extras)

    def test_real_page_after_layout_library_import(self):
        try:
            import pymupdf4llm  # noqa: F401  (changes the boxes of split ligatures)
        except Exception:
            self.skipTest('layout library not installed')
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 100), 'The first definition of flow')
        page.insert_text((-200, 100), 'off page text', fontsize=10)
        text, extras = pdf_pipeline.visible_native_text(page)
        self.assertIn('first definition', text.replace('\xa0', ' '))
        self.assertTrue(extras)

    def test_off_page_glyph_does_not_disable_subscripts(self):
        import tempfile
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 100), 'Let A', fontsize=12)
        x = 72 + pymupdf.get_text_length('Let A', fontsize=12)
        page.insert_text((x, 103), '6', fontsize=8)
        page.insert_text((x + pymupdf.get_text_length('6', fontsize=8), 100), ' = {the sum is 6}.', fontsize=12)
        page.insert_text((-200, 100), 'x', fontsize=10)  # lies outside the page
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'in.pdf'
            document.save(source)
            records = pdf_pipeline.extract_pdf(source, Path(folder) / 'out')
        self.assertIn('A<sub>6</sub>', records[0]['markdown'])

    def test_false_table_rows_around_a_formula_are_replaced(self):
        import tempfile
        from unittest import mock

        class Fake:
            def convert(self, path):
                class Result:
                    text_content = '\n'.join(f'| a{i} | b{i} | c |' for i in range(8)) + '\n(cid:90)'
                return Result()
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 100), 'Then P(A) = 1 - P(B) holds for any events A and B.', fontsize=12)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(pdf_pipeline, 'MarkItDown', Fake):
            source = Path(folder) / 'in.pdf'
            document.save(source)
            records = pdf_pipeline.extract_pdf(source, Path(folder) / 'out')
            kept = (Path(folder) / 'out' / 'page-1-first-reading.md').read_text(encoding='utf-8')
        self.assertIn('P(A) = 1 - P(B)', records[0]['markdown'])
        self.assertNotIn('(cid:', records[0]['markdown'])
        self.assertIn('| a0 |', kept)
        self.assertTrue(any('first extractor wrote table rows' in r for r in records[0]['reasons']))

    def test_words_run_together_replace_table_rows_even_with_a_real_table(self):
        import tempfile
        from unittest import mock

        class Fake:
            def convert(self, path):
                class Result:
                    text_content = '\n'.join(f'| a{i} | b{i} | c |' for i in range(8)) + '\nPleaseworkonthequestionsbeforeattendingthetutorial.'
                return Result()
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 100), 'Please work on the questions before attending the tutorial.', fontsize=12)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(pdf_pipeline, 'MarkItDown', Fake):
            source = Path(folder) / 'in.pdf'
            document.save(source)
            records = pdf_pipeline.extract_pdf(source, Path(folder) / 'out')
        self.assertIn('Please work on the questions', records[0]['markdown'])

    def test_italic_base_overlapping_its_subscript_still_gets_the_subscript(self):
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 100), 'P(F', fontsize=11)
        x = 72 + pymupdf.get_text_length('P(F', fontsize=11) - 1.2  # overlap, as with an italic F
        page.insert_text((x, 101.6), '1', fontsize=8)
        page.insert_text((x + 5, 100), ' = 0.6 and Q(2', fontsize=11)
        page.insert_text((x + 50, 100), ')', fontsize=11)
        lines = structure.superscript_lines(page)
        self.assertTrue(any('F<sub>1</sub>' in line for line in lines), lines)

    def test_detected_table_replaces_a_partial_shaded_grid(self):
        document = pymupdf.open()
        page = document.new_page()
        rows = [('Dimension', 'Components'), ('Mechanism', 'Invocation'), ('Definitions', 'Interface'), ('Format', 'Native'), ('Protocol', 'Other')]
        for i, (a, b) in enumerate(rows):
            top = 100 + i * 30
            if i in (2, 3):
                page.draw_rect(pymupdf.Rect(72, top, 372, top + 30), color=None, fill=(.85, .85, .92))
            page.draw_rect(pymupdf.Rect(72, top, 222, top + 30), color=(.6, .6, .7), width=.8)
            page.draw_rect(pymupdf.Rect(222, top, 372, top + 30), color=(.6, .6, .7), width=.8)
            page.insert_text((80, top + 20), a, fontsize=11)
            page.insert_text((230, top + 20), b, fontsize=11)
        tables, _ = structure.checked_tables(page)
        self.assertEqual(max(len(t['rows']) + 1 for t in tables), 5, tables)


if __name__ == '__main__':
    unittest.main()
