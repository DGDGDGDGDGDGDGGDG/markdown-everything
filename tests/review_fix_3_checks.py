"""Faults found in review of the glyph-outline, script-fraction and chain-prefix changes of equation_layout."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equation_layout as el  # noqa: E402

SIZE = 10.0


def line_of(text):
    return [el.Ch(i * 6, i * 6 + 5, 0, 10, 8, SIZE, c) for i, c in enumerate(text)]


def prefix(text):
    line = line_of(text)
    return el.sound_prefix(line, line, SIZE, 8, 0)


class WordGuard(unittest.TestCase):
    def unsure(self, text):
        return el.unsure(text, [], [], SIZE, 0, 0, 1)

    def test_word_fragments_around_a_script_are_refused(self):
        for text in ('th^{e}ory=1', 'al_{g}or=2', 'Wx_{i}yz=3'):
            self.assertTrue(self.unsure(text), text)

    def test_variables_around_a_script_stay_allowed(self):
        for text in ('D^{−1/2}AD^{−1/2}=1', 'e^{−x}dx=1', 'x_{i}y_{j}=2'):
            self.assertFalse(self.unsure(text), text)


class ChainPrefix(unittest.TestCase):
    def test_no_dangling_piece_of_a_condition(self):
        self.assertIsNone(prefix('f(x)=y+z,x≠0'))
        self.assertIsNone(prefix('a=b+c,i∈S'))

    def test_limit_arrow_is_not_a_cut(self):
        self.assertIsNone(prefix('E=mc+1→0'))

    def test_a_complete_chain_link_is_still_kept(self):
        self.assertEqual(prefix('xy=ab+cd=12+34'), 'xy=ab+cd')

    def test_dangling(self):
        self.assertTrue(el.dangling('f(x)=1/x,x'))
        self.assertFalse(el.dangling('f(a,b)=g(a,b)'))
        self.assertFalse(el.dangling('x=1,y=2'))


if __name__ == '__main__':
    unittest.main()
