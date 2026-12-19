"""The equation reader must write the right equation or nothing (equation_layout.py).

The pages are small fakes that hand the reader characters and drawn rules at chosen positions, so each check
reproduces one fault found in real papers: a norm bar read as a carriage return, a radical sign whose font gives
no width, a fourth root with its index inside the sign, rules at nearly equal heights merged into one, scripts of
the row above taken into a line, and lines mixed with running text."""
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equation_layout  # noqa: E402
import structure  # noqa: E402

SIZE = 10.0


class Point:
    def __init__(self, x, y):
        self.x, self.y = x, y


class Rect:
    width, height = 600.0, 800.0


class FakePage:
    """chars: (text, font, size, x0, x1, baseline). rules: (x0, x1, y)."""
    rect = Rect()

    def __init__(self, chars, rules=()):
        spans = []
        for text, font, size, x0, x1, base in chars:
            box = (x0, base - .8 * size, x1, base + .2 * size)
            spans.append({'font': font, 'size': size, 'text': text, 'bbox': box,
                          'chars': [{'c': text, 'bbox': box, 'origin': (x0, base)}]})
        self.lines = [{'dir': (1.0, 0.0), 'spans': [span]} for span in spans]
        self.rules = rules

    def get_text(self, kind='text', **kwargs):
        assert kind == 'rawdict'
        return {'blocks': [{'lines': self.lines}]}

    def get_drawings(self):
        return [{'color': (0, 0, 0), 'fill': None, 'items': [('l', Point(a, y), Point(b, y))]} for a, b, y in self.rules]


def row(text, x, base, font='CMR10', size=SIZE, advance=None):
    """One character per letter of text, starting at x."""
    advance = advance or .55 * size
    return [(c, font, size, x + i * advance, x + (i + 1) * advance, base) for i, c in enumerate(text) if c != ' ']


def anchor():
    """A fraction far from the rest: the reader looks only at pages that have a composite somewhere."""
    return row('u', 400, 500) + row('v', 400, 514), [(398, 408, 504)]


def lines(page):
    return [re.sub(r'[\s{}]', '', t) for t in equation_layout.equation_text(page)]


