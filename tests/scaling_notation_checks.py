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


class MixedNotationScorerChecks(unittest.TestCase):
    def test_flat_letters_in_a_fact_with_subscript_marks(self):
        self.assertTrue(heldout_score.found('A_t = Gg/E[Gg]', 'A_{t}=G_g/E[G_g]', False))

    def test_a_missing_subscript_mark_alone_still_fails(self):
        self.assertFalse(heldout_score.found('x_i = 3', 'y=3', False))

    def test_continued_line_without_its_left_side(self):
        self.assertTrue(heldout_score.found('K = ∫ f(x) dx', '=∫f(x)dx', False))
        self.assertFalse(heldout_score.found('K = ∫ f(x) dx', 'K=∫g(x)dx', False))

    def test_raised_label_before_lowered_label(self):
        self.assertEqual(heldout_score.normalise('m^nev_g,t(X)'), heldout_score.normalise('m_{g,t}^{nev}(X)'))

    def test_numerator_brackets_round_a_product(self):
        self.assertEqual(heldout_score.normalise('((p(X)(1-D)(1-G))/(1-p))/E'), heldout_score.normalise('(p(X)(1-D)(1-G)/(1-p))/E'))
        self.assertNotEqual(heldout_score.normalise('(a+b)/c'), heldout_score.normalise('a+b/c'))
        self.assertNotEqual(heldout_score.normalise('f(x)/y'), heldout_score.normalise('fx/y'))


if __name__ == '__main__':
    unittest.main()
