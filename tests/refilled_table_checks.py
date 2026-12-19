"""A ruled grid whose cell text differs a little from the page's words is kept, with cells refilled from the words by
position; loose columns, formula blocks and grids that differ a lot are still rejected. Pages are constructed here;
none is a held-out page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure  # noqa: E402


def width(value, size=10):
    return pymupdf.get_text_length(value, fontname='tiro', fontsize=size)


def grid(page, colw, texts, x0=60, y0=100, rowh=26, ruled=True, size=10):
    xs = [x0]
    for w in colw:
        xs.append(xs[-1] + w)
    if ruled:
        for r in range(len(texts) + 1):
            page.draw_line((x0, y0 + r * rowh), (xs[-1], y0 + r * rowh), width=.7)
        for x in xs:
            page.draw_line((x, y0), (x, y0 + len(texts) * rowh), width=.7)
    for r, row in enumerate(texts):
        for c, value in enumerate(row):
            if value:
                page.insert_text((xs[c] + 4, y0 + r * rowh + rowh * .65), value, fontsize=size, fontname='tiro')
    return xs


def made(build):
    doc = pymupdf.open()
    page = doc.new_page()
    build(page)
    return page


BASE = [['layer', 'output size', 'FLOPs'], ['conv1', '112x112', '7x7, 64'], ['pool', '56x56', 'max']]

# 1. A word runs over a rule: the grid's own cell text is cut ("pooli"), the page's words are whole. The grid is kept.
def overflow(page):
    grid(page, [70, 70, 60], BASE + [['fc', '1x1', 'average pooling']])

tables, rejected = structure.checked_tables(made(overflow))
assert rejected == 0 and len(tables) == 1, (tables, rejected)
assert tables[0]['rows'][-1] == ['fc', '1x1', 'average pooling'] and tables[0]['refilled'], tables
assert tables[0]['header'] == ['layer', 'output size', 'FLOPs']

# 2. A table that already read right is untouched: same rows, not marked refilled.
def fits(page):
    grid(page, [70, 70, 100], BASE + [['fc', '1x1', 'average pooling']])

tables, rejected = structure.checked_tables(made(fits))
assert rejected == 0 and len(tables) == 1 and not tables[0]['refilled'], tables
assert tables[0]['rows'][-1] == ['fc', '1x1', 'average pooling']

# 3. Look-alike: the same words with no ruling at all are columns of text, not a grid.
def unruled(page):
    grid(page, [70, 70, 60], BASE + [['fc', '1x1', 'average pooling']], ruled=False)

assert structure.checked_tables(made(unruled))[0] == []

# 4. Look-alike: rules only above and below the rows (no ruling between them) are not enough to keep a grid
# whose words differ from its cells.
def top_and_bottom(page):
    xs = grid(page, [70, 70, 60], BASE + [['fc', '1x1', 'average pooling']], ruled=False)
    for y in (100, 100 + 4 * 26):
        page.draw_line((xs[0], y), (xs[-1], y), width=.7)

assert structure.checked_tables(made(top_and_bottom))[0] == []

# 5. Look-alike: too much differs (a long sentence cut across several cells) so the grid is rejected.
def sentences(page):
    grid(page, [60, 60, 60], [['a', 'b', 'c'],
                              ['The converter reads the whole page', 'and writes every line it sees', 'into one long sentence'],
                              ['Another sentence that runs well past', 'its own cell and into the next', 'ones along the same row']])

tables, rejected = structure.checked_tables(made(sentences))
assert tables == [], (tables, rejected)

# 6. Look-alike: a mostly empty grid (a form with few entries) is not refilled.
def sparse(page):
    grid(page, [70, 70, 60], [['layer', '', ''], ['', '', ''], ['', '', 'average pooling'], ['', '', '']])

assert structure.checked_tables(made(sparse))[0] == []

# 7. Rules drawn as one short segment per text line (as a real architecture table does), not as full-height lines.
# The segments join into full-height rules, so the grid is kept; the cut word is whole.
def segments(page):
    xs = grid(page, [70, 70, 60], BASE + [['fc', '1x1', 'average pooling']], ruled=False)
    rows = 4
    for r in range(rows + 1):
        page.draw_line((xs[0], 100 + r * 26), (xs[-1], 100 + r * 26), width=.7)
    for x in xs:
        for r in range(rows):
            for part in range(2):  # two short pieces per row, a point or two apart
                top = 100 + r * 26 + part * 13
                page.draw_line((x, top), (x, top + 12), width=.7)

tables, rejected = structure.checked_tables(made(segments))
assert rejected == 0 and len(tables) == 1 and tables[0]['refilled'], (tables, rejected)
assert tables[0]['rows'][-1] == ['fc', '1x1', 'average pooling'], tables

# 8. Look-alike: short segments that do not add up to full-height rules (a tick beside each row) are not rules.
def ticks(page):
    xs = grid(page, [70, 70, 60], BASE + [['fc', '1x1', 'average pooling']], ruled=False)
    for r in range(5):
        page.draw_line((xs[0], 100 + r * 26), (xs[-1], 100 + r * 26), width=.7)
    for x in xs:
        for r in range(4):
            page.draw_line((x, 104 + r * 26), (x, 112 + r * 26), width=.7)

t = structure.checked_tables(made(ticks))[0]
assert not any(x.get('refilled') for x in t), t  # a table the rule reader finds is another path

# 9. A raised power in a refilled cell keeps its raise (1.8x10^9), and a plain 109 beside it stays plain.
def power(page):
    xs = grid(page, [90, 70, 60], [['layer', 'output size', 'FLOPs'], ['conv1', '112x112', '7x7, 64'], ['pool', '', 'max'], ['fc', '', 'average pooling']], ruled=False)
    point = pymupdf.Point(xs[1] + 4, 100 + 3 * 26 + 17)
    page.insert_text(point, '1.8x10', fontsize=10, fontname='tiro')
    page.insert_text((point.x + width('1.8x10') + 2.0, point.y - 4), '9', fontsize=6.5, fontname='tiro')
    page.insert_text((xs[1] + 4, 100 + 2 * 26 + 17), '109', fontsize=10, fontname='tiro')
    for r in range(5):
        page.draw_line((xs[0], 100 + r * 26), (xs[-1], 100 + r * 26), width=.7)
    for x in xs:
        for r in range(4):
            for part in range(2):
                top = 100 + r * 26 + part * 13
                page.draw_line((x, top), (x, top + 12), width=.7)

tables, rejected = structure.checked_tables(made(power))
assert rejected == 0 and len(tables) == 1 and tables[0]['refilled'], (tables, rejected)
assert tables[0]['rows'][1:] == [['pool', '109', 'max'], ['fc', '1.8x10<sup>9</sup>', 'average pooling']], tables

# Rules drawn right to left or bottom to top count like any other, and a lone stray stroke is not a rule.
def rules(draw):
    doc = pymupdf.open()
    page = doc.new_page()
    draw(page)
    return structure.ruling_across(pymupdf.Rect(60, 100, 300, 230), page.get_drawings())


def forward(page):
    for r in range(6):
        page.draw_line((60, 100 + r * 26), (300, 100 + r * 26), width=.7)
    for x in (60, 180, 300):
        page.draw_line((x, 100), (x, 230), width=.7)


def reverse(page):
    for r in range(6):
        page.draw_line((300, 100 + r * 26), (60, 100 + r * 26), width=.7)
    for x in (60, 180, 300):
        page.draw_line((x, 230), (x, 100), width=.7)


def short(page):
    page.draw_line((200, 126), (150, 126), width=.7)
    page.draw_line((100, 150), (100, 170), width=.7)


assert rules(forward) == (6, 3), rules(forward)
assert rules(reverse) == (6, 3), rules(reverse)
assert rules(short) == (0, 0), rules(short)

print('Refilled table checks passed.')
