"""Formula pieces the fraction reading used to give up on: words over words, fractions in table cells,
one level of nesting, and sums, products and limits with their limits printed below and above the sign.
Each has look-alikes that must stay as they are."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure  # noqa: E402


def text(page, x, y, value, size=13):
    page.insert_text((x, y), value, fontsize=size, fontname='tiro')
    return x + pymupdf.get_text_length(value, fontname='tiro', fontsize=size)


def width(value, size=13):
    return pymupdf.get_text_length(value, fontname='tiro', fontsize=size)


def centred(page, middle, y, value, size=13):
    text(page, middle - width(value, size) / 2, y, value, size)


def line(page, x0, y0, x1, y1):
    page.draw_line((x0, y0), (x1, y1), width=.6)


def fraction(page, middle, y, top, bottom, bar=None, size=13):
    """A bar at height y with text centred above and below it, as TeX sets a display fraction."""
    bar = bar or max(width(top, size), width(bottom, size)) + 2
    centred(page, middle, y - size * .35, top, size)
    line(page, middle - bar / 2, y, middle + bar / 2, y)
    centred(page, middle, y + size * 1.05, bottom, size)


def page_with(build):
    doc = pymupdf.open()
    page = doc.new_page()
    build(page)
    return doc, page


def fractions(build):
    doc, page = page_with(build)
    return structure.stacked_fractions(page)


def operators(build):
    doc, page = page_with(build)
    return structure.operator_limits(page)


def large_symbol_page(codes, extra=None):
    """A page that draws characters in a font named CMEX10 with no Unicode map, as TeX's large-symbol font is."""
    doc = pymupdf.open()
    page = doc.new_page()
    if extra:
        extra(page)
    font = doc.get_new_xref()
    doc.update_object(font, '<< /Type /Font /Subtype /Type1 /BaseFont /CMEX10 >>')
    page.insert_text((0, 0), ' ', fontsize=1, fontname='tiro')  # makes sure the page has a font dictionary
    resources = doc.xref_get_key(page.xref, 'Resources')
    if resources[0] == 'xref':
        holder = int(resources[1].split()[0])
        doc.xref_set_key(holder, 'Font/FX', f'{font} 0 R')
    else:
        doc.xref_set_key(page.xref, 'Resources/Font/FX', f'{font} 0 R')
    stream = ''.join(f'BT /FX 13 Tf {x} {page.rect.height - y} Td <{code:02x}> Tj ET\n' for x, y, code in codes)
    contents = doc.get_new_xref()
    doc.update_object(contents, '<< >>')
    doc.update_stream(contents, stream.encode())
    existing = doc.xref_get_key(page.xref, 'Contents')
    parts = existing[1].strip('[]').split() if existing[0] == 'array' else existing[1].split()
    doc.xref_set_key(page.xref, 'Contents', '[' + ' '.join(parts) + f' {contents} 0 R]')
    return doc, doc[0]


# 1. TeX's large-symbol font.
def sum_limits(p):
    centred(p, 106, 124, 'n', 9)
    centred(p, 106, 162, 'i=1', 9)
    text(p, 116, 146, 'x')
    text(p, 116 + width('x'), 149, 'i', 9)
    text(p, 130, 146, '= 10')


doc, page = large_symbol_page([(99, 146, 0x58)], sum_limits)
assert [w[4] for w in structure.page_words(page) if w[4] in ('X', '∑')] == ['∑'], structure.page_words(page)
got = structure.operator_limits(page)
assert got == ['∑<sub>i=1</sub><sup>n</sup> x<sub>i</sub> = 10'], got
# A product with only its lower limit.
doc, page = large_symbol_page([(99, 146, 0x59)],
                              lambda p: (centred(p, 106, 162, 'k=1', 9), text(p, 116, 146, 'p')))
assert structure.operator_limits(page)[0].startswith('∏<sub>k=1</sub> p'), structure.operator_limits(page)


# 2. Limits under words.
def limit(p):
    text(p, 100, 150, 'lim')
    centred(p, 100 + width('lim') / 2, 160, 'n→∞', 8)
    text(p, 100 + width('lim') + 4, 150, 'a = 0')


got = operators(limit)
assert len(got) == 1 and got[0].startswith('lim<sub>n') and got[0].endswith('a = 0'), got


def max_in_prose(p):
    text(p, 72, 150, 'Take the max of the values in each group, then add them.')
    text(p, 72, 160, 'Small print that runs on for the whole width of this caption line here.', 8)


