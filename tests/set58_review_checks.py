"""Findings of the review of the leader/no-rule table and wrapped-label steps: a numbered row of figures only, a matrix
beside a relation sign, and a contents page under a title. Constructed pages."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402


def page_of(draw, height=500):
    doc = pymupdf.open()
    draw(doc.new_page(width=500, height=height))
    return pdfengine.open(stream=doc.tobytes())[0]


def text(page, x, y, value, size=8):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


# 1. A numbered row holding only figures after its number, then an indented line without figures: no crash, nothing moved.
def figures_only(page):
    text(page, 60, 100, '175')
    for x, v in zip((90, 150, 210), ('1,950', '1,950', '2,100')):
        text(page, x, 100, v)
    text(page, 96, 109, 'TRAINING.')


content = '| 175 | 1,950 | 1,950 | 2,100 |\nTRAINING.'
assert structure.wrapped_item_labels(content, page_of(figures_only)) == content


# 2. A displayed matrix of digits with "A =" beside it is no table.
def matrix(page):
    text(page, 150, 106, 'A =', 12)
    for r in range(4):
        for c in range(3):
            text(page, 190 + 40 * c, 100 + 14 * r, str(1 + r * 3 + c), 12)


import banded_tables  # noqa: E402
p = page_of(matrix)
placed = [(w, None) for w in structure.page_words(p)]
assert not banded_tables.loose_tables(p, placed, []), 'matrix read as a table'


# 3. A contents page under its title: the title is no header, and entries keep their order.
def contents(page):
    text(page, 60, 60, 'Contents', 12)
    for i in range(12):
        title = 'Introduction' if i % 3 else f'A longer chapter title number {i}'
        text(page, 60, 80 + 10 * i, f'{i + 1}  {title} ' + '.' * 90)
        text(page, 420, 80 + 10 * i, str(5 + 10 * i))


assert not [t for t in structure.checked_tables(page_of(contents))[0] if t.get('leaders')]


def short_contents(page):
    text(page, 60, 60, 'Contents', 12)
    for i in range(12):
        text(page, 60, 80 + 10 * i, f'{i + 1}  Introduction ' + '.' * 90)
        text(page, 420, 80 + 10 * i, str(5 + 10 * i))


found = [t for t in structure.checked_tables(page_of(short_contents))[0] if t.get('leaders')]
assert all(t['header'] == ['', ''] for t in found), found
print('ok')
