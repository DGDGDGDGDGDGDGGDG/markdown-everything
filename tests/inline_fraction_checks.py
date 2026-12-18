"""Inline fractions are written as plain 1/2, and an ampersand in a table cell stays an ampersand.
Look-alikes that must not change: real powers before a slash, text that holds a real entity, angle brackets.
Pages are constructed here; none is a held-out page."""
from html import escape
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402


def run(page, text, point, size=12):
    page.insert_text(point, text, fontsize=size)
    return pymupdf.Point(point[0] + pymupdf.get_text_length(text, fontsize=size), point[1])


page = pymupdf.open().new_page()
# 1. A small raised 1 standing alone before "/2" is the fraction 1/2; the page has nothing else raised.
point = run(page, 'The odds are ', (50, 80))
end = run(page, '1', (point.x, point.y - 4), 8)
run(page, '/2 of a win', (end.x, point.y))
assert structure.superscript_lines(page) == [], structure.superscript_lines(page)

# 2. The same fraction beside a real power on the same line: the power stays marked, the fraction is plain.
page = pymupdf.open().new_page()
point = run(page, 'x', (50, 80))
end = run(page, '2', (point.x, point.y - 4), 8)
point = run(page, ' = ', (end.x, point.y))
end = run(page, '3', (point.x, point.y - 4), 8)
run(page, '/4', (end.x, point.y))
assert structure.superscript_lines(page) == ['x<sup>2</sup> = 3/4'], structure.superscript_lines(page)

# 3. Look-alikes: a power glued to a letter or a bracket before a slash stays a power.
page = pymupdf.open().new_page()
point = run(page, 'rate n', (50, 80))
end = run(page, '2', (point.x, point.y - 4), 8)
run(page, '/2', (end.x, point.y))
point = run(page, 'and (a+b)', (50, 120))
end = run(page, '3', (point.x, point.y - 4), 8)
run(page, '/6', (end.x, point.y))
found = structure.superscript_lines(page)
assert found == ['rate n<sup>2</sup>/2', 'and (a+b)<sup>3</sup>/6'], found

# 3b. More bases that carry a power: a bar, a prime (escaped to &#x27; by then), a factorial, a closing brace,
# an accented letter and a lone variable set off by a space. Each stays a power; a space after a digit or a word is a fraction.
page = pymupdf.open().new_page()
cases = [('|x|', 'a'), ("f'", 'b'), ('5!', 'c'), ('{y}', 'd'), ('\u00e9', 'e'), ('n ', 'f'), ('(a+b)', 'g')]
for row, (base, _) in enumerate(cases):
    point = run(page, 'term ' + base, (50, 60 + 40 * row))
    end = run(page, '2', (point.x, point.y - 4), 8)
    run(page, '/2', (end.x, point.y))
found = structure.superscript_lines(page)
expected = [f'term {escape(base)}<sup>2</sup>/2' for base, _ in cases]
assert found == expected, (found, expected)
page = pymupdf.open().new_page()
for row, base in enumerate(['mix 2 ', 'the odds are ']):
    point = run(page, base, (50, 60 + 40 * row))
    end = run(page, '1', (point.x, point.y - 4), 8)
    run(page, '/2', (end.x, point.y))
assert structure.superscript_lines(page) == [], structure.superscript_lines(page)

# Labels, marks and capitals set off by a space are followed by a fraction, not a power.
page = pymupdf.open().new_page()
labels = ['(a) ', 'Q1 (b) ', 'see [3] ', 'vitamin B ', 'wow! ']
for row, base in enumerate(labels):
    point = run(page, base, (50, 60 + 40 * row))
    end = run(page, '1', (point.x, point.y - 4), 8)
    run(page, '/2', (end.x, point.y))
assert structure.superscript_lines(page) == [], structure.superscript_lines(page)
for text in ['(a) ', 'Q1 (b) ', 'see [3] ', 'vitamin B ', 'wow! ']:
    assert not structure.raised_after_base(text), text
for text in ['|x| ', 'n ', 'term (a+b) ', 'the {n+1} ']:
    assert structure.raised_after_base(text), text

# The built-in font has no combining macron, so the combining form of an accent is checked on the helper.
assert structure.raised_after_base('term x\u0304') and not structure.raised_after_base('term ')

# 4. Table cells: a bare ampersand is kept; a literal entity and angle brackets are still escaped.
table = {'header': ['Profit & loss', 'a<b'], 'rows': [['R&D', 'AT&T 2020'], ['&amp; as typed', 'x > y']]}
assert structure.table_markdown(table).splitlines() == [
    '| Profit & loss | a&lt;b |', '| --- | --- |', '| R&D | AT&T 2020 |', '| &amp;amp; as typed | x &gt; y |'], structure.table_markdown(table)

print('Inline fraction and ampersand checks passed.')