def max_with_footnote(p):
    end = text(p, 72, 150, 'the max')
    text(p, end + 30, 150, 'value')
    text(p, 300, 170, 'n = 4', 8)


for build in (max_in_prose, max_with_footnote):
    assert operators(build) == [], (build.__name__, operators(build))


# 3. Words over words, only beside a relation sign.
def rate(p):
    end = text(p, 72, 148, 'rate =')
    fraction(p, end + 40, 143, 'distance', 'time')


def conditional(p):
    end = text(p, 72, 148, 'P(A | B) =')
    fraction(p, end + 6 + width('number of outcomes in A and B') / 2, 143, 'number of outcomes in A and B', 'number of outcomes in B')


got = fractions(rate)
assert len(got) == 1 and got[0].endswith('(distance)/(time)'), got
got = fractions(conditional)
assert len(got) == 1 and got[0].endswith('(number of outcomes in A and B)/(number of outcomes in B)'), got


def words_no_relation(p):
    end = text(p, 72, 148, 'see')
    fraction(p, end + 60, 143, 'distance', 'time')


def heading_over_subtitle(p):
    centred(p, 297, 100, 'Introduction to Probability')
    line(p, 297 - width('Introduction to Probability') / 2, 103, 297 + width('Introduction to Probability') / 2, 103)
    centred(p, 297, 118, 'Week three notes')


for build in (words_no_relation, heading_over_subtitle):
    assert fractions(build) == [], (build.__name__, fractions(build))


# 4. One level of nesting, set as TeX sets a/b + 1 over c (the small fraction in script size).
def nested(p):
    end = text(p, 72, 150, 'y =')
    left = end + 12
    centred(p, left + 4, 136, 'a', 9)
    line(p, left, 138, left + 8, 138)
    centred(p, left + 4, 145, 'b', 9)
    text(p, left + 11, 141.5, '+ 1')
    line(p, left - 2, 146, left + 11 + width('+ 1') + 1, 146)
    centred(p, (left - 2 + left + 11 + width('+ 1') + 1) / 2, 159, 'c')


got = fractions(nested)
assert len(got) == 1 and got[0].endswith('((a)/(b) + 1)/(c)'), got


# 5. Fractions in table cells.
def grid(p, cells, build):
    """A table drawn as one box per cell, as office programs export it."""
    for r, row in enumerate(cells):
        for c, value in enumerate(row):
            p.draw_rect(pymupdf.Rect(72 + 90 * c, 100 + 36 * r, 162 + 90 * c, 136 + 36 * r), width=.6)
            build(p, 72 + 90 * c + 45, 100 + 36 * r + 18, value)


def cell(p, middle, y, value):
    if isinstance(value, tuple):
        fraction(p, middle, y, *value, bar=14, size=11)
    else:
        centred(p, middle, y + 4, value, 11)


def fraction_table(p):
    grid(p, [['Event', 'Chance'], ['Red', ('1', '4')], ['Blue', ('3', '8')]], cell)


def underlined_cell(p):
    def build(p, middle, y, value):
        if value == 'pair':
            centred(p, middle, y - 2, '120', 11)
            line(p, middle - 10, y - 0.5, middle + 10, y - 0.5)
            centred(p, middle, y + 11, '45', 11)
        else:
            centred(p, middle, y + 4, value, 11)
    grid(p, [['Item', 'Cost'], ['Pens', 'pair'], ['Ink', '30']], build)


doc, page = page_with(fraction_table)
tables = structure.checked_tables(page)[0]
assert len(tables) == 1 and tables[0]['rows'] == [['Red', '(1)/(4)'], ['Blue', '(3)/(8)']], tables
assert tables[0]['fractions'] == 2, tables
doc, page = page_with(underlined_cell)
tables = structure.checked_tables(page)[0]
assert all('/' not in c for t in tables for row in t['rows'] for c in row), tables

# The pipeline flags the page and writes the sum with its limits.
with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    doc, page = large_symbol_page([(99, 146, 0x58)], sum_limits)
    doc.save(folder / 's.pdf')
    subprocess.run([sys.executable, str(ROOT / 'pdf_pipeline.py'), str(folder / 's.pdf'), str(folder / 'out')],
                   check=True, capture_output=True)
    record = json.loads((folder / 'out' / 'pages.json').read_text(encoding='utf-8'))[0]
    assert '∑<sub>i=1</sub><sup>n</sup>' in record['markdown'], record['markdown']
    assert 'formula' in record['flags'], record['flags']
    assert any(note.startswith('Sum, product or limit') for note in record['notes']), record['notes']

print('Formula checks passed.')
