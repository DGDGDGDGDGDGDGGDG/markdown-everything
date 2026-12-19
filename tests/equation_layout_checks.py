"""Displayed equations read as whole lines (equation_layout.py). The probe page is own content set by LaTeX
(tests/data/equation_layout_probe.tex): roots, nested fractions, sums, products, integrals and limits with limits,
accents and scripts of scripts, all on one page."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pymupdf  # noqa: E402
import equation_layout  # noqa: E402
import engine_pages  # noqa: E402
import pdf_pipeline  # noqa: E402
import pdfengine  # noqa: E402

DATA = Path(__file__).resolve().parent / 'data'
PROBE = DATA / 'equation_layout_probe.pdf'


def squash(text):
    return re.sub(r'[\s{}]', '', text)


class EquationLayoutChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = [squash(line) for line in equation_layout.equation_text(pdfengine.open(str(PROBE))[0])]

    def has(self, expected):
        self.assertIn(squash(expected), self.lines)

    def test_fraction_of_functions_of_scripted_letters(self):
        self.has('r_t(θ)=π_θ(a_t|s_t)/π_{θ_{old}}(a_t|s_t)')

    def test_fraction_with_roots_and_a_bar_over_a_letter(self):
        self.has('µ_t=1/√α_t(x_t−β_t/√(1−ᾱ_t)ϵ)')

    def test_integral_with_limits_beside_the_sign_and_a_fraction_with_a_root(self):
        self.has('∫_0^∞e^{−x^2}dx=√π/2')

    def test_product_with_limits_over_and_under_the_sign(self):
        self.has('∏_{t=1}^Tq(x_t|x_{t−1})')

    def test_sum_between_two_fractions(self):
        self.has('∂L/∂x_i=∑_{j=1}^m∂L/∂y_j∂y_j/∂x_i')

    def test_sum_with_limits_inside_a_fraction_bottom(self):
        self.has('p(w_O|w_I)=exp(v_{w_O}^{′⊤}v_{w_I})/∑_{w=1}^Wexp(v_w^{′⊤}v_{w_I})')

    def test_fraction_nested_in_both_sides_of_a_fraction(self):
        self.has('(a+1/b)/(c−d/e)')

    def test_limits_under_min_and_max_words(self):
        self.assertTrue(any(line.startswith(squash('min_Gmax_DV(D,G)=E_{x∼p_{data}(x)}')) for line in self.lines))

    def test_scripts_of_scripts_and_a_hat(self):
        self.has('Â_t=δ_t+(γλ)δ_{t+1}+···+(γλ)^{T−t+1}δ_{T−1}')

    def test_every_line_is_its_own_equation(self):
        self.assertEqual(len(self.lines), 11)

    def test_a_page_with_no_equations_gives_nothing(self):
        other = next(p for p in sorted(DATA.glob('*.pdf')) if p.name not in {'equation_layout_probe.pdf', 'formula_layout_probe.pdf'})
        for page in pdfengine.open(str(other)):
            for line in equation_layout.equation_text(page):
                self.assertNotRegex(line, r'[A-Za-z]{9,}')

    def test_the_conversion_lists_the_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf_pipeline.extract_pdf(PROBE, Path(tmp))
            text = (Path(tmp) / 'extracted.md').read_text(encoding='utf-8')
        self.assertIn('Displayed equations read as whole lines', text)
        self.assertIn(squash('∏_{t=1}^Tq(x_t|x_{t−1})'), squash(text))

    def built(self, top, bottom):
        doc = pymupdf.open()
        page = doc.new_page(width=300, height=200)
        page.insert_text((100, 90), top, fontsize=11)
        page.draw_line((96, 94), (96 + 6.2 * len(max(top, bottom, key=len)), 94), width=.6)
        page.insert_text((100, 106), bottom, fontsize=11)
        page.insert_text((60, 99), 'y =', fontsize=11)
        return engine_pages.engine(page)

    def test_a_drawn_fraction_of_letters_is_one_line(self):
        self.assertEqual([squash(l) for l in equation_layout.equation_text(self.built('ab', 'cd'))], ['y=ab/cd'])

    def test_a_rule_between_words_is_not_a_fraction(self):
        # a citation or chart label over a rule, with another line under it
        self.assertEqual(equation_layout.equation_text(self.built('Mauro1995 Summary', 'Guiso Sapienza')), [])


if __name__ == '__main__':
    unittest.main()
