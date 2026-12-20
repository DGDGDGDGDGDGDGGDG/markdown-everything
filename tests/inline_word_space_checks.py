"""Formulas in running text are cut at the page's own word space (equation_layout.word_space, math_runs).
The characters are built here, not read from a page: two variables of a math font with a gap between them."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equation_layout  # noqa: E402
from equation_layout import Ch  # noqa: E402


def letter(x, text, font='CMMI10'):
    c = Ch(x, x + 5, 0, 10, 8, 10, text)
    c.font = font
    return c


def runs(gap, space):
    left = [letter(0, 'a'), letter(5, '='), letter(10, 'b')]
    right = [letter(15 + gap, 'c'), letter(20 + gap, '='), letter(25 + gap, 'd')]
    return [''.join(c.text for c in run) for run in equation_layout.math_runs(left + right, 10, (), space)]


class WordSpaceChecks(unittest.TestCase):
    def test_two_formulas_a_word_space_apart_are_two_runs(self):
        self.assertEqual(runs(5.5, 2.5), ['a=b', 'c=d'])

    def test_unknown_word_space_keeps_the_old_reach(self):
        self.assertEqual(runs(5.5, None), ['a=b c=d'.replace(' ', '')])

    def test_a_gap_beside_a_sign_is_not_a_word_space(self):
        left = [letter(0, 'E'), letter(5, 'T'), letter(11.5, '>', 'CMSY10'), letter(18, '4'), letter(23, '0')]
        self.assertEqual([''.join(c.text for c in run) for run in equation_layout.math_runs(left, 10, (), 2.5)], ['ET>40'])

    def test_word_space_is_the_median_gap_of_text_letters(self):
        row = []
        x = 0
        for k in range(80):
            row.append(letter(x, 'a', 'Times'))
            x += 5 + (3 if k % 2 else .2)
        self.assertAlmostEqual(equation_layout.word_space(row, 10), 3, delta=.01)
        self.assertIsNone(equation_layout.word_space(row[:10], 10))


if __name__ == '__main__':
    unittest.main()
