"""Formulas set inside running text (equation_layout.math_runs), the slash font fix and the scorer's variant spellings.
Pages are built here from standard fonts: italic letters stand for variables, a drawn bar for a fraction."""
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


def words(page, x, y, parts):
    """parts: (text, italic) pairs written one after the other on a baseline."""
    for text, italic in parts:
        page.insert_text((x, y), text, fontsize=11, fontname='Helvetica-Oblique' if italic else 'helv')
        x += pymupdf.get_text_length(text, fontname='Helvetica-Oblique' if italic else 'helv', fontsize=11)
    return x


class InlineEquationChecks(unittest.TestCase):
    def lines(self, draw):
        return [squash(t) for t in equation_layout.equation_text(page_of(draw))]

    def test_fraction_inside_a_sentence_keeps_what_stands_before_it(self):
        def draw(page):
            x = words(page, 20, 60, [('Let the ratio be ', False), ('r', True), (' = ', False)])
            page.insert_text((x + 2, 56), 'a', fontsize=7.5, fontname='Helvetica-Oblique')
            page.insert_text((x + 2, 66), 'b', fontsize=7.5, fontname='Helvetica-Oblique')
            page.draw_line((x, 58.5), (x + 11, 58.5), width=.5)
            words(page, x + 16, 60, [(', so the rest follows.', False)])
        self.assertIn('r=a/b', self.lines(draw))

    def test_relation_between_variables_in_a_sentence(self):
        def draw(page):
            x = words(page, 20, 60, [('where ', False), ('S', True), (' = ', False), ('R', True)])
            page.insert_text((x + .5, 55), 'H', fontsize=7.5, fontname='Helvetica-Oblique')
            words(page, x + 8, 60, [(' and the rest of it', False)])
        self.assertIn('S=R^H', self.lines(draw))

    def test_plain_sentence_gives_nothing(self):
        def draw(page):
            words(page, 20, 60, [('The value was 5 = five in the older table and ', False), ('Nature', True), (' agrees.', False)])
        self.assertEqual(self.lines(draw), [])

    def test_a_sentence_never_starts_a_formula_with_a_relation(self):
        def draw(page):
            words(page, 20, 60, [('so ', False), ('x', True), (' = 3 and ', False), ('y', True), (' > ', False)])
        self.assertTrue(all(not re.match(r'[=<>]', t) for t in self.lines(draw)))

    def test_slash_font_name(self):
        self.assertTrue(pdfengine.SLASH_FONT.match('AdvTTd0b5fdba.I'))
        self.assertTrue(pdfengine.SLASH_FONT.match('ABCDEF+AdvTTd0b5fdba.I'))
        self.assertFalse(pdfengine.SLASH_FONT.match('AdvP4C4E74'))
        self.assertFalse(pdfengine.SLASH_FONT.match('AdvTTd0b5fdba'))


class ScorerSpellingChecks(unittest.TestCase):
    def same(self, a, b):
        self.assertEqual(heldout_score.normalise(a), heldout_score.normalise(b))

    def test_prime_before_or_inside_the_raised_script(self):
        self.same("v'_{w_O}^\u22a4", 'v_{w_O}^{\u2032\u22a4}')

    def test_raised_before_lowered(self):
        self.same('D_G^{\u2217}(x)', 'D*_G(x)')

    def test_increment_sign_and_single_term_brackets(self):
        self.same('|\u2206_t|\u2264\u03b1', '|\u0394_t|\u2264\u03b1')
        self.same('(1)/(\u221ad_k)', '1/\u221ad_k')

    def test_different_formulas_stay_different(self):
        self.assertNotEqual(heldout_score.normalise('a/(a+b)'), heldout_score.normalise('a/a+b'))
        self.assertNotEqual(heldout_score.normalise('x_a^b'), heldout_score.normalise('x_b^a'))

    def test_brackets_that_change_the_formula_are_kept(self):
        different = lambda a, b: self.assertNotEqual(heldout_score.normalise(a), heldout_score.normalise(b), (a, b))
        different('(a/b)^2', 'a/b^2')
        different('f(x/y)', 'fx/y')
        different('(1/2)x', '1/2x')
        different('f(x)/y', 'fx/y')
        different('a/(b)^2', 'a/b^2')
        self.same('(J/2)', 'J/2')
        self.same('(a)/(b)', 'a/b')

    def test_a_lost_subscript_does_not_match(self):
        self.assertNotEqual(heldout_score.normalise('x_i'), heldout_score.normalise('xi'))
        self.assertNotEqual(heldout_score.normalise('W_{as}'), heldout_score.normalise('Was'))
        self.same('x_{i}', 'x_i')

    def test_covariance_sign_is_not_the_sum_sign(self):
        self.assertNotEqual(heldout_score.normalise('Σ'), heldout_score.normalise('∑'))
        self.assertNotEqual(heldout_score.normalise('Σ_k'), heldout_score.normalise('∑_k'))
        self.same('Σ_{i=1}^n x_i', '∑_{i=1}^n x_i')
        self.same('x²', 'x^2')
        self.same('A^⊤', 'A^T')


if __name__ == '__main__':
    unittest.main()
