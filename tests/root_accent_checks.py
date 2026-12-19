"""Fractions with a root sign in a side, with an accent over a letter, and look-alikes that must stay as they are.
Constructed pages; the root sign comes from a fallback font that has it."""
from pathlib import Path
import sys

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure  # noqa: E402

SIZE = 13


def width(value, size=SIZE):
    return pymupdf.get_text_length(value, fontname='tiro', fontsize=size)


def text(page, x, y, value, size=SIZE):
    page.insert_text((x, y), value, fontsize=size, fontname='tiro')
    return x + width(value, size)


def line(page, x0, y0, x1, y1):
    page.draw_line((x0, y0), (x1, y1), width=.6)


ROOT_FONT = pymupdf.Font('cjk')


def root_width():
    return ROOT_FONT.text_length('√', fontsize=SIZE)


def new_page():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname='rootf', fontbuffer=pymupdf.Font('cjk').buffer)
    return page


def root_over(page, x, bar_y, radicand, vinculum=True):
    """A root sign drawn across the line at bar_y (TeX sets its tall sign that way) with its radicand below."""
    page.insert_text((x, bar_y + 5), '√', fontsize=SIZE, fontname='rootf')
    start = x + root_width()
    end = text(page, start, bar_y + 14, radicand)
    if vinculum:
        line(page, start, bar_y + 2.2, end, bar_y + 2.2)
    return start, end


def fraction_with_root(top, radicand, vinculum=True):
    page = new_page()
    text(page, 72, 150, 'z =')
    left = 72 + width('z = ')
    root_x = left
    right = left + root_width() + width(radicand) + 2
    text(page, (left + right) / 2 - width(top) / 2, 143, top)
    line(page, left, 150, right, 150)
    root_over(page, root_x, 150, radicand, vinculum)
    return page


def fractions(page):
    return structure.strict_fractions(page)


# 1. A single character under a root sign, and a group.
got = fractions(fraction_with_root('1', 'x'))
assert got == [('1', '√x')], got
got = fractions(fraction_with_root('b', '1-a'))
assert got == [('b', '√(1-a)')], got
# A root with no bar over its radicand (not the shape TeX draws) is still read as a root, without a group.
got = fractions(fraction_with_root('1', 'x', vinculum=False))
assert got == [('1', '√x')], got

# 2. Look-alikes: the root's own bar is never a fraction bar, and a lone root sign over a line of words is not one.
page = new_page()
text(page, 72, 150, 'z =')
root_over(page, 100, 150, 'x+1')
assert fractions(page) == [], fractions(page)
page = new_page()
text(page, 72, 143, 'The square root of the sum is taken first.')
root_over(page, 72, 150, 'x+1')
assert fractions(page) == [], fractions(page)
# Words with an ordinary rule between them stay what they were.
page = new_page()
text(page, 100, 143, 'x')
line(page, 90, 150, 120, 150)
text(page, 100, 163, 'y')
assert fractions(page) == [('x', 'y')], fractions(page)


# 3. An accent TeX draws as its own character over a letter is joined to it.
def bar_over(page, x, y, letter):
    text(page, x, y, letter)
    page.insert_text((x + 1, y), '¯', fontsize=SIZE, fontname='tiro')


page = new_page()
text(page, 72, 150, 'q =')
bar_over(page, 140, 143, 'a')
line(page, 130, 150, 160, 150)
text(page, 140, 163, 'b')
got = fractions(page)
assert got == [('ā', 'b')], got

# An accent mark with no letter under it is not joined to anything.
page = new_page()
page.insert_text((100, 100), '¯', fontsize=SIZE, fontname='tiro')
text(page, 200, 100, 'a')
chars = structure.fraction_chars(page)
assert [c[4] for c in chars] == ['¯', 'a'], chars
# A mark over a letter on another line stays apart too.
page = new_page()
page.insert_text((100, 100), '¯', fontsize=SIZE, fontname='tiro')
text(page, 100, 140, 'a')
assert [c[4] for c in structure.fraction_chars(page)] == ['¯', 'a']

print('Root and accent checks passed.')
