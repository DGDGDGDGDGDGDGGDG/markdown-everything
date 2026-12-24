"""Fractions on a page of two columns, and lines on a bar that are no fraction. Pages are constructed here; none
is a held-out page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402


def width(words, size=11):
    return pymupdf.get_text_length(words, fontsize=size)


def fraction(page, top, bottom, x, y):
    """A small stacked fraction whose bar sits just above the middle of the line with baseline y."""
    across = max(width(t, 8) for t in (top, bottom))
    bar = y - 4
    for t, base in ((top, bar - 2.4), (bottom, bar + 7.2)):
        page.insert_text((x + (across - width(t, 8)) / 2, base), t, fontsize=8)
    page.draw_line((x, bar), (x + across, bar), width=.4)
    return across


def justified(page, words, part, left, right, y):
    """One line of a column from edge to edge: its words as one string sized to fit, with a (top, bottom)
    fraction before or after them."""
    over = max(width(t, 8) for t in part) + 4 if part else 0
    text = ' '.join(words)
    size = 11 * (right - left - over) / width(text)
    first = part and part[0].isalpha() and right > 400  # the right column's fractions stand at the gutter
    page.insert_text((left + over if first else left, y), text, fontsize=size)
    if part:
        fraction(page, *part, left if first else right - over + 4, y)


# 1. Two columns 10 points apart, with fractions at both edges of the gutter.
page = pymupdf.open().new_page(width=612, height=792)
expected = []
for column, (left, right) in enumerate(((60, 301), (311, 552))):
    name = ('left', 'right')[column]
    for row in range(24):
        words = [f'{name}{chr(97 + row)}', 'water', 'flows', 'through', 'every', 'pipe', 'slowly']
        part = (chr(97 + row), str(column + 2)) if row % 3 == 0 else None
        if part:
            expected.append(f'({part[0]})/({part[1]})')
        justified(page, words, part, left, right, 80 + 22 * row)
found = structure.page_text(page, [])[0]
assert all(f in found for f in expected), [f for f in expected if f not in found]
order = [found.index(f'{name}{chr(97 + row)}') for name, rows in (('left', 24), ("right", 24)) for row in range(rows)]
assert order == sorted(order), found
assert structure.two_prose_columns(page)

# 2. Fractions in closely set lines, one right above the other.
page = pymupdf.open().new_page()
for y, top, bottom in ((80, '3', '4'), (92, '5', '8'), (104, '7', '9')):
    page.insert_text((50, y), 'take the value ', fontsize=11)
    x = 50 + width('take the value ')
    end = x + fraction(page, top, bottom, x, y)
    page.insert_text((end, y), ' of it and add one more', fontsize=11)
found = structure.page_text(page, [])[0]
assert all(f in found for f in ('(3)/(4)', '(5)/(8)', '(7)/(9)')), found

# 3. A small underlined line with a small line centred under it is no fraction.
for top, bottom in (('see page four', 'see page four'), ('Table 2. Costs', 'in dollars'), ('2019', '2020'),
                    ('1,250', '1,250')):
    page = pymupdf.open().new_page()
    for row in range(8):
        page.insert_text((50, 60 + 14 * row), 'this is a normal line of body text that carries on across the page', fontsize=11)
    across = width(top, 8)
    page.insert_text((50, 190), top, fontsize=8)
    page.draw_line((50, 193.6), (50 + across, 193.6), width=.4)
    page.insert_text((50 + (across - width(bottom, 8)) / 2, 201), bottom, fontsize=8)
    found = structure.page_text(page, [])[0]
    assert ')/(' not in found, found

print('two column fraction checks passed')
