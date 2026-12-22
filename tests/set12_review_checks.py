"""Faults found in review: an apostrophe typed as an acute sign, escaped accents, running heads, contents page numbers."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import headings  # noqa: E402
import textlayer  # noqa: E402


def trace(text, over):
    """A text trace of one line; the letter at index `over` starts under the sign before it."""
    return [{'chars': [(ord(c), 0, 0, (i * 5 - (3 if i == over else 0), 0, i * 5 + 5, 10)) for i, c in enumerate(text)]}]


assert textlayer.overlaid_accents(trace('Lord\u00b4s', 5), ['Lord\u00b4s']) == {}
assert textlayer.overlaid_accents(trace('\u00b4sroda', 1), ['\u00b4sroda']) == {'\u00b4sroda': '\u015broda'}
assert textlayer.composed('| \\`a |', {'`a': '\u00e0'}) == '| \u00e0 |'

# a running head that starts with a number is no section; a numbered heading in the body is
body = [('Some running text of the page that sets the body size.', 10, False, .5, 1, False)]
pages = [[('40 CFR Ch. I Edition', 12, True, .06, 0, False), (f'{n} Results part', 12, True, .3, 2, False), *body]
         for n in range(1, 6)]
assert [title for _, title, _ in headings.outline(pages)] == [f'{n} Results part' for n in range(1, 6)]

# the page number of a contents entry stays off the heading
lines = [('9 Societal influences', 10, True, .3, 4, False), ('82', 10, True, .3, 4, False)]
assert headings._unwrapped(lines)[0][0] == '9 Societal influences'
print('set 12 review checks passed')
