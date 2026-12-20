"""A fraction standing in a script (e^{−π/4|τ|}, D^{−1/2}) is one character of that script (equation_layout.read, group, unsure).
The characters are built here, not read from a page."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equation_layout  # noqa: E402
from equation_layout import Ch  # noqa: E402


def ch(x, base, size, text, font='CMMI10'):
    c = Ch(x, x + .55 * size, base - .7 * size, base + .2 * size, base, size, text)
    c.font = font
    return c


def line(chars, bars):
    pool = equation_layout.read(chars, bars, 10)
    return equation_layout.group(pool, 10)[1]


class ScriptFractionChecks(unittest.TestCase):
    def test_fraction_after_a_minus_in_an_exponent(self):
        # e with a raised "−", then π over 4 on a bar, then |τ| raised on the same line
        chars = [ch(0, 100, 10, 'e'), ch(6, 96, 7, '−', 'CMSY7'), ch(13, 93, 5, 'π'), ch(13, 101, 5, '4', 'CMR5'),
                 ch(18, 96, 7, '|', 'CMSY7'), ch(20, 96, 7, 'τ'), ch(25, 96, 7, '|', 'CMSY7')]
        bars = [(12.5, 17.5, 97.0)]
        self.assertEqual(line(chars, bars), 'e^{−π/4|τ|}')

    def test_braced_scripts_end_the_word_before_them(self):
        ok = equation_layout.unsure('θ(I_N+D^{−1/2}AD^{−1/2})x', [], [], 10, 0, 0, 100)
        self.assertFalse(ok)


if __name__ == '__main__':
    unittest.main()
