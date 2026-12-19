"""Text inside drawn figures is rebuilt label by label (subscripts joined, rotated titles whole, neighbours kept apart),
and a figure whose labels are outlined shapes is read by OCR instead. Pages are constructed here; none is a held-out page."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import figure_text  # noqa: E402
import pdf_pipeline  # noqa: E402
import pdfengine  # noqa: E402


def text(page, x, y, value, size=8, rotate=0):
    page.insert_text((x, y), value, fontsize=size, fontname='helv', rotate=rotate)


def scatter_plot(page, with_text=True):
    """A scatter plot at x 100..300, y 100..260 with axes, ticks, points, a legend and a rotated vertical title."""
    page.draw_line((100, 260), (100, 100), width=.8)
    page.draw_line((100, 260), (300, 260), width=.8)
    for i in range(6):
        page.draw_line((100 + 40 * i, 260), (100 + 40 * i, 264))
        page.draw_line((96, 260 - 30 * i), (100, 260 - 30 * i))
    for i in range(30):
        page.draw_circle((110 + 6 * i, 250 - 4 * i), 1.5, fill=(.2, .4, .8))
    if with_text:
        for i in range(6):
            text(page, 94 + 40 * i, 274, str(50 + 10 * i))
        for i in range(5):
            text(page, 82, 263 - 30 * i, str(20 * i))
        text(page, 190, 292, 'm')
        text(page, 196, 294, '12', 5)
        text(page, 204, 292, ' [GeV]')
        # The vertical title, turned a quarter, in three pieces: letter, subscript, unit.
        text(page, 68, 200, 'm', rotate=90)
        text(page, 70, 194, '34', 5, rotate=90)
        text(page, 68, 188, ' [GeV]', rotate=90)
        page.draw_rect((200, 110, 207, 117), fill=(.9, .5, .1))
        text(page, 212, 117, 'Bkg (120<m')
        text(page, 262, 119, '4l', 5)
        text(page, 270, 117, '<130 GeV)')


def build(show_text=True):
    doc = pymupdf.open()
    page = doc.new_page()
    text(page, 72, 60, 'Some prose above the figure that is ordinary running text.', 10)
    scatter_plot(page, show_text)
    text(page, 72, 330, 'Figure 3: a scatter plot of two masses, with a caption below it.', 10)
    return doc, page


# 1. Subscripts are joined into their label, a rotated title reads bottom to top whole, ticks stay separate.
doc, page = build()
pdf = pdfengine.open(stream=doc.tobytes())
page = pdf[0]
areas = figure_text.figure_areas(page)
assert len(areas) == 1, areas
assert figure_text.word_count(page, areas[0]) >= figure_text.OUTLINED_WORDS
labels = [l.replace(' ', '') for l in figure_text.figure_labels(page, areas[0])]
assert 'm12[GeV]' in labels, labels
assert 'm34[GeV]' in labels, labels
assert 'Bkg(120<m4l<130GeV)' in labels, labels
assert all(t in labels for t in ('50', '100', '0', '80')), labels
assert not any('Some prose' in l or 'Figure 3' in l for l in labels), labels  # the caption and text above stay out

scatter = page
# 2. A page of ordinary text, rules and a table is no figure.
doc = pymupdf.open()
page = doc.new_page()
for i in range(40):
    text(page, 72, 72 + 14 * i, 'A line of ordinary running prose that goes on across the page for a while.', 10)
page.draw_line((72, 40), (520, 40))
page.draw_rect((72, 700, 300, 760))
assert figure_text.figure_areas(pdfengine.open(stream=doc.tobytes())[0]) == []

# 3. The pipeline helper adds the labels the page text does not already hold, and only those.
with tempfile.TemporaryDirectory() as tmp:
    reasons, regions = [], []
    content = pdf_pipeline.add_figure_text(scatter, 1, Path(tmp), 'Body text.\n\n80\n\n60', [], reasons, regions, None)
    assert 'Text inside the figure' in content, content
    squashed = content.replace(' ', '')
    assert '-Bkg(120<m4l<130GeV)' in squashed and '-m34[GeV]' in squashed and '-m12[GeV]' in squashed, content
    assert '\n- 80\n' not in content and '\n- 60\n' not in content, content  # lines the page already has are not repeated
    assert pdf_pipeline.FIGURE_REASON in reasons, reasons

# 4. A figure whose labels are outlined shapes (no text layer) is read by OCR; rotated titles from a turned reading.
doc, page = build(show_text=False)
pdf = pdfengine.open(stream=doc.tobytes())
page = pdf[0]
area = figure_text.figure_areas(page)[0]
outlined = page
assert figure_text.word_count(page, area) < figure_text.OUTLINED_WORDS


def box(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


result = [(box(10, 200, 20, 9), 'Time (s)', .95), (box(10, 20, 20, 9), '0.5', .9), (box(10, 5, 20, 9), 'Merger', .9),
          (box(2, 40, 9, 60), 'Velocity (c)', .9), (box(60, 20, 20, 9), 'junk', .2)]
labels = figure_text.ocr_labels(result)
assert labels == ['Merger', '0.5', 'Time (s)', 'Velocity (c)'], labels  # top to bottom, tall narrow boxes last, low scores dropped

with tempfile.TemporaryDirectory() as tmp:
    from PIL import Image
    picture = str(Path(tmp) / 'p.png')
    Image.new('RGB', (200, 100), 'white').save(picture)
    turned = []

    def read(path):
        turned.append(path)
        return ([(box(5, 5, 50, 10), 'Separation (Rs)', .9), (box(5, 30, 50, 10), 'Separation', .9),
                 (box(5, 50, 50, 10), '0.45', .9), (box(5, 70, 50, 10), 'Time (s)', .9)], 0)
    extra = figure_text.sideways_labels(read, picture, ['Time (s)'])
assert len(turned) == 2
assert extra == ['Separation (Rs)'], extra  # shorter reading, numbers and labels already found are dropped

# 5. The block lands on the page through the pipeline helper, with OCR stubbed.
with tempfile.TemporaryDirectory() as tmp:
    reasons, regions = [], []
    stub = lambda path: ([(box(10, 10, 30, 9), 'Inspiral', .9), (box(10, 40, 30, 9), 'Merger', .9),
                          (box(10, 80, 30, 9), 'Time (s)', .9)], 0)
    content = pdf_pipeline.add_figure_text(page, 1, Path(tmp), 'Body text.', [], reasons, regions, lambda: stub)
    assert '- Inspiral' in content and '- Time (s)' in content, content
    assert pdf_pipeline.FIGURE_OCR_REASON in reasons and regions, (reasons, regions)
# 6. A matplotlib line plot (born-digital): legend with a subscript, rotated title with a superscript, ticks, title.
try:
    import io
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
except ImportError:
    plt = None
if plt:
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1, 2, 3], [0, 1, 4, 9], label='Observed $m_{4l}$ (GeV)')
    ax.plot([0, 1, 2, 3], [0, 2, 3, 5], label='Expected')
    ax.set_xlabel('Time (s)')
    ax.set_ylabel('Strain ($10^{-21}$)')
    ax.legend()
    ax.set_title('Fit result')
    buffer = io.BytesIO()
    fig.savefig(buffer, format='pdf')
    plt.close(fig)
    plot = pdfengine.open(stream=buffer.getvalue())[0]
    areas = figure_text.figure_areas(plot)
    assert len(areas) == 1, areas
    labels = [l.replace(' ', '') for l in figure_text.figure_labels(plot, areas[0])]
    for wanted in ('ObservedM4l(GeV)'.replace('M', 'm'), 'Expected', 'Time(s)', 'Strain(10\u221221)', 'Fitresult', '0.5', '3.0'):
        assert wanted in labels, (wanted, labels)

# 7. Two panels side by side under one backdrop are read one after the other, each with its own labels, and two
# same-size labels standing close together are not glued into one.
doc = pymupdf.open()
page = doc.new_page()
page.draw_rect((60, 90, 560, 290), color=(.9, .9, .9))  # a backdrop spanning both panels
for dx, name in ((0, 'Alpha'), (260, 'Beta')):
    page.draw_line((100 + dx, 260), (100 + dx, 100), width=.8)
    page.draw_line((100 + dx, 260), (240 + dx, 260), width=.8)
    for i in range(30):
        page.draw_circle((104 + dx + 4 * i, 250 - 4 * i), 1.5, fill=(.2, .4, .8))
    for i in range(5):
        page.draw_line((96 + dx, 260 - 30 * i), (100 + dx, 260 - 30 * i))
        text(page, 78 + dx, 263 - 30 * i, '%d' % (10 * i + (5 if dx else 0)))
        text(page, 94 + dx + 30 * i, 274, '%d' % (i + (100 if dx else 0)))
    text(page, 110 + dx, 120, 'Legend ' + name)
    text(page, 130 + dx, 180, 'DenseNet-201')
    text(page, 130 + 60 + dx, 180, 'ResNet-101')  # starts 2 points after the previous word ends
pdf = pdfengine.open(stream=doc.tobytes())
page = pdf[0]
areas = figure_text.figure_areas(page)
assert len(areas) == 2, areas
areas.sort()
first = figure_text.figure_labels(page, areas[0], areas)
second = figure_text.figure_labels(page, areas[1], areas)
assert 'Legend Alpha' in first and 'Legend Beta' not in first, first
assert 'Legend Beta' in second and 'Legend Alpha' not in second, second
assert '45' not in first and '40' not in second and '100' not in first and '4' not in second, (first, second)
assert 'DenseNet-201' in first and 'ResNet-101' in first and not any('DenseNet-201 ResNet' in l for l in first), first
assert sum(l == 'Legend Alpha' for l in first + second) == 1  # nothing listed twice

# 8. The turned readings run only when the upright one hints at sideways text (a tall box or a weak reading).
assert not figure_text.wants_turned_reads([(box(5, 5, 50, 10), 'Time (s)', .95), (box(5, 30, 40, 10), '0.45', .9)])
assert figure_text.wants_turned_reads([(box(5, 5, 50, 10), 'Time (s)', .95), (box(2, 40, 9, 60), 'Velocity', .9)])
assert figure_text.wants_turned_reads([(box(5, 5, 50, 10), 'Tmie', .5)])
assert not figure_text.wants_turned_reads([])
with tempfile.TemporaryDirectory() as tmp:
    calls = []

    def counting(path):
        calls.append(path)
        return ([(box(10, 10, 30, 9), 'Inspiral', .95), (box(10, 40, 30, 9), 'Merger', .95)], 0)
    pdf_pipeline.add_figure_text(outlined, 1, Path(tmp), 'Body text.', [], [], [], lambda: counting)
    assert len(calls) == 1, calls  # a clean upright reading is not read again turned
print('figure text checks passed')
