"""Letters that a figure draws as small paths (square-root and delta signs) are written back in front of their text,
and value labels of a bar chart are written beside the category they belong to. Pages are constructed here; none is
a held-out page."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_text  # noqa: E402
import pdfengine  # noqa: E402


def text(page, x, y, value, size=8):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def frame(page):
    """Axes and points so that the page holds a figure area (x 100..300, y 100..260)."""
    page.draw_line((100, 260), (100, 100), width=.8)
    page.draw_line((100, 260), (300, 260), width=.8)
    for i in range(30):
        page.draw_circle((110 + 6 * i, 250 - 4 * i), 1.5, fill=(.2, .4, .8))


def labels_of(doc):
    page = pdfengine.open(stream=doc.tobytes())[0]
    areas = figure_text.figure_areas(page)
    assert len(areas) == 1, areas
    return page, [l.replace(' ', '') for l in figure_text.figure_labels(page, areas[0])]


def radical(page, x, y):
    """A square-root sign drawn as three strokes (tick, long stroke, overline) whose box ends over x + 12."""
    page.draw_line((x, y - 3), (x + .6, y + 1.6), width=.4)
    page.draw_line((x + .6, y + 1.6), (x + 1.8, y - 5), width=.4)
    page.draw_line((x + 1.8, y - 5), (x + 6, y - 5), width=.4)


# 1. The legend entries 'sqrt(s) = 7 TeV' are text 's = 7 TeV' behind a drawn radical; a line plot curve of three
# strokes with a text label elsewhere is not turned into a root.
doc = pymupdf.open()
page = doc.new_page()
frame(page)
radical(page, 190, 150)
text(page, 193, 150, 's')
text(page, 201, 150, ' = 7 TeV')
text(page, 190, 180, 'Plain legend')
page.draw_polyline([(150, 200), (152, 210), (154, 197), (160, 197)], width=.4)  # a wiggly curve, no text beside it
text(page, 220, 205, 'curve')
page, labels = labels_of(doc)
assert '\u221as=7TeV' in labels, labels
assert 'Plainlegend' in labels and 'curve' in labels and not any('\u221aPlain' in l or '\u221acurve' in l for l in labels), labels

# 2. A delta drawn as an outlined triangle stands before its word; a solid marker triangle does not.
doc = pymupdf.open()
page = doc.new_page()
frame(page)
shape = page.new_shape()
shape.draw_polyline([(200, 140), (197, 146), (203, 146), (200, 140)])
shape.draw_polyline([(200, 142), (198.6, 145), (201.4, 145), (200, 142)])
shape.finish(fill=(0, 0, 0), even_odd=True, color=None)
shape.commit()
text(page, 205, 146, 'Score (%)')
marker = page.new_shape()
marker.draw_polyline([(200, 170), (197, 176), (203, 176), (200, 170)])
marker.finish(fill=(0, 0, 0), color=None)
marker.commit()
text(page, 205, 176, 'Marker label')
page, labels = labels_of(doc)
assert '\u0394Score(%)' in labels, labels
assert 'Markerlabel' in labels and not any('\u0394Marker' in l for l in labels), labels

# 3. Bars of different length leave their value labels far from the names: each value is written beside its name,
# in the order it stands on the page (a number to the left of a name comes first).
doc = pymupdf.open()
page = doc.new_page()
names = ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot', 'Golf', 'Hotel']
values = [-3.2, -10.0, -11.3, -11.9, -12.5, -16.6, -18.2, -34.0]
page.draw_line((250, 100), (250, 260), width=.8)
for i, (name, value) in enumerate(zip(names, values)):
    y = 110 + 18 * i
    page.draw_rect((250 + value * 3.5, y, 250, y + 9), fill=(.2, .4, .8))
    text(page, 250 + value * 3.5 - 28, y + 8, '%.1f' % value)
    text(page, 256, y + 8, name)
for tick in range(5):
    page.draw_line((90 + 40 * tick, 260), (90 + 40 * tick, 264))
    page.draw_line((246, 110 + 36 * tick), (250, 110 + 36 * tick))
    text(page, 90 + 40 * tick, 275, str(tick * 10))
page, labels = labels_of(doc)
for name, value in zip(names, values):
    wanted = '%.1f%s' % (value, name)
    assert wanted in labels, (wanted, labels)
assert '10' in labels and '40' in labels  # axis ticks are not paired with anything

# 4. Fewer than six aligned names are left as they stand (a legend beside a plot keeps its own order).
doc = pymupdf.open()
page = doc.new_page()
frame(page)
for i, name in enumerate(['One', 'Two', 'Three']):
    text(page, 240, 120 + 14 * i, name)
    text(page, 215, 120 + 14 * i, str(i + 1))
page, labels = labels_of(doc)
assert 'One' in labels and '1' in labels and not any(l.startswith('1One') for l in labels), labels

# 5. OCR: a word broken at a hyphen over two lines is one label ('Ring-' above 'down', beside 'Merger' in one box);
# a title cut short by a superscript is replaced by the longer reading from the turned picture.
def box(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


read = [(box(510, 20, 137, 28), 'Merger Ring-', .99), (box(590, 41, 57, 25), 'down', 1.0),
        (box(171, 21, 75, 27), 'Inspiral', 1.0), (box(300, 100, 60, 20), 'state-', .9), (box(10, 300, 50, 20), 'ok-', .9)]
lines = figure_text.ocr_labels(read)
assert 'Ring-down' in lines and 'Merger' in lines and 'Inspiral' in lines, lines
assert 'down' not in lines and 'Ring-' not in lines and 'Merger Ring-' not in lines, lines
assert 'state-' in lines and 'ok-' in lines, lines  # nothing under them: left alone
read = [(box(10, 10, 60, 20), 'Plain-', .9), (box(300, 40, 50, 20), 'text', .9)]  # lower box is far to the side
assert 'Plain-' in figure_text.ocr_labels(read) and 'text' in figure_text.ocr_labels(read)

import tempfile
from PIL import Image
with tempfile.TemporaryDirectory() as tmp:
    picture = Path(tmp) / 'p.png'
    Image.new('RGB', (40, 40), 'white').save(picture)
    readings = {0: [], 90: [(box(0, 0, 90, 20), 'Strain (10', .95)], 270: [(box(0, 0, 100, 20), 'Strain (10\u207b\u00b21)', .95)]}
    calls = []

    def stub(path):
        calls.append(path)
        return (readings[0 if len(calls) == 0 else (90 if len(calls) == 1 else 270)], 0)
    got = figure_text.sideways_labels(stub, str(picture), ['Strain (10'])
    assert got == ['Strain (10\u207b\u00b21)'], got
print('figure glyph checks passed')
