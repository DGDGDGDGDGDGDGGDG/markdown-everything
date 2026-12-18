"""Per-page comparison of the two text readers, on constructed pages and readings."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pymupdf  # noqa: E402
import cross_check  # noqa: E402
import pdf_pipeline  # noqa: E402

PAGE = ('The total cost of the project is the sum of the cost of every part. '
        'Each part has a price and a count, and the price is quoted per unit. '
        'We add the parts together and then compare the result with the budget. ' * 2)
PAGE_MATH = PAGE + ' \u2211 x \u222b f'


class Verdicts(unittest.TestCase):
    def test_unreadable_codes_lose(self):
        first = PAGE_MATH.replace('\u2211', '(cid:88)')
        verdict, a, b = cross_check.compare(first, PAGE_MATH, PAGE_MATH)
        self.assertEqual(verdict, 'second')
        self.assertEqual(a['cid'], 1)

    def test_false_table_rows_lose_when_long(self):
        rows = '\n'.join(f'| line {i} of the text | x |' for i in range(8))
        plain = '\n'.join(f'line {i} of the text x' for i in range(8))
        verdict, *_ = cross_check.compare(rows + '\n' + PAGE, plain + '\n' + PAGE, plain + '\n' + PAGE)
        self.assertEqual(verdict, 'second')

    def test_rows_backed_by_a_detected_table_stay(self):
        rows = '\n'.join(f'| line {i} | {i} |' for i in range(8))
        plain = '\n'.join(f'line {i} {i}' for i in range(8))
        verdict, *_ = cross_check.compare(rows + '\n' + PAGE, plain + '\n' + PAGE, plain + '\n' + PAGE, real_table_rows=8)
        self.assertEqual(verdict, 'agree')

    def test_short_table_stays(self):
        rows = '\n'.join(f'| line {i} | {i} |' for i in range(3))
        plain = '\n'.join(f'line {i} {i}' for i in range(3))
        verdict, *_ = cross_check.compare(rows + '\n' + PAGE, plain + '\n' + PAGE, plain + '\n' + PAGE)
        self.assertEqual(verdict, 'agree')

    def test_run_together_words_lose(self):
        glued = PAGE.replace(' ', '', 40)
        verdict, *_ = cross_check.compare(glued, PAGE, PAGE)
        self.assertEqual(verdict, 'second')

    def test_lost_signs_lose(self):
        verdict, a, _ = cross_check.compare(PAGE, PAGE_MATH, PAGE_MATH)
        self.assertEqual(verdict, 'second')
        self.assertEqual(a['lost_math'], 2)

    def test_identical_readings_agree(self):
        self.assertEqual(cross_check.compare(PAGE_MATH, PAGE_MATH, PAGE_MATH)[0], 'agree')

    def test_each_better_somewhere_is_neither(self):
        first = PAGE_MATH + ' (cid:5)'                      # codes in the first
        second = PAGE_MATH.replace('\u222b', '')            # a sign lost in the second
        self.assertEqual(cross_check.compare(first, second, PAGE_MATH)[0], 'neither')

    def test_first_wins_when_second_is_worse(self):
        second = PAGE_MATH.replace('\u2211', '(cid:88)')
        self.assertEqual(cross_check.compare(PAGE_MATH, second, PAGE_MATH)[0], 'first')


class InPipeline(unittest.TestCase):
    def run_page(self, first_reading):
        document = pymupdf.open()
        page = document.new_page()
        y = 60
        for line in PAGE_MATH.replace('. ', '.\n').splitlines():
            page.insert_text((50, y), line, fontsize=9)
            y += 14
        converter = types.SimpleNamespace(convert=lambda _: types.SimpleNamespace(text_content=first_reading))
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'in.pdf'
            document.save(source)
            with patch.object(pdf_pipeline, 'MarkItDown', lambda: converter):
                records = pdf_pipeline.extract_pdf(source, Path(folder) / 'out')
            saved = list((Path(folder) / 'out').glob('page-1-first-reading.md'))
        return records[0], bool(saved)

    def test_damaged_first_reading_is_replaced_and_kept_aside(self):
        record, saved = self.run_page('(cid:88) (cid:89) ' + PAGE)
        self.assertNotIn('(cid:', record['markdown'])
        self.assertTrue(saved)
        self.assertTrue(any('two text readers disagreed' in f for f in record['reasons']))

    def test_good_first_reading_is_untouched(self):
        record, saved = self.run_page(PAGE_MATH)
        self.assertFalse(saved)
        self.assertFalse(any('two text readers' in f for f in record['reasons']))


if __name__ == '__main__':
    unittest.main()
