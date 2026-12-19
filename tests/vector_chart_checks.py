"""Chart values are read back from drawn shapes and axis ticks. Pages are constructed here; none is a held-out page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import vector_chart  # noqa: E402

BLUE, ORANGE = (.2, .4, .8), (.9, .5, .1)


def text(page, x, y, value, size=9):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def axes(page, xticks, yticks, base=300, left=100, right=430, top=120, xlabels=None, ylabels=None):
    """Left and bottom axis lines with tick marks and labels; xticks are x positions, yticks (y, label) pairs."""
    page.draw_line((left, base), (left, top), width=.8)
    page.draw_line((left, base), (right, base), width=.8)
    for i, x in enumerate(xticks):
        page.draw_line((x, base), (x, base + 4))
        if xlabels:
            text(page, x - 6, base + 15, xlabels[i])
    for y, label in yticks:
        page.draw_line((left - 4, y), (left, y))
        text(page, left - 8 - 5 * len(label), y + 3, label)


def read(page_builder):
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=400)
    page_builder(page)
    return vector_chart.read(pdfengine.open(stream=doc.tobytes())[0])


def bars(page):
    axes(page, [150, 250, 350], [(300, '0'), (240, '20'), (180, '40'), (120, '60')], xlabels=['Q1', 'Q2', 'Q3'])
    for x, v in ((150, 30), (250, 55), (350, 12)):
        page.draw_rect((x - 20, 300 - v * 3, x + 20, 300), color=None, fill=BLUE)
    text(page, 200, 340, 'Quarter')


blocks = read(bars)
assert len(blocks) == 1, blocks
out = '\n'.join(blocks[0])
assert 'Kind: bar chart' in out and 'Q1 = 30; Q2 = 55; Q3 = 12' in out, out
assert 'Horizontal axis title: Quarter' in out, out


def lines_chart(page):
    axes(page, [100, 200, 300, 400], [(300, '0'), (240, '10'), (180, '20'), (120, '30')], xlabels=['0', '1', '2', '3'])
    for colour, values in ((BLUE, (5, 10, 8, 20)), (ORANGE, (2, 4, 9, 11))):
        points = [(100 + 100 * i, 300 - v * 6) for i, v in enumerate(values)]
        page.draw_polyline(points, color=colour, width=1.2)
    page.draw_line((110, 130), (140, 130), color=BLUE, width=1.2)
    text(page, 146, 133, 'Train')
    page.draw_line((110, 145), (140, 145), color=ORANGE, width=1.2)
    text(page, 146, 148, 'Test')


out = '\n'.join(read(lines_chart)[0])
assert 'Kind: line chart' in out and 'Train: 0 = 5; 1 = 10; 2 = 8; 3 = 20' in out and 'Test: 0 = 2; 1 = 4; 2 = 9; 3 = 11' in out, out


def stacked(page):
    axes(page, [150, 250], [(300, '0'), (240, '10'), (180, '20')], xlabels=['A', 'B'])
    for x, low, high in ((150, 0, 6), (250, 0, 4)):
        page.draw_rect((x - 20, 300 - low * 6 - 6 * (high - low), x + 20, 300 - low * 6), color=None, fill=BLUE)
    for x, low, high in ((150, 6, 15), (250, 4, 5)):
        page.draw_rect((x - 20, 300 - high * 6, x + 20, 300 - low * 6), color=None, fill=ORANGE)
    page.draw_rect((380, 130, 400, 137), color=None, fill=BLUE)
    text(page, 406, 137, 'low')
    page.draw_rect((380, 150, 400, 157), color=None, fill=ORANGE)
    text(page, 406, 157, 'high')


out = '\n'.join(read(stacked)[0])
assert 'low: A = 6; B = 4' in out and 'high: A = 9; B = 1' in out, out


def scatter(page):
    axes(page, [100, 200, 300], [(300, '0'), (200, '5'), (100, '10')], top=100, xlabels=['0', '2', '4'])
    for x, y in ((100, 300), (200, 250), (300, 150)):
        page.draw_circle((x, y), 3, color=BLUE, fill=BLUE)


out = '\n'.join(read(scatter)[0])
assert 'Kind: scatter chart' in out and '0 = 0; 2 = 2.5; 4 = 7.5' in out, out


# A cut-off axis: the lowest tick (50) is the axis line, so a bar reaching 72 reads 72, not its length.
def cut_off(page):
    axes(page, [150, 250, 350], [(300, '50'), (240, '60'), (180, '70'), (120, '80')], xlabels=['A', 'B', 'C'])
    for x, v in ((150, 72), (250, 81), (350, 64)):
        page.draw_rect((x - 20, 300 - (v - 50) * 6, x + 20, 300), color=None, fill=BLUE)


blocks = read(cut_off)
out = '\n'.join(blocks[0]) if blocks else ''
assert 'A = 72; B = 81; C = 64' in out, out


# Horizontal bars come out once, with every bar.
def horizontal(page):
    page.draw_line((100, 120), (100, 300), width=.8)
    page.draw_line((100, 300), (400, 300), width=.8)
    for x, label in ((100, '0'), (200, '10'), (300, '20'), (400, '30')):
        page.draw_line((x, 300), (x, 304))
        text(page, x - 4, 315, label)
    for i, (name, v) in enumerate((('Alpha', 12), ('Beta', 25), ('Gamma', 7), ('Delta', 18))):
        y = 130 + i * 40
        page.draw_rect((100, y, 100 + v * 10, y + 20), color=None, fill=BLUE)
        page.draw_line((96, y + 10), (100, y + 10))
        text(page, 92 - pymupdf.get_text_length(name, 'helv', 9), y + 14, name)


blocks = read(horizontal)
assert len(blocks) == 1, blocks
out = '\n'.join(blocks[0])
for pair in ('Alpha = 12', 'Beta = 25', 'Gamma = 7', 'Delta = 18'):
    assert pair in out, out


# Bars with no tick marks on the category side read the same wherever they sit on the page.
def plain_horizontal(shift):
    def build(page):
        base = 300 + shift
        page.draw_line((100, base), (400, base), width=.8)
        for x, label in ((100, '0'), (200, '10'), (300, '20'), (400, '30')):
            page.draw_line((x, base), (x, base + 4))
            text(page, x - 4, base + 15, label)
        for i, (name, v) in enumerate((('Alpha', 12), ('Beta', 25), ('Gamma', 7), ('Delta', 18))):
            y = 130 + shift + i * 40
            page.draw_rect((100, y, 100 + v * 10, y + 20), color=None, fill=BLUE)
            text(page, 92 - pymupdf.get_text_length(name, 'helv', 9), y + 14, name)
    return build


for shift in (0, 380):
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=800)
    plain_horizontal(shift)(page)
    found = vector_chart.read(pdfengine.open(stream=doc.tobytes())[0])
    assert len(found) == 1 and 'Alpha = 12; Beta = 25; Gamma = 7; Delta = 18' in '\n'.join(found[0]), (shift, found)


# A histogram keeps its left-to-right order and notes the printed axis multiplier.
def histogram(page):
    axes(page, [100, 200, 300, 400], [(300, '0'), (240, '2'), (180, '4'), (120, '6')],
         xlabels=['1', '2', '3', '4'])
    text(page, 90, 110, '1e7')
    for x, v in ((120, 5), (180, 1), (240, 3), (300, 2), (360, 4)):
        page.draw_rect((x - 10, 300 - v * 30, x + 10, 300), color=None, fill=BLUE)


blocks = read(histogram)
out = '\n'.join(blocks[0]) if blocks else ''
assert '1e7' in out, out
line = next(l for l in out.split('\n') if l.startswith('- Values:'))
got = [pair.split(' = ')[1] for pair in line[len('- Values: '):].split('; ')]
assert got == ['5', '1', '3', '2', '4'], (got, out)

# Look-alikes give nothing: a ruled table of numbers, and rectangles with no scale.
def table(page):
    for y in (100, 130, 160):
        page.draw_line((100, y), (400, y))
    for i, y in enumerate((120, 150)):
        for j, x in enumerate((110, 200, 300)):
            text(page, x, y, str(10 * i + j))


assert read(table) == []


def swatches(page):
    for i in range(5):
        page.draw_rect((100 + 60 * i, 100, 140 + 60 * i, 140 + 10 * i), color=None, fill=BLUE)


assert read(swatches) == []
print('vector chart checks passed')
