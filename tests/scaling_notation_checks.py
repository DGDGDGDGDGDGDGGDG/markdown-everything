"""A fraction that is a script (N^{a/b}), a minus before an integral in prose, bold vectors inside a prose formula, scripts left out of the
prose test, and the scorer's mixed-notation spellings. Pages are built here from standard fonts."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pymupdf  # noqa: E402
import equation_layout  # noqa: E402
import heldout_score  # noqa: E402
import pdfengine  # noqa: E402


def squash(text):
    return re.sub(r'[\s{}]', '', text)


def page_of(draw):
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=200)
    draw(page)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'page.pdf'
        doc.save(str(path))
        return pdfengine.open(str(path))[0]


def lines(draw):
    return [squash(t) for t in equation_layout.equation_text(page_of(draw))]


def put(page, x, y, text, font='helv', size=11):
    page.insert_text((x, y), text, fontsize=size, fontname=font)
    return x + pymupdf.get_text_length(text, fontname=font, fontsize=size)


class ScriptFractionChecks(unittest.TestCase):
    def test_fraction_in_an_exponent_inside_a_sentence(self):
        def draw(page):
            x = put(page, 20, 60, 'depends on the ratio ')
            x = put(page, x, 60, 'N', 'Helvetica-Oblique')
            page.insert_text((x + 1, 52), 'a', fontsize=5.5, fontname='Helvetica-Oblique')
            page.insert_text((x + 1, 58.5), 'b', fontsize=5.5, fontname='Helvetica-Oblique')
            page.draw_line((x, 53.5), (x + 6, 53.5), width=.4)
            x = put(page, x + 8, 60, '/')
            x = put(page, x, 60, 'D', 'Helvetica-Oblique')
            put(page, x, 60, ', as predicted in')
        self.assertIn('N^a/b/D', lines(draw))

    def test_small_fraction_not_beside_a_letter_stays_a_fraction_piece(self):
        def draw(page):
            put(page, 20, 60, 'x', 'Helvetica-Oblique')
            put(page, 60, 60, '=', 'helv')
            page.insert_text((80, 56), 'a', fontsize=5.5, fontname='Helvetica-Oblique')
            page.insert_text((80, 62.5), 'b', fontsize=5.5, fontname='Helvetica-Oblique')
            page.draw_line((78, 57.5), (86, 57.5), width=.4)
        self.assertNotIn('x^a/b', ''.join(lines(draw)))

    def test_minus_and_small_fraction_form_one_exponent(self):
        def draw(page):
            x = put(page, 20, 60, 'depends on ')
            x = put(page, x, 60, 'D', 'Helvetica-Oblique')
            x = put(page, x + 1, 55, '-', 'helv', 7.7)
            page.insert_text((x + 1, 52), '1', fontsize=5, fontname='helv')
            page.insert_text((x + 1, 57.5), '2', fontsize=5, fontname='helv')
            page.draw_line((x, 53), (x + 5, 53), width=.4)
            put(page, x + 8, 60, ' and so on, as predicted in the paper')
        found = ''.join(lines(draw))
        self.assertNotIn('-^', found)
        self.assertIn('D^-1/2', found)

    def test_fraction_beside_a_letter_on_the_line_above_is_not_a_script(self):
        def draw(page):
            put(page, 20, 46, 'the overall dimensionality of the representation', size=10)  # ends right above the bracket
            x = put(page, 20, 60, 'the representation drops to ', size=10)
            x = put(page, x, 60, '(', size=10)
            page.insert_text((x + 1, 56), 'd', fontsize=7, fontname='Helvetica-Oblique')
            page.insert_text((x + 1, 64.5), '2', fontsize=7, fontname='helv')
            page.draw_line((x, 57), (x + 5.6, 57), width=.4)
            x = put(page, x + 7, 60, ')', size=10)
            page.insert_text((x, 54), '2', fontsize=7, fontname='helv')
            x = put(page, x + 5, 60, 'k', 'Helvetica-Oblique', 10)
            put(page, x, 60, ' resulting in less expressive networks', size=10)
        for line in lines(draw):
            self.assertNotIn('(^', line)
            self.assertIn('(d/2)', line)


class MergedRowsChecks(unittest.TestCase):
    def test_lines_merged_from_two_rows_are_dropped(self):
        for bad in ['((|τ|)/(2|^{πk/|δ2|})) e^{−0.1065}', 'if|τ|<3/(3/22)(πδ)^2,']:
            self.assertTrue(equation_layout.unsafe_line(bad), bad)
        for good in ['x=|τ|^{k/2}e^{-1}', 'y=3/(2+3/2)', 'x=(a)/(b)']:
            self.assertFalse(equation_layout.unsafe_line(good), good)

    def test_set_7_page_does_not_write_the_merged_rows(self):
        # the equation reader on a page with a big brace: no line holds a bar followed by a script with a bar in it
        self.assertTrue(equation_layout.unsafe_line('a=((|t|)/(2|^{pk/|d2|}))'))


class MixedNotationScorerChecks(unittest.TestCase):
    def test_flat_letters_in_a_fact_with_subscript_marks(self):
        self.assertTrue(heldout_score.found('A_t = Gg/E[Gg]', 'A_{t}=G_g/E[G_g]', False))

    def test_a_missing_subscript_mark_alone_still_fails(self):
        self.assertFalse(heldout_score.found('x_i = 3', 'y=3', False))

    def test_continued_line_without_its_left_side(self):
        self.assertTrue(heldout_score.found('K = ∫ f(x) dx', '=∫f(x)dx', False, 'formula'))
        self.assertFalse(heldout_score.found('K = ∫ f(x) dx', 'K=∫g(x)dx', False, 'formula'))

    def test_left_side_left_out_only_for_formulas_and_line_starts(self):
        self.assertFalse(heldout_score.found('k = 640', 'batch size = 640', False, 'chart'))
        self.assertFalse(heldout_score.found('K = a+b', 'L = a+b', False, 'formula'))
        self.assertFalse(heldout_score.found('K = a+b', 'the sum is = a+b', False, 'formula'))
        self.assertTrue(heldout_score.found('K = a+b', 'x\n= a+b', False, 'formula'))
        self.assertTrue(heldout_score.found('K = a+b', 'x\n- = a+b', False, 'formula'))

    def test_underscore_in_a_name_is_not_a_subscript_mark(self):
        self.assertFalse(heldout_score.found('batch_norm', 'batch normalization', False))
        self.assertTrue(heldout_score.found('batch_norm', 'batch_norm', False))
        self.assertTrue(heldout_score.found('A_t = Gg/E[Gg]', 'A_{t}=G_g/E[G_g]', False))

    def test_minus_and_comparison_stay_inside_a_product_numerator(self):
        for left, right in [('(1 - D(x))/2', '1 - D(x)/2'), ('(1 − D(x))/2', '1 − D(x)/2'),
                            ('(a ± b(x))/2', 'a ± b(x)/2'), ('(a ≤ b(x))/2', 'a ≤ b(x)/2'),
                            ('(a, b(x))/2', 'a, b(x)/2')]:
            self.assertFalse(heldout_score.found(left, right, False), left)

    def test_relaxed_rules_are_counted(self):
        heldout_score.MIXED_MATCHES.clear()
        self.assertTrue(heldout_score.found('((p(X)(1-D))/(1-p))/E', '(p(X)(1-D)/(1-p))/E', False))
        self.assertTrue(heldout_score.found('(a)(b)·c', '(a)(b)c', False))
        self.assertTrue(heldout_score.found('m^nev_g', 'm_g^nev', False))
        self.assertEqual(len(heldout_score.MIXED_MATCHES), 3)
        heldout_score.MIXED_MATCHES.clear()

    def test_raised_label_before_lowered_label(self):
        self.assertEqual(heldout_score.normalise('m^nev_g,t(X)'), heldout_score.normalise('m_{g,t}^{nev}(X)'))

    def test_numerator_brackets_round_a_product(self):
        self.assertEqual(heldout_score.normalise('((p(X)(1-D)(1-G))/(1-p))/E'), heldout_score.normalise('(p(X)(1-D)(1-G)/(1-p))/E'))
        self.assertNotEqual(heldout_score.normalise('(a+b)/c'), heldout_score.normalise('a+b/c'))
        self.assertNotEqual(heldout_score.normalise('f(x)/y'), heldout_score.normalise('fx/y'))


if __name__ == '__main__':
    unittest.main()