class EquationSafetyChecks(unittest.TestCase):
    def test_rules_at_nearly_equal_heights_stay_apart(self):
        page = FakePage([], rules=[(233.3, 258.5, 152.8), (195.4, 204.6, 153.1)])
        self.assertEqual(sorted(round(b[0]) for b in structure.drawn_bars(page)), [195, 233])

    def test_double_bar_of_the_large_symbol_font_is_a_norm(self):
        # a tall double bar arrives as two glyphs of code 0x0d (a carriage return) in the large-symbol font, one above the other
        chars = row('p=', 100, 100) + [('\r', 'CMEX9', 9, 110, 115, 98), ('\r', 'CMEX9', 9, 110, 115, 103)] + row('x', 116, 100) \
            + [('\r', 'CMEX9', 9, 122, 127, 98), ('\r', 'CMEX9', 9, 122, 127, 103), ('2', 'CMR6', 6, 128, 131, 95)] \
            + row('q', 118, 114)
        found = lines(FakePage(chars, rules=[(108, 132, 106)]))
        self.assertTrue(any('‖x‖' in t and t.count('‖') == 2 for t in found), found)

    def test_root_sign_without_a_width_still_starts_its_rule(self):
        # the sign is 4.6 wide in the file but the rule starts 5.4 after its left edge: it is the denominator's root
        chars = row('x=', 80, 100) + row('a', 106, 100) + [('√', 'CMSY10', SIZE, 100, 104.6, 114)] + row('bc', 111, 114)
        page = FakePage(chars, rules=[(100, 125, 103), (110.4, 125, 105.2)])
        found = lines(page)
        self.assertTrue(any('a/√(bc)' in t or 'a/√bc' in t for t in found), found)

    def test_fourth_root_keeps_its_index_inside_the_sign(self):
        chars = row('w=', 80, 100) + [('√', 'CMSY10', SIZE, 100, 109, 100), ('4', 'CMR6', 6, 102.5, 105.5, 100)] \
            + row('m+n', 109, 100) + row('q', 118, 114)
        page = FakePage(chars, rules=[(109, 124, 91.5)])
        found = lines(page)
        self.assertTrue(any('⁴√(m+n)' in t for t in found), found)

    def test_caption_set_smaller_than_the_page_is_not_an_equation(self):
        # "√s = 7 TeV and ..." in a figure caption (8 pt on a 10 pt page): the "d" of the word above was taken for the index
        # of the root, and the words after it were not seen as running text because they are smaller than the page's text
        body = row('abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz', 40, 300)
        caption = row('data', 65, 200, size=8) + [('√', 'CMSY10', 8, 65, 70, 204)] + row('s', 70.5, 210, size=8) \
            + row('=7', 76, 210, size=8, advance=4) + row('TeV', 90, 210, size=8) + row('and', 103, 210, size=8)
        page = FakePage(body + caption, rules=[(70, 74, 203.75)])
        for line in page.lines:  # the root sign's box is taller than its 8 pt letters, as in the real file
            for span in line['spans']:
                if span['text'] == '√':
                    span['bbox'] = span['chars'][0]['bbox'] = (65, 194, 70, 207)
        self.assertEqual(lines(page), [])

    def test_two_formulas_joined_by_and_are_both_written(self):
        self.assertEqual(equation_layout.joined_statements('a_t=(1-b)andθ_t=c'), 'a_t=(1-b) and θ_t=c')
        self.assertEqual(equation_layout.joined_statements('band=3'), 'band=3')
        self.assertEqual(equation_layout.joined_statements('x=1)orword'), 'x=1)orword')

    def test_comma_after_a_radicand_stays_outside_the_root(self):
        chars = row('w=', 80, 100) + [('√', 'CMSY10', SIZE, 100, 109, 100)] + row('q', 109, 100) + row(',', 114.4, 100, advance=3) \
            + row('q', 116, 114)
        page = FakePage(chars, rules=[(109, 114.5, 91.5)])
        found = lines(page)
        self.assertTrue(any('√q,' in t for t in found), found)

    def test_scripts_of_the_row_above_are_not_taken_into_the_line(self):
        extra, rule = anchor()
        chars = row('m', 100, 88) + row('t', 106, 91, size=7) + row('t←t+1', 100, 100) + extra
        found = lines(FakePage(chars, rules=rule))
        self.assertIn('t←t+1', found)

    def test_a_line_with_running_text_is_not_written(self):
        chars = row('a=', 100, 100) + row('b', 116, 94) + row('c', 116, 106) + row('and', 126, 100) + row('θ←1', 146, 100) \
            + row('t', 152, 102, size=7)
        found = lines(FakePage(chars, rules=[(114, 124, 97.5)]))
        self.assertFalse(any('and' in t for t in found), found)

    def test_stack_that_did_not_become_a_fraction_drops_the_line(self):
        # 'c' over 'G' with no rule between them: writing the line would lose them
        chars = row('M=', 100, 100) + row('c', 118, 94) + row('G', 118, 107) + row('=5', 130, 100) + row('u', 160, 94) \
            + row('v', 160, 106)
        found = lines(FakePage(chars, rules=[(158, 168, 97.5)]))
        self.assertFalse(any(t.startswith('M=') for t in found), found)

    def test_chart_axis_numbers_over_a_rule_are_not_a_fraction(self):
        # a row of tick values under the top edge of a chart frame, with values above it: no fraction
        chars = row('y=', 80, 100) + row('-201-264-101', 100, 94, advance=7) + row('01234', 100, 108, advance=7)
        found = lines(FakePage(chars, rules=[(98, 190, 99)]))
        self.assertFalse(any('/' in t for t in found), found)
        # a real fraction of two numbers is still written
        chars = row('y=', 80, 100) + row('1', 100, 94) + row('2', 100, 108)
        found = lines(FakePage(chars + anchor()[0], rules=[(98, 106, 99)] + anchor()[1]))
        self.assertTrue(any('y=1/2' in t for t in found), found)

    def test_fraction_sides_that_are_pieces_of_other_lines_are_refused(self):
        bad = equation_layout.bad_side
        for text in ('0 1 2 3 4 5 6 7 8', '-201-264-101', '10 20', 'N,_γ', '^{B}√(x+1)', 'a+b,'):
            self.assertTrue(bad(text), text)
        for text in ('1', '12', '-1', 'x+1', 'N', '√(Var[x]+ϵ)', 'a_i', '∂ℓ'):
            self.assertFalse(bad(text), text)

    def test_one_letter_scripts_do_not_hide_a_real_word(self):
        doubt = lambda text: equation_layout.unsure(text, [], [], SIZE, 0, 0, 100)
        self.assertFalse(doubt('e=v_aW_as_c+U_dh_j'))
        self.assertTrue(doubt('y=words_i+1'))
        self.assertTrue(doubt('y=ab+normalise_i'))
        self.assertTrue(doubt('x=1/2 and_i y=3'))

    def test_text_level_doubts(self):
        doubt = lambda text: equation_layout.unsure(text, [], [], SIZE, 0, 0, 100)
        self.assertTrue(doubt('x=1/2 and y=3'))
        self.assertTrue(doubt('x=\x01+1'))
        self.assertTrue(doubt('∂ℓ/∂y_i_m·γ'))
        self.assertTrue(doubt('∂ℓ/∂γ=∑_{mi=1}^m∂ℓ/∂y_i'))
        self.assertTrue(doubt('·x+(β−(orm_{γE}y)'))
        self.assertTrue(doubt('x_t−(1−a)/√b·f(x,t))+σ'))
        self.assertFalse(doubt('=E_x[log p(x)/(q(x)+r(x))]+E_y[log p'))
        self.assertFalse(doubt('∂ℓ/∂γ=∑_{i=1}^m∂ℓ/∂y_i·x̂_i'))
        self.assertFalse(doubt('x+1/255 ifx<1'))
        self.assertFalse(doubt('∫_0^∞e^{−x^2}dx=√π/2'))

    def test_tall_bracket_whose_box_only_touches_the_line_above_settles_to_its_own_line(self):
        Ch = equation_layout.Ch
        letters = [Ch(100 + 6 * i, 105 + 6 * i, 92, 102, 100, SIZE, 'x') for i in range(4)]  # the line above: most support
        below = Ch(126, 131, 106, 116, 114, SIZE, 'y')
        bracket = Ch(120, 125, 104, 122, 100, SIZE, '(')  # its middle (113) lies on the lower line
        bracket.floating = True
        chars = equation_layout.Chars(letters + [below, bracket])
        equation_layout.settle(chars, SIZE)
        self.assertEqual(bracket.base, 114)

    def test_unsafe_lines(self):
        unsafe = equation_layout.unsafe_line
        # replacement or unmapped glyph
        self.assertTrue(unsafe('θ=θ_0^\ufffd=−θ_1^\ufffd'))
        self.assertTrue(unsafe('x=\ue001+1'))
        self.assertFalse(unsafe('θ=θ_0^∗'))
        # ends on a relation or an operator
        self.assertTrue(unsafe('RdV≥'))
        self.assertTrue(unsafe('a+b+'))
        self.assertTrue(unsafe('δ(x)='))
        self.assertTrue(unsafe('x=y−'))
        self.assertFalse(unsafe('Z→e^+e^−'))
        self.assertFalse(unsafe('x=1,', inline=False))
        self.assertTrue(unsafe('x=1,', inline=True))
        # brackets that do not pair, from either side
        self.assertTrue(unsafe('n))=(bc ('))
        self.assertTrue(unsafe('y=f(x'))
        self.assertTrue(unsafe('y=x)'))
        self.assertFalse(unsafe('β∈[0,1)'))
        self.assertFalse(unsafe('y=f(x_{(i)})'))
        # leading fragments
        self.assertTrue(unsafe('√d_k'))
        self.assertTrue(unsafe('^{B}√(Var[x]+ϵ)'))
        self.assertTrue(unsafe('+b=c'))
        self.assertTrue(unsafe(')=c'))
        self.assertFalse(unsafe('=E_x[f(x)]+c'))  # a continuation line of a display
        self.assertTrue(unsafe('=E_x[f(x)]+c', inline=True))
        self.assertFalse(unsafe('x=√d_k'))
        # prose mixed into an inline run, and a run with no left or right side
        self.assertTrue(unsafe('R^n,c=1', inline=True))
        self.assertFalse(unsafe('β_1,β_2∈[0,1)', inline=True))
        self.assertTrue(unsafe('x_i=', inline=True))
        self.assertTrue(unsafe('a+b', inline=True))
        self.assertFalse(unsafe('x_i=a/b', inline=True))

    def test_replacement_character_in_a_line_writes_nothing(self):
        chars = row('p=', 80, 100) + [('\ufffd', 'CMMI10', SIZE, 92, 97, 100)] + row('q', 98, 100) \
            + row('u', 120, 100) + row('v', 120, 114)
        self.assertEqual([t for t in lines(FakePage(chars, rules=[(118, 128, 104)])) if '\ufffd' in t], [])


if __name__ == '__main__':
    unittest.main()
