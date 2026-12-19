"""Scripts inside scripts (e to the s u sub i), a sub and a sup on one base, sums with limits inside a fraction side,
and accents in running formulas; each with look-alikes that must stay as they are. Constructed pages."""
from pathlib import Path
import sys

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure  # noqa: E402

SIZE = 13
FONT = pymupdf.Font('cjk')


def width(value, size=SIZE):
    return pymupdf.get_text_length(value, fontname='tiro', fontsize=size)


def text(page, x, y, value, size=SIZE):
    page.insert_text((x, y), value, fontsize=size, fontname='tiro')
    return x + width(value, size)


def sign(page, x, y, value, size=SIZE):
    page.insert_text((x, y), value, fontsize=size, fontname='symbolf')
    return x + FONT.text_length(value, fontsize=size)


def new_page():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_font(fontname='symbolf', fontbuffer=FONT.buffer)
    return page


def bar(page, x0, x1, y):
    page.draw_line((x0, y), (x1, y), width=.6)


def lines(page):
    return structure.superscript_lines(page)


def fractions(page):
    return structure.strict_fractions(page)


# 1. A script inside a script, in a fraction side and in running text.
page = new_page()
end = text(page, 100, 150, 'e')
end = text(page, end, 146, 'su', 9)
text(page, end, 148, 'i', 6.5)
text(page, 100 + (end + 6.5 - 100) / 2 - 3, 175, 'y')
bar(page, 98, end + 6.5 + 2, 159)
got = fractions(page)
assert got == [('e<sup>su<sub>i</sub></sup>', 'y')], got

page = new_page()
end = text(page, 72, 150, 'p = e')
end = text(page, end, 146, 'su', 9)
text(page, end, 148, 'i', 6.5)
got = lines(page)
assert got == ['p = e<sup>su<sub>i</sub></sup>'], got

# Look-alike: a raised run that goes on at one level stays one run.
page = new_page()
end = text(page, 72, 150, 'p = e')
text(page, end, 146, 'su2', 9)
got = lines(page)
assert got == ['p = e<sup>su2</sup>'], got

# 2. A sum with its limit under it inside the bottom of a fraction.
page = new_page()
text(page, 107, 150, 'a')
bar(page, 98, 126, 155)
end = sign(page, 100, 172, '∑')
text(page, 103, 182, 'j', 9)
text(page, end + 2, 172, 'e')
got = fractions(page)
assert got == [('a', '∑<sub>j</sub> e')], got

# Look-alike: a sum sign with no character after it is left as it was (the fraction is not listed).
page = new_page()
text(page, 100, 150, 'a')
bar(page, 98, 116, 155)
sign(page, 100, 172, '∑')
text(page, 103, 182, 'j', 9)
assert fractions(page) == [], fractions(page)

# Look-alike: small text under the sum that is not centred on it is not a limit.
page = new_page()
text(page, 115, 150, 'a')
bar(page, 98, 138, 155)
end = sign(page, 100, 172, '∑')
text(page, end + 2, 172, 'e')
text(page, end + 14, 182, 'j', 9)
assert fractions(page) == [], fractions(page)

# 3. A power and a subscript on one base, the subscript set as its own line that starts under the power.
page = new_page()
end = text(page, 72, 150, 'y = x')
text(page, end, 145, '2', 9)
end2 = text(page, end, 154, 't-1', 9)
text(page, end2 + 3, 150, '+ b')
got = lines(page)
assert got and got[0].replace(' ', '') == 'y=x<sub>t-1</sub><sup>2</sup>+b', got

# Look-alike: a caption line under the end of a line, with a raised mark, is not a subscript.
page = new_page()
end = text(page, 72, 150, 'the result is cited')
text(page, end, 145, '2', 9)
text(page, end, 168, 'see note', 9)
got = lines(page)
assert all('<sub>' not in line for line in got), got

# 4. A bar over a letter in running text is joined to it.
page = new_page()
page.insert_text((100, 150), '¯', fontsize=SIZE, fontname='helv')  # TeX sets the mark in another font, so it is a span of its own
end = text(page, 101, 150, 'a')
text(page, end, 152, 't', 9)
got = lines(page)
assert got and got[0].startswith('ā<sub>t</sub>'), got
spans = [s['text'] for l in structure.joined_lines(page) for s in l]
assert spans[0] == 'ā', spans
# Look-alike: a macron far from the letter stays where it is.
page = new_page()
page.insert_text((100, 150), '¯', fontsize=SIZE, fontname='helv')
text(page, 200, 150, 'a')
assert [s['text'] for l in structure.joined_lines(page) for s in l] == ['¯', 'a']

# Look-alike: a small inline fraction (1 over m, no bar) after a dot is no power with a subscript.
for up, down in ((145, 155), (144, 154)):
    page = new_page()
    end = text(page, 100, 150, 'dB \u00b7 ')
    text(page, end + 1, up, '1', 9)
    text(page, end + 1, down, 'm', 9)
    got = lines(page)
    assert got and '<sub>' not in got[0] and got[0].endswith('<sup>1</sup>'), got

# A small raised digit above a fraction's top number (a power of the next formula) is no column sum.
page = new_page()
text(page, 100, 150, 'a')
text(page, 100, 170, 'b')
bar(page, 96, 112, 159)
text(page, 100, 138, '2', 8)
got = fractions(page)
assert got == [('a', 'b')], got

print('Script stack checks passed.')
