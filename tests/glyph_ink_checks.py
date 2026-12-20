"""Big signs of TeX's large-symbol font keep the height of their own outline (pdfengine char 'ink', equation_layout.page_chars).

The font's box for these glyphs is a line of text high and hangs from the baseline, so a tall bracket or a root sign
looked seven points high on the page whatever it spans. The probes are own content set by LaTeX."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equation_layout  # noqa: E402
import pdfengine  # noqa: E402

DATA = Path(__file__).resolve().parent / 'data'


class GlyphInkChecks(unittest.TestCase):
    def test_engine_gives_the_outline_box_of_a_glyph(self):
        page = pdfengine.open(str(DATA / 'formula_layout_probe.pdf'))[0]
        chars = [c for b in page.get_text('rawdict')['blocks'] for l in b['lines'] for s in l['spans']
                 if s['font'].upper().startswith('CMEX') for c in s['chars'] if c['c'] == '(']
        self.assertTrue(chars)
        box, ink = chars[0]['bbox'], chars[0]['ink']
        self.assertLess(box[3] - box[1], 8)
        self.assertGreater(ink[3] - ink[1], 25)

    def test_big_brace_is_as_tall_as_its_outline(self):
        page = pdfengine.open(str(DATA / 'formula_layout_probe.pdf'))[0]
        tall = [c for c in equation_layout.page_chars(page) if c.text == '{' and c.floating]
        self.assertTrue(tall)
        self.assertGreater(max(c.bottom - c.top for c in tall), 25)

    def test_sum_sign_sits_on_the_math_axis_of_its_outline(self):
        page = pdfengine.open(str(DATA / 'formula_layout_probe.pdf'))[0]
        sums = [c for c in equation_layout.page_chars(page) if c.text == '∑']
        self.assertTrue(sums)
        for c in sums:
            self.assertFalse(c.floating)
            self.assertGreater(c.bottom - c.top, 8)
            # TeX centres a large operator on the axis, a quarter of its size above the text baseline
            self.assertAlmostEqual(c.base - (c.top + c.bottom) / 2, .25 * c.size, delta=.3)


if __name__ == '__main__':
    unittest.main()
