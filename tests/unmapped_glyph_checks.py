"""Glyphs that PDFium cannot name are read from the font, and the equation reader keeps four faults out of its lines.

tests/data/unmapped_glyphs.pdf holds subsetted TeX fonts whose glyphs were renumbered by the PDF writer (the star,
the primes and the tall brackets have no character map). The page fakes below put characters at chosen places."""
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import equation_layout  # noqa: E402
import glyphcodes  # noqa: E402
import pdfengine  # noqa: E402
from equation_safety_checks import FakePage, row  # noqa: E402

PDF = Path(__file__).resolve().parent / 'data' / 'unmapped_glyphs.pdf'


def lines(page):
    return [re.sub(r'[\s{}]', '', t) for t in equation_layout.equation_text(page)]


def fraction_anchor():
    """The reader looks only at pages that have a composite somewhere."""
    return row('u', 400, 500) + row('v', 400, 514), [(398, 408, 504)]


class UnmappedGlyphChecks(unittest.TestCase):
    def test_glyphs_without_a_character_map_are_named_from_the_font(self):
        page = pdfengine.open(str(PDF))[0]
        letters = [c['c'] for block in page.get_text('rawdict')['blocks'] for line in block['lines']
                   for span in line['spans'] for c in span['chars']]
        self.assertNotIn('\ufffd', letters)
        self.assertEqual(letters[:4], ['θ', '⋆', '′', '≈'])
        # the two tall brackets keep the codes of TeX's large-symbol font, which the converter reads as brackets
        self.assertEqual(letters[-2:], ['\x10', '\x11'])

    def test_glyph_names(self):
        self.assertEqual(glyphcodes.glyph_char('star', False), '⋆')
        self.assertEqual(glyphcodes.glyph_char('latticetop', False), '⊤')
        self.assertEqual(glyphcodes.glyph_char('prime', False), '′')
        self.assertEqual(glyphcodes.glyph_char('summationtext', True), chr(0x50))
        self.assertEqual(glyphcodes.glyph_char('nosuchglyph', False), '')
        # TeX's large-symbol font spells its angle brackets 'angbracket...'
        self.assertIn('angbracketleftbig', glyphcodes.CMEX_CODE)
        self.assertNotIn('anglebracketleftbig', glyphcodes.CMEX_CODE)

    def test_script_between_two_letters_does_not_make_a_line_prose(self):
        # e = v_a W_a s_c + U_d h_j, : three letter pairs each with a script in the gap, no word in it; the comma ends a display line, never a run in a sentence
        mid, low = 300, 302.5
        chars = row('e', 100, mid, 'CMMI10') + row('=', 108, mid, 'CMR10') + row('v', 118, mid, 'CMMI10') \
            + row('a', 124, low, 'CMMI7', 7) + row('W', 131, mid, 'CMMI10') + row('a', 138, low, 'CMMI7', 7) \
            + row('s', 146, mid, 'CMMI10') + row('c', 151, low, 'CMMI7', 7) + row('+', 158, mid, 'CMR10') \
            + row('U', 168, mid, 'CMMI10') + row('d', 175, low, 'CMMI7', 7) + row('h', 183, mid, 'CMMI10') + row('j', 189, low, 'CMMI7', 7) \
            + row(',', 195, mid, 'CMR10', advance=3)
        extra, rules = fraction_anchor()
        found = lines(FakePage(chars + extra, rules))
        self.assertTrue(any('e=v_aW_as_c+U_dh_j,' in t for t in found), found)

    def test_tilde_belongs_to_the_big_letter_not_to_its_subscript(self):
        # t~_i = u: the tilde stands over the right of the t and above the small i
        chars = row('t', 100, 300, 'CMMI10') + row('i', 105, 302.5, 'CMMI7', 7) + [('˜', 'CMR10', 10, 106, 111, 291)] \
            + row('=u', 112, 300, 'CMMI10')
        extra, rules = fraction_anchor()
        found = lines(FakePage(chars + extra, rules))
        self.assertTrue(any(t.startswith('t̃_i=') for t in found), found)

    def test_prime_after_a_subscript_belongs_to_the_subscript(self):
        chars = row('g', 100, 300, 'CMMI10') + row('θ', 105.5, 302.5, 'CMMI7', 7) + [('′', 'CMSY5', 5, 109.5, 111.5, 299)] \
            + row('=x', 116, 300, 'CMMI10')
        extra, rules = fraction_anchor()
        found = equation_layout.equation_text(FakePage(chars + extra, rules))
        self.assertTrue(any(t.startswith('g_{θ^′}=') for t in found), found)  # not g_θ^′, a prime on the g

    def test_letters_of_the_text_line_above_are_not_the_top_of_a_small_fraction(self):
        # y = x^(1/2): the exponent's 1 sits under the "o" of the line above, which must stay out of the fraction
        chars = row('y=x', 100, 300, 'CMMI10') + row('1', 118.5, 296, 'CMR5', 5) + row('2', 118.5, 303.5, 'CMR5', 5) \
            + row('o', 117.5, 290.5, 'CMR10') + row('+z', 126, 300, 'CMMI10')
        extra, rules = fraction_anchor()
        found = lines(FakePage(chars + extra, rules + [(118.5, 122, 298.2)]))
        self.assertTrue(any('x1/2' in t for t in found) and not any('o' in t for t in found), found)


if __name__ == '__main__':
    unittest.main()
