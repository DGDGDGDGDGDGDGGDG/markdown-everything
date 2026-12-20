"""Tall brackets and nested fractions in displayed equations (equation_layout.py).

The probe page is own content set by LaTeX (tests/data/tall_bracket_probe.tex): a square bracket round a fraction, a tall
round bracket round a fraction of fractions, and big round brackets inside the sides of a fraction."""
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equation_layout  # noqa: E402
import pdfengine  # noqa: E402

PROBE = Path(__file__).resolve().parent / 'data' / 'tall_bracket_probe.pdf'


def squash(text):
    return re.sub(r'[\s{}]', '', text)


class TallBracketChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = [squash(line) for line in equation_layout.equation_text(pdfengine.open(str(PROBE))[0])]

    def test_square_bracket_round_a_fraction(self):
        self.assertIn(squash('K=∑_{t=1}^T∫dxq(x)log[p(x_{t-1}|x_t)/q(x_t|x_{t-1})]-H_p').replace('-', '−'), self.lines)

    def test_tall_brackets_round_nested_fractions(self):
        self.assertIn(squash('A=E[(G/E[G]−(p(X)C/(1−p(X)))/E[p(X)C/(1−p(X))])(Y−Z)]'), self.lines)

    def test_big_round_brackets_inside_fraction_sides(self):
        self.assertIn(squash('B=p(x_{t−1}|x_t)/q(x_t|x_{t−1})'), self.lines)


if __name__ == '__main__':
    unittest.main()
