"""Statistics pages: two dotted-leader tables one above the other, group headings over their columns, a title set
across the columns in mid-table, a slug the page does not show, and one copy only of a table with raised marks."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import banded_tables  # noqa: E402
import pdfengine  # noqa: E402
import structure  # noqa: E402
from pdf_pipeline import grid_written  # noqa: E402


def text(page, x, y, value, size=8, **kwargs):
    page.insert_text((x, y), value, fontsize=size, fontname='helv', **kwargs)


def table(page, top, title=None):
    """A label column and five figure columns; the last three stand under one heading."""
    bottom = top + 190
    left = 30 if title else 40  # the two tables' horizontal rules differ in width
    page.draw_line((left, top), (500, top))
    page.draw_line((220, top + 18), (500, top + 18))
    for x, start in ((150, top), (220, top), (290, top + 18), (360, top + 18), (430, top)):
        if title and start < top + 60:  # the rules break off for the title between the rows
            page.draw_line((x, start), (x, top + 92))
            page.draw_line((x, top + 108), (x, bottom))
        else:
            page.draw_line((x, start), (x, bottom))
    text(page, 60, top + 30, 'Period')
    text(page, 258, top + 12, 'Percent distribution of all persons')
    for x, name in ((160, 'Total'), (230, 'Men'), (300, 'Women'), (370, 'Youth'), (440, 'Other')):
        text(page, x, top + 36, name)
    page.draw_line((left, top + 42), (500, top + 42))
    for i in range(9):
        y = top + 55 + 13 * i + (20 if title and i > 2 else 0)
        text(page, 42, y, f'{2009 + i} ' + '.' * 38)
        for k in range(5):
            text(page, 165 + 70 * k, y, f'{i}{k}.25')
    if title:
        text(page, 215, top + 103, 'Change, month to month in percent')


def draw(page):
    table(page, 80)
    table(page, 420, title=True)
    text(page, 440, 424, 'Chart 1 - May', size=3.5, render_mode=3)  # held by the text layer, never painted


doc = pymupdf.open()
draw(doc.new_page(width=600, height=800))
data = doc.tobytes()
page = pdfengine.open(stream=data)[0]

# Rules of the lower table, a hair to one side, sort first: the upper table's rules stay its own.
assert banded_tables.joined_uprights([(99.99, 400, 600), (100.0, 50, 300)]) == [[99.99, 400, 600], [100.0, 50, 300]]

tables = sorted(structure.checked_tables(page)[0], key=lambda t: t['bbox'][1])
assert len(tables) == 2, tables
for t in tables:
    assert t['header'][2:5] == [f'Percent distribution of all persons {name}' for name in ('Men', 'Women', 'Youth')], t['header']
    assert 'Chart' not in ' '.join(t['header']), t['header']
    assert [r for r in t['rows'] if r[0].startswith('2012')][0][1:] == [f'3{k}.25' for k in range(5)], t['rows']
assert any(r[0] == 'Change, month to month in percent' and not any(r[1:]) for r in tables[1]['rows']), tables[1]['rows']


grid = '| Item | Value |\n| --- | --- |\n| Total, first 10 months: 1 | 20 |'
assert grid_written(grid, '| Total, first 10 months: <sup>1</sup> | 20 |')
assert not grid_written(grid, '| Total, first 10 months: <sup>1</sup> | 21 |')
print('statistics page table checks passed')
