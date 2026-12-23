"""Headings set in a margin of their own, and dated lists set in columns. Constructed pages; none is held out."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402


def text(page, x, y, value, size=10):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def opened(draw, width=612, height=792):
    doc = pymupdf.open()
    draw(doc.new_page(width=width, height=height))
    return pdfengine.open(stream=doc.tobytes())[0]


def report(page, size=14, first=150):
    for i in range(30):
        text(page, 216, 100 + 13 * i, f'body line {i} of the text that runs down the wide column of this page')
    for row, (y, names) in enumerate(((first, ('First heading', 'set in the margin')), (360, ('Second heading', 'set likewise')))):
        for k, name in enumerate(names):
            text(page, 36, y + 17 * k, name, size)


page = opened(lambda p: report(p, first=100 + 13 * 4))
assert structure.side_headings(page)
lines = structure.page_text(page, [])[0].splitlines()
at = lambda start: next(i for i, line in enumerate(lines) if line.startswith(start))
assert at('body line 3 ') < at('First heading') < at('set in the margin') < at('body line 4 '), lines
assert at('body line 19 ') < at('Second heading') < at('body line 20 '), lines

# a narrow column of labels in the body's own size is not a column of headings
assert not structure.side_headings(opened(lambda p: report(p, size=10)))


def chairs(page, start=2000, step=-1):
    text(page, 40, 80, 'Past holders of the office', 16)
    for column in range(3):
        for row in range(4):
            x, y = 40 + 180 * column, 120 + 60 * row
            year = start + step * (4 * column + row)
            text(page, x, y, f'{year} - {year + 1}')
            text(page, x, y + 14, f'Holder {column}{row}')


found = structure.page_text(opened(chairs), [])[0]
order = [found.index(f'Holder {column}{row}') for column in range(3) for row in range(4)]
assert order == sorted(order), found


def across(page):
    """Years that run along the rows: a timeline read across, left as it is."""
    for column in range(3):
        for row in range(4):
            year = 2000 + 3 * row + column
            text(page, 40 + 180 * column, 120 + 60 * row, f'{year} - {year + 1}')


assert not structure.dated_columns(structure.page_words(opened(across)))
print('side heading and dated column checks passed')
