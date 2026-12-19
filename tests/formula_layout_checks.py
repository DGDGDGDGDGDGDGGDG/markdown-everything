"""Formula layouts of a typeset probe page: roots in fraction tops, cube roots, sums whose limits are wider than
the sign, braces with rows, equation numbers and equations split over lines. The page is own content set by LaTeX
(tests/data/formula_layout_probe.tex)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pdfengine  # noqa: E402
import structure  # noqa: E402

PROBE = Path(__file__).resolve().parent / 'data' / 'formula_layout_probe.pdf'


class FormulaLayoutChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = pdfengine.open(str(PROBE))

    def fractions(self):
        return structure.strict_fractions(self.pages[0])

    def test_root_in_a_fraction_top_is_kept(self):
        self.assertIn(('√(a<sup>2</sup> + b<sup>2</sup>)', 'c + d'), self.fractions())

    def test_root_in_a_fraction_bottom_is_kept(self):
        self.assertIn(('x − y', '√n'), self.fractions())

    def test_cube_roots_keep_their_index(self):
        found = self.fractions()
        self.assertIn(('1', '<sup>3</sup>√(k + 1)'), found)
        self.assertIn(('<sup>3</sup>√m', '2z'), found)

    def test_sum_with_limits_wider_than_the_sign(self):
        found = self.fractions()
        self.assertIn(('∑<sup>n</sup><sub>i=1</sub> x<sub>i</sub>', 'n'), found)
        self.assertIn(('1', '∑<sup>n</sup><sub>i=1</sub> y<sub>i</sub>'), found)

    def test_braces_with_rows(self):
        self.assertEqual(structure.case_layouts(self.pages[0]), [
            'f(x) = { x<sup>2</sup> | x > 0 ; −x | x ≤ 0 }',
            'g(n) = { 1 | n = 0 ; 2n | 0 < n < 5 ; n<sup>2</sup> − 1 | n ≥ 5 }'])

    def test_equation_number_returns_to_its_equation_and_split_lines_join(self):
        self.assertEqual(structure.equation_lines(self.pages[0]), [])
        self.assertEqual(structure.equation_lines(self.pages[1]), [
            'E = mc<sup>2</sup> + (p<sup>2</sup>)/(2m)  (1)',
            'Var(X) = E[X<sup>2</sup>] − (E[X])<sup>2</sup> = ∑<sub>x</sub> x<sup>2</sup>p(x) − µ<sup>2</sup>'])

    def test_prose_with_a_number_in_brackets_is_not_an_equation(self):
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 100), 'See the earlier result for details.', fontsize=11)
        page.insert_text((480, 100), '(2)', fontsize=11)
        page.insert_text((72, 130), '= is a sign that opens this line', fontsize=11)
        self.assertEqual(structure.equation_lines(pdfengine.open(stream=doc.tobytes())[0]), [])


if __name__ == '__main__':
    unittest.main()
