"""A displayed line whose tail cannot be trusted is cut at the last relation sign before it (equation_layout.sound_prefix).
The characters are built here, not read from a page."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equation_layout  # noqa: E402
from equation_layout import Ch  # noqa: E402


def row(text):
    """Characters of main size, five points apart, on one baseline."""
    chars = []
    for k, t in enumerate(text):
        c = Ch(5 * k, 5 * k + 4, 0, 10, 8, 10, t)
        c.font = 'CMMI10'
        chars.append(c)
    return chars


class LinePrefixChecks(unittest.TestCase):
    def prefix(self, text):
        line = row(text)
        return equation_layout.sound_prefix(line, line, 10, 8, 0)

    def test_tail_with_a_bad_glyph_is_cut_at_the_last_relation(self):
        self.assertEqual(self.prefix('M=ab+c=d\x01'), 'M=ab+c')

    def test_the_cut_is_at_the_last_relation_of_a_chain(self):
        self.assertEqual(self.prefix('xy=ab=cd=e\x01'), 'xy=ab=cd')

    def test_no_second_relation_gives_nothing(self):
        self.assertIsNone(self.prefix('M=abc\x01'))

    def test_a_prefix_that_is_itself_broken_gives_nothing(self):
        self.assertIsNone(self.prefix('M=a\x01b=c'))

    def test_a_prefix_too_short_to_be_a_statement_gives_nothing(self):
        self.assertIsNone(self.prefix('a=b=c'))


if __name__ == '__main__':
    unittest.main()
