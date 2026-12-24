"""A fraction at the end of a printed line, or wrapped onto a line of its own, keeps its top and bottom together.
Pages are constructed here; none is a held-out page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402


def text(page, words, x, y, size=11):
    page.insert_text((x, y), words, fontsize=size)
    return x + pymupdf.get_text_length(words, fontsize=size)


def fraction(page, top, bottom, x, y, after=''):
    """A small stacked fraction whose bar sits just above the middle of the line with baseline y."""
    width = max(pymupdf.get_text_length(t, fontsize=8) for t in (top, bottom))
    bar = y - 4
    for t, base in ((top, bar - 2.4), (bottom, bar + 7.2)):
        page.insert_text((x + (width - pymupdf.get_text_length(t, fontsize=8)) / 2, base), t, fontsize=8)
    page.draw_line((x, bar), (x + width, bar), width=.4)
    if after:
        page.insert_text((x + width, y), after, fontsize=11)
    return x + width


def read(page):
    return structure.page_text(page, [])[0]


# 1. Fractions at the ends of two closely set lines, one above the other.
page = pymupdf.open().new_page()
for y, top, bottom in ((80, 'x', 'y'), (96, '3', '8')):
    end = text(page, 'the value we study is ', 50, y)
    fraction(page, top, bottom, end, y)
text(page, 'and the sentence then goes on.', 50, 114)
found = read(page)
assert '(x)/(y)' in found and '(3)/(8)' in found, found

# 2. A fraction wrapped onto a line of its own, with and without a comma after it.
for mark in ('', ','):
    page = pymupdf.open().new_page()
    text(page, 'this sentence runs to the end of its line and it', 50, 80)
    fraction(page, 'n+1', '2', 50, 100, mark)
    found = read(page)
    assert '(n+1)/(2)' + mark in found.replace(' ,', ','), found

print('line end fraction checks passed')
