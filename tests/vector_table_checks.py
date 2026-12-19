"""Tables found from drawn rules: word tables between rules, spanning and multi-line headings, row groups, merged
heading cells in a grid, and a grid the first reading wrote one column at a time. Constructed pages; none is held out."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import pdf_pipeline  # noqa: E402
import structure  # noqa: E402


def page_with(draw):
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=500)
    draw(page)
    return doc.tobytes()


def text(page, x, y, value, size=10):
    page.insert_text((x, y), value, fontsize=size, fontname='helv')


def tables_of(draw):
    return structure.checked_tables(pdfengine.open(stream=page_with(draw))[0])[0]


def rule(page, y):
    page.draw_line((80, y), (400, y), width=.8)


# 1. Word table between three rules (no figures).
def animals(page):
    for y in (100, 120, 190):
        rule(page, y)
    for x, v in ((90, 'Animal'), (200, 'Habitat'), (320, 'Diet')):
        text(page, x, 114, v)
    for i, row in enumerate((('Lion', 'Savanna', 'Carnivore'), ('Panda', 'Forest', 'Herbivore'), ('Otter', 'River', 'Fish eater'))):
        for x, v in zip((90, 200, 320), row):
            text(page, x, 140 + 20 * i, v)


t = tables_of(animals)
assert len(t) == 1 and t[0]['header'] == ['Animal', 'Habitat', 'Diet'] and t[0]['rows'][2] == ['Otter', 'River', 'Fish eater'], t


# 2. A heading over two columns is repeated over both; a two-line heading is joined.
def spanning(page):
    for y in (100, 140, 200):
        rule(page, y)
    text(page, 90, 112, 'Model')
    text(page, 192, 112, 'Accuracy (percent)')
    text(page, 330, 120, 'Speed')
    text(page, 190, 133, 'Top-1')
    text(page, 235, 133, 'Top-5')
    page.draw_line((190, 118), (310, 118), width=.4)
    for i, row in enumerate((('Alpha', '71.2', '90.1', '14'), ('Bravo', '74.8', '92.3', '22'), ('Charlie', '78.5', '94.0', '31'))):
        for x, v in zip((90, 190, 235, 340), row):
            text(page, x, 160 + 15 * i, v)


t = tables_of(spanning)
assert t and t[0]['header'][1:3] == ['Accuracy (percent) Top-1', 'Accuracy (percent) Top-5'], t


# 3. A grid whose heading cell spans two columns and whose second heading row has the sub-headings.
def merged(page):
    xs = (80, 180, 280, 380)
    for y in (100, 120, 140, 160, 180):
        page.draw_line((80, y), (380, y), width=.8)
    for x in xs:
        page.draw_line((x, 100), (x, 180), width=.8)
    page.draw_line((180, 120), (380, 120), color=(1, 1, 1), width=1.4)
    text(page, 90, 114, 'Method')
    text(page, 190, 114, 'Score')
    text(page, 190, 134, 'Dev')
    text(page, 290, 134, 'Test')
    for i, row in enumerate((('Baseline', '55.1', '54.9'), ('Ours', '61.3', '60.8'))):
        for x, v in zip((90, 190, 290), row):
            text(page, x, 154 + 20 * i, v)


t = tables_of(merged)
assert t and t[0]['rows'][-1] == ['Ours', '61.3', '60.8'], t
assert structure.merged_header([['Method', 'Score', ''], ['', 'Dev', 'Test'], ['Baseline', '55.1', '54.9']])[0] == ['Method', 'Score Dev', 'Score Test']
assert structure.merged_header([['A', 'B'], ['1', '2'], ['3', '4']]) == [['A', 'B'], ['1', '2'], ['3', '4']]


# 3b. A ruled table with a blank top-left corner: the row of labels under the headings is data, not heading.
def corner(page):
    xs = (80, 180, 280, 380)
    for y in (100, 120, 140, 160, 180):
        page.draw_line((80, y), (380, y), width=.8)
    for x in xs:
        page.draw_line((x, 100), (x, 180), width=.8)
    text(page, 190, 114, 'Python')
    text(page, 290, 114, 'Java')
    for i, row in enumerate((('Typing', 'Dynamic', 'Static'), ('Speed', 'Slower', 'Faster'), ('Style', 'Terse', 'Verbose'))):
        for x, v in zip((90, 190, 290), row):
            text(page, x, 134 + 20 * i, v)


t = tables_of(corner)
assert t and t[0]['header'] == ['', 'Python', 'Java'] and t[0]['rows'][0] == ['Typing', 'Dynamic', 'Static'], t
assert structure.merged_header([['', 'Python', 'Java'], ['Typing', 'Dynamic', 'Static'], ['Speed', 'Slower', 'Faster']])[1] == ['Typing', 'Dynamic', 'Static']


# 4. A row label over several lines is one row per line, label repeated; a wrapped cell stays one cell.
def groups(page):
    for y in (100, 120, 220):
        rule(page, y)
    for x, v in ((90, 'Group'), (170, 'Item'), (300, 'Value')):
        text(page, x, 114, v)
    lines = [('Fruit', 'Apple', '5'), ('', 'Pear', '7'), ('', 'Plum', '9'), ('Veg', 'Leek', '2'), ('', 'Kale', '4')]
    for i, row in enumerate(lines):
        for x, v in zip((90, 170, 300), row):
            if v:
                text(page, x, 138 + 14 * i, v)


t = tables_of(groups)
assert t and ['Fruit', 'Pear', '7'] in t[0]['rows'] and ['Veg', 'Kale', '4'] in t[0]['rows'], t


# 5. A grid read one column at a time by the first reader is rebuilt, so its words are not left loose beside the table.
def zebra(page):
    text(page, 80, 60, 'Intro text of the page that sits above the table and goes on for a while.')
    for i in range(5):
        page.draw_rect((80, 100 + 20 * i, 320, 120 + 20 * i), color=None, fill=(.85, .85, .85) if i % 2 == 0 else (1, 1, 1))
        page.draw_line((80, 120 + 20 * i), (320, 120 + 20 * i), width=.5)
    rows = (('Region', 'Sales', 'Growth'), ('North', '120', '4.5'), ('South', '98', '2.1'), ('East', '143', '7.8'), ('West', '77', '-1.2'))
    for i, row in enumerate(rows):
        for x, v in zip((90, 170, 250), row):
            text(page, x, 114 + 20 * i, v)


with tempfile.TemporaryDirectory() as folder:
    pdf = Path(folder) / 'z.pdf'
    pdf.write_bytes(page_with(zebra))
    out = Path(folder) / 'out'
    pdf_pipeline.extract_pdf(pdf, out)
    content = next(out.glob('*.md')).read_text(encoding='utf-8') if list(out.glob('*.md')) else ''
    pages = list(Path(folder).rglob('*.md'))
    body = '\n'.join(p.read_text(encoding='utf-8') for p in pages if 'first-reading' not in p.name)
    import re
    squashed = re.sub(r' +', ' ', body)
    assert '| North | 120 | 4.5 |' in squashed, body
    assert squashed.count('North') == 1, body  # not once as a loose word and again in a grid
print('vector table checks passed')
