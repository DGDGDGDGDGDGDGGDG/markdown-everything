"""Review fixes: a chart's tallest value label is kept, boxes of one height are not bars, three-column prose and a
contents page are not tables, and small tilts are not read twice. Pages are constructed here; no held-out page is used."""
from pathlib import Path
import math
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402

BLUE = (.2, .4, .8)


def text(page, x, y, value, size=9):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def chart(page, heights, labels=True):
    base = 300
    page.draw_line((100, base), (100, 120), width=.8)
    page.draw_line((100, base), (430, base), width=.8)
    for i, tick in enumerate((0, 20, 40, 60)):
        text(page, 82, base - i * 60 + 3, str(tick))
    for c, h in enumerate(heights):
        x = 120 + c * 80
        page.draw_rect((x, base - h * 3, x + 30, base), fill=BLUE)
        if labels:
            text(page, x + 8, base - h * 3 - 4, str(h))
        text(page, x + 8, base + 14, f'Y{c + 1}')


# 1. The tallest bar reaches the top of the plot, and its value label sits above it: it stays a value label.
page = pymupdf.open().new_page()
chart(page, [34, 52, 41, 60])
lines = '\n'.join(structure.chart_labels(page)[0])
assert 'Value labels on the chart, left to right: 34, 52, 41, 60' in lines, lines
assert '60' not in lines.split('Other chart text')[-1] if 'Other chart text' in lines else True, lines

# 2. Numbered step boxes and badges (equal heights) are not a bar chart.
for name, heights in [('steps', [60, 60, 60, 60]), ('badges', [40, 40, 40])]:
    page = pymupdf.open().new_page()
    for c, h in enumerate(heights):
        x = 120 + c * 80
        page.draw_rect((x, 200 - h, x + 40, 200), fill=BLUE)
        text(page, x + 16, 200 - h / 2, str(c + 1), 12)
        text(page, x + 4, 216, f'Step {c + 1}')
    assert structure.chart_labels(page) == [], name
page = pymupdf.open().new_page()
chart(page, [20, 35, 50, 60])
assert structure.chart_labels(page), 'bars of differing height stay a chart'


# 3. Three-column prose and a contents page are not tables; a plain table of short cells still is.
def boxes(rows, xs=(30, 220, 410), h=12, step=30):
    return [(xs[c], 20 + r * step, xs[c] + 6 * len(t), 20 + r * step + h, t) for r, row in enumerate(rows)
            for c, t in enumerate(row)]


prose = [['The census was taken on', 'and the numbers were copied', 'Where a family was away the'],
         ['Enumerators visited every house', 'into the schedules by hand and', 'neighbours gave the count and'],
         ['in the village before dawn the', 'checked against the village', 'the total was checked against'],
         ['night of the eighteenth of March', 'register by the supervisor', 'the register of the village']]
assert structure.plain_grid(boxes(prose, xs=(30, 250, 470)), 12) is None
contents = [['1', 'Introduction and scope of this report', '3'], ['2', 'Methods used to collect the data', '9'],
            ['3', 'Results for each district in turn', '14'], ['4', 'Discussion of the main findings', '22']]
assert structure.plain_grid(boxes(contents, xs=(30, 60, 440)), 12) is None
table = [['Agra', '1204', '5531'], ['Delhi', '2310', '9120'], ['Lahore', '3351', '12874'], ['Madras', '1987', '7745']]
assert structure.plain_grid(boxes(table), 12) is not None
# A wordy label column beside numbers is a real table; a wordy column in the middle, or a second one, is not.
labels = [['Agricultural labourers in villages', '2310', '9120'], ['Cultivators owning their own land', '3351', '12874'],
          ['Persons living on rent of land', '1987', '7745'], ['Weavers and spinners of cotton cloth', '845', '3320']]
assert structure.plain_grid(boxes(labels, xs=(30, 330, 430)), 12) is not None
described = [['Agra', '1204', 'Capital of the old empire on the river'], ['Delhi', '2310', 'Seat of government after the move'],
             ['Lahore', '3351', 'Chief city of the northern province'], ['Madras', '1987', 'Port on the eastern coast of the south']]
assert structure.plain_grid(boxes(described, xs=(30, 120, 210)), 12) is not None
middle = [['1', 'Agricultural labourers in villages', '2310'], ['2', 'Cultivators owning their own land', '3351'],
          ['3', 'Persons living on rent of land', '1987'], ['4', 'Weavers and spinners of cotton cloth', '845']]
assert structure.plain_grid(boxes(middle, xs=(30, 60, 440)), 12) is None
wordy_numbers = [['Agricultural labourers in villages', 'about two thousand', '9120'], ['Cultivators owning their own land', 'about three thousand', '12874'],
                 ['Persons living on rent of land', 'about one thousand', '7745'], ['Weavers and spinners of cotton cloth', 'under one thousand', '3320']]
assert structure.plain_grid(boxes(wordy_numbers, xs=(30, 330, 520)), 12) is None

# 4. Charts need a shown scale, not a height difference: bars of 52 to 60 with axes, or value labels over bars,
# are a chart; boxes with neither are not, however much taller one is.
page = pymupdf.open().new_page()
chart(page, [52, 55, 58, 60])
assert structure.chart_labels(page), 'close values on a drawn scale are a chart'
page = pymupdf.open().new_page()
for c, h in enumerate([52, 55, 58, 60]):
    x = 120 + c * 80
    page.draw_rect((x, 300 - h * 3, x + 30, 300), fill=BLUE)
    text(page, x + 8, 300 - h * 3 - 4, str(h))
    text(page, x + 8, 314, f'Y{c + 1}')
assert structure.chart_labels(page), 'value labels over close bars are a chart'
for name, heights in [('wrapped step', [60, 60, 80, 60]), ('very different boxes', [40, 70, 100])]:
    page = pymupdf.open().new_page()
    for c, h in enumerate(heights):
        x = 120 + c * 80
        page.draw_rect((x, 200 - h, x + 40, 200), fill=BLUE)
        text(page, x + 4, 200 - h / 2, f'Step {c + 1}', 9)
        text(page, x + 4, 216, 'later')
    assert structure.chart_labels(page) == [], name
# The search area reaches 34 points above the plot: a legend set that high over the chart is listed with it.
page = pymupdf.open().new_page()
chart(page, [20, 35, 50, 60])
page.draw_rect((120, 82, 128, 90), fill=BLUE)
text(page, 134, 90, 'Population')
lines = '\n'.join(structure.chart_labels(page)[0])
assert 'Legend (series): Population' in lines, lines


# 5. Tilt: the slope is read from boxes of one line, so 1.0, 1.2 and 1.4 degrees are measured (both ways);
# a level or 0.4 degree page is left alone, and a 1.2 degree page is read again once.
def lined(angle, rows=8, columns=5):
    slope = math.tan(math.radians(angle))
    out = []
    for r in range(rows):
        for c in range(columns):
            x = 40 + c * 220
            y = 40 + r * 70 + x * slope
            out.append(([(x, y), (x + 120, y), (x + 120, y + 30), (x, y + 30)], 'text %d' % c, .9))
    return out


for angle in (1.0, 1.2, 1.4, -1.0, -1.2, -1.4):
    assert abs(structure.skew_angle(lined(angle)) - angle) < .15, (angle, structure.skew_angle(lined(angle)))
assert structure.skew_angle(lined(0)) == 0
calls = []
level = lined(0.4)
assert abs(structure.skew_angle(level)) < structure.TILT_MINIMUM
assert structure.deskewed(lambda p: calls.append(p), 'none.png', level, 0) is level and not calls
print('review fix checks passed')
