"""Chart labels are listed by kind (axis values, categories, value labels, legend) instead of one jumbled run, and
look-alikes (prose, captions, tables, shaded rows) get no chart list. Pages and OCR results are constructed here;
none is a held-out page."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402
import pdf_pipeline  # noqa: E402

BLUE, ORANGE = (.2, .4, .8), (.9, .5, .1)


def text(page, x, y, value, size=9):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def bar_chart(page, cats, series, ticks=(0, 20, 40, 60), legend=None, title='Revenue (USD millions)', top=120):
    """Vertical bars in groups: series is [(colour, [values])]; returns nothing, draws at y 120..300."""
    base = top + 180
    page.draw_line((100, base), (100, top), width=.8)
    page.draw_line((100, base), (430, base), width=.8)
    for i, tick in enumerate(ticks):
        y = base - i * 60
        page.draw_line((96, y), (100, y))
        text(page, 82 if len(str(tick)) == 2 else 88, y + 3, str(tick))
    width = 18
    for c, name in enumerate(cats):
        x = 115 + c * 80
        for s, (colour, values) in enumerate(series):
            h = values[c] * 3
            left = x + s * (width + 2)
            page.draw_rect((left, base - h, left + width, base), fill=colour)
            text(page, left + 3, base - h - 4, str(values[c]))
        text(page, x + 8, base + 14, name)
    text(page, 150, base + 40, title)
    for i, (name, colour) in enumerate(legend or []):
        page.draw_rect((445, top + 20 + 20 * i, 455, top + 30 + 20 * i), fill=colour)
        text(page, 460, top + 29 + 20 * i, name)


def made(build):
    doc = pymupdf.open()
    page = doc.new_page()
    build(page)
    return doc, page


# 1. One series: each kind of label gets its own line, and values are paired with their category.
doc, page = made(lambda p: (text(p, 72, 80, 'Figure 1. Quarterly revenue by region', 12),
                            bar_chart(p, ['Q1', 'Q2', 'Q3', 'Q4'], [(BLUE, [34, 52, 41, 58])]),
                            text(p, 72, 400, 'Revenue grew in every quarter except the third, as discussed in section 4.')))
charts = structure.chart_labels(page)
assert len(charts) == 1, charts
lines = charts[0]
assert '- Vertical axis values, top to bottom: 60, 40, 20, 0' in lines, lines
assert '- Horizontal axis labels, left to right: Q1, Q2, Q3, Q4' in lines, lines
assert '- Value labels on the chart, left to right: 34, 52, 41, 58' in lines, lines
assert '  - Q1: 34' in lines and '  - Q4: 58' in lines, lines
assert '- Other chart text: Revenue (USD millions)' in lines, lines
joined = '\n'.join(lines)
assert 'Figure 1' not in joined and 'Revenue grew' not in joined, joined  # the caption and prose stay out of the list

# 2. Two series: the legend is kept apart from the axis, and each value gets its series by bar colour.
doc, page = made(lambda p: bar_chart(p, ['2021', '2022', '2023'], [(BLUE, [30, 40, 50]), (ORANGE, [20, 35, 45])],
                                     legend=[('Exports', BLUE), ('Imports', ORANGE)]))
lines = structure.chart_labels(page)[0]
assert '- Legend (series): Exports; Imports' in lines, lines
assert '- Horizontal axis labels, left to right: 2021, 2022, 2023' in lines, lines
assert '  - 2021: Exports: 30, Imports: 20' in lines and '  - 2023: Exports: 50, Imports: 45' in lines, lines
assert not any('Exports' in l and 'Vertical' in l for l in lines)

# 3. Through the converter: the page gains one block, and the first extractor's text is not removed.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'chart.pdf'
    doc.save(path)
    pdf_pipeline.extract_pdf(path, Path(tmp) / 'out')
    body = (Path(tmp) / 'out' / 'extracted.md').read_text(encoding='utf-8')
    assert '[Chart labels on this page, sorted by kind; verify against the page]' in body, body
    assert '- Legend (series): Exports; Imports' in body
    import json
    record = json.loads((Path(tmp) / 'out' / 'pages.json').read_text(encoding='utf-8'))[0]
    assert any('chart labels sorted by kind' in r for r in record['reasons']), record['reasons']

# 4. Look-alikes that get no chart list.
def prose(page):
    text(page, 72, 80, 'Figure 3. Quarterly revenue by region', 12)
    for i in range(12):
        text(page, 72, 120 + 14 * i, 'Revenue rose by 34 percent in 2021 and by 52 percent in 2022, as shown above.')

def table(page):  # ruled table of numbers, with a header row
    for r in range(6):
        page.draw_line((72, 100 + r * 20), (400, 100 + r * 20))
        for c, value in enumerate(['Year', 'Sales', 'Cost', 'Profit'] if r == 0 else [str(2020 + r), str(100 + r), str(60 + r), str(40 + r)]):
            text(page, 80 + c * 80, 114 + r * 20, value)

def shaded(page):  # shaded table rows are wide bars stacked, not bars on one base
    for r in range(5):
        page.draw_rect((72, 100 + r * 22, 400, 120 + r * 22), fill=(.9, .9, .9) if r % 2 else (1, 1, 1))
        for c, value in enumerate(['Item', '10', '20', '30']):
            text(page, 80 + c * 80, 114 + r * 22, value)

def bullets(page):  # small filled squares as bullet points
    for r in range(4):
        page.draw_rect((72, 100 + r * 20, 80, 108 + r * 20), fill=(0, 0, 0))
        text(page, 90, 108 + r * 20, f'Point {r + 1} of the list: 12 34 56')

def underlines(page):  # one axis-like rule under a heading with numbers beside it
    text(page, 72, 100, 'Summary', 12)
    page.draw_line((72, 106), (300, 106))
    text(page, 72, 130, '10 20 30 40')

for build in (prose, table, shaded, bullets, underlines):
    doc, page = made(build)
    assert structure.chart_labels(page) == [], (build.__name__, structure.chart_labels(page))

# 5. A chart inside a picture, read by OCR: labels are sorted by kind (stand-in OCR boxes, no real engine).
def box(x, y, value, w=None, score=.6):
    w = w or 12 * len(value)
    return ([[x, y], [x + w, y], [x + w, y + 22], [x, y + 22]], value, score)

picture = [box(40, 30, '60 -', 36), box(40, 150, '40 -', 36), box(40, 270, '20 ', 36), box(40, 390, '0', 36),
           box(142, 171, '34'), box(292, 63, '52'), box(441, 131, '41'), box(592, 27, '58'),
           box(142, 430, 'Q1'), box(292, 430, 'Q2'), box(443, 430, 'Q3'), box(592, 430, 'Q4'),
           box(180, 480, 'Revenue (USD millions)'), box(700, 82, 'North')]
lines, prose_lines = structure.ocr_chart(picture)
assert '- Vertical axis values, top to bottom: 60, 40, 20, 0' in lines, lines
assert '- Horizontal axis labels, left to right: Q1, Q2, Q3, Q4' in lines, lines
assert '  - Q3: 41' in lines, lines
assert '- Other chart text: Revenue (USD millions); North' in lines or '- Other chart text: North; Revenue (USD millions)' in lines, lines
# Low-scoring short labels count only inside a chart: the same scores on prose are dropped as before.
assert structure.ocr_chart([box(10, 10 + 30 * i, w, score=.6) for i, w in enumerate(['one two', 'three', 'four five', 'six'])]) == ([], [])
# A grid of labels is a table, not a chart.
grid = [box(40 + 150 * c, 30 + 40 * r, value) for r, row in enumerate([['Year', 'Sales', 'Cost'], ['2021', '100', '60'], ['2022', '110', '65'], ['2023', '120', '70']])
        for c, value in enumerate(row)]
assert structure.ocr_chart(grid) == ([], [])
# Prose beside a chart is handed back as plain lines, not put among the labels.
lines, prose_lines = structure.ocr_chart(picture + [box(20, 600, 'Revenue grew in every quarter except the third, as discussed.', 700)])
assert prose_lines == ['Revenue grew in every quarter except the third, as discussed.'] and 'Revenue grew' not in '\n'.join(lines)

print('chart label checks passed')
