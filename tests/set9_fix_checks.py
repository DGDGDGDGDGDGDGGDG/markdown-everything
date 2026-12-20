"""Rule tables with group names among the rows, a table marked by one vertical and one horizontal rule, dotted leaders that
run on to their figure, minus signs drawn as bars, the transpose sign and a yen sign standing for a dash. Constructed pages."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_text  # noqa: E402
import pdfengine  # noqa: E402
import structure  # noqa: E402
import textlayer  # noqa: E402


def page_of(draw, height=500):
    doc = pymupdf.open()
    draw(doc.new_page(width=500, height=height))
    return pdfengine.open(stream=doc.tobytes())[0]


def text(page, x, y, value, size=9):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


# 1. Three rules, one printed line to a row, group names alone on a line between the rows.
def booktabs(page):
    for y in (80, 100, 190):
        page.draw_line((80, y), (420, y), width=.8)
    for x, v in zip((82, 230, 290, 350), ('Model', 'Score', 'Speed', 'Size')):
        text(page, x, 93, v)
    rows = [('Group one:',), ('Alpha', '71.2', '3.1', '10'), ('Bravo', '74.8', '3.4', '12'), ('Group two:',),
            ('Charlie', '78.5', '4.0', '15'), ('Delta', '80.1', '4.4', '19')]
    for i, row in enumerate(rows):
        for x, v in zip((82, 230, 290, 350), row):
            text(page, x, 114 + 13 * i, v)


t = structure.checked_tables(page_of(booktabs))[0]
assert len(t) == 1 and t[0]['header'] == ['Model', 'Score', 'Speed', 'Size'], t
assert ['Alpha', '71.2', '3.1', '10'] in t[0]['rows'] and ['Delta', '80.1', '4.4', '19'] in t[0]['rows'], t
assert ['Group two:', '', '', ''] in t[0]['rows'], t


# 2. One vertical rule after the labels, one horizontal rule under the heading.
def corner(page):
    page.draw_line((80, 100), (300, 100), width=.6)
    page.draw_line((160, 82), (160, 150), width=.6)
    for x, v in zip((84, 170, 240), ('Item', 'Before', 'After')):
        text(page, x, 94, v, 7)
    for i, row in enumerate((('Alpha', '66.6', '75.2'), ('Bravo (GB)', '40.3', '4.4'), ('Charlie', '41.7', '7.3'))):
        for x, v in zip((84, 170, 240), row):
            text(page, x, 112 + 12 * i, v, 7)


t = structure.checked_tables(page_of(corner))[0]
assert len(t) == 1 and t[0]['header'] == ['Item', 'Before', 'After'] and t[0]['rows'][1] == ['Bravo (GB)', '40.3', '4.4'], t


# Negative: a chart axis (one vertical, one horizontal rule at the foot) is no table.
def axes(page):
    page.draw_line((80, 100), (80, 200), width=.6)
    page.draw_line((80, 200), (300, 200), width=.6)
    for i in range(5):
        text(page, 60, 105 + 22 * i, str(50 - 10 * i), 7)
    for i in range(4):
        text(page, 90 + 60 * i, 212, str(i * 10), 7)


assert structure.checked_tables(page_of(axes))[0] == []


# 3. A dotted leader runs on to its figure, though the figure is a PDF line of its own.
def word(x0, x1, string, line, number):
    return (x0, 100.0, x1, 106.0, string, 1, line, number)


lines = {(1, 0): [word(100, 130, 'Carryback', 0, 0), word(133, 150, 'to', 0, 1), word(153, 170, '1974', 0, 2), word(173, 240, '.........', 0, 3)],
         (1, 1): [word(280, 300, '$40,000', 1, 0)]}
merged = structure.same_baseline_lines(lines)
assert len(merged) == 1, merged

# 4. A minus drawn as a bar before a tick number.
def ticks(page):
    page.draw_line((100, 60), (100, 260), width=.6)
    for i, v in enumerate(('1.2', '1.4', '1.6')):
        page.draw_rect((70, 80 + 50 * i, 75, 80.8 + 50 * i), color=None, fill=(0, 0, 0))
        text(page, 77, 83 + 50 * i, v, 7)
    text(page, 77, 230, '2.0', 7)


assert figure_text.negative_ticks(page_of(ticks), (50, 50, 200, 270)) == ['-1.2', '-1.4', '-1.6'], figure_text.negative_ticks(page_of(ticks), (50, 50, 200, 270))

# 5. The transpose sign (code of ">" in a TeX symbol font) and a dash that came as a yen sign.
assert pdfengine.TRANSPOSE_FONT.search('txsys') and pdfengine.TRANSPOSE_FONT.search('ABCDEF+CMSY10')
assert not pdfengine.TRANSPOSE_FONT.search('Helvetica')
assert textlayer.fix_text('($20,000\u00a5$2,000)') == '($20,000\u2013$2,000)'
assert textlayer.fix_text('\u00a5100 and 5\u00a5') == '\u00a5100 and 5\u00a5'
print('set 9 fix checks passed')
