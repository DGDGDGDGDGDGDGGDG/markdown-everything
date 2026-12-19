"""Stacked fractions are listed only when nothing about them is doubtful; look-alikes stay as they are."""
from pathlib import Path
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


def centred(page, middle, y, value, size=13):
    text(page, middle - pymupdf.get_text_length(value, fontname='tiro', fontsize=size) / 2, y, value, size)


def line(page, x0, y0, x1, y1):
    page.draw_line((x0, y0), (x1, y1), width=.6)


def fraction(page, middle, y, top, bottom, width=40, size=13):
    """A bar at height y with text centred above and below it."""
    centred(page, middle, y - size * .35, top, size)
    line(page, middle - width / 2, y, middle + width / 2, y)
    centred(page, middle, y + size * 1.05, bottom, size)


def read(build):
    doc = pymupdf.open()
    page = doc.new_page()
    build(page)
    return structure.stacked_fractions(page)


def frac(top, bottom):
    return f'({top})/({bottom})'


def expect(name, build, *wanted):
    """Each listed fraction ends with the wanted (top)/(bottom); a label before it is allowed."""
    got = read(build)
    assert len(got) == len(wanted) and all(g.endswith(w) for g, w in zip(got, wanted)), (name, got, wanted)


# Fractions that must be rebuilt.
expect('display', lambda p: (text(p, 72, 148, 'P(A) ='), fraction(p, 145, 143, '29', '761')),
       frac('29', '761'))


def pair(p):
    fraction(p, 120, 143, '1', '2', 16)
    text(p, 140, 148, '+')
    fraction(p, 170, 143, '3', '4', 16)


got = read(pair)
assert len(got) == 2 and got[0].endswith(frac('1', '2')) and got[1].endswith(frac('3', '4')), got


def inline(p):
    end = text(p, 72, 200, 'The chance is')
    fraction(p, end + 14, 196, '1', '4', 9, 9)
    text(p, end + 24, 200, 'for each face.')


expect('inside a sentence', inline, frac('1', '4'))
expect('letters and operators', lambda p: fraction(p, 150, 143, 'a + b', '2'), frac('a + b', '2'))


def powers(p):
    text(p, 134, 137, 'x')
    text(p, 141, 131, '2', 8)
    line(p, 128, 141, 152, 141)
    centred(p, 140, 155, '5')


expect('power in the numerator', powers, frac('x<sup>2</sup>', '5'))


def filled(p):
    centred(p, 145, 138, '7')
    p.draw_rect(pymupdf.Rect(137, 142.7, 153, 143.3), color=None, fill=(0, 0, 0))
    centred(p, 145, 157, '9')


expect('bar drawn as a thin rectangle', filled, frac('7', '9'))


# Look-alikes that must stay as they are.
def underlined_heading(p):
    end = text(p, 72, 100, 'Section 2')
    line(p, 72, 101.5, end, 101.5)
    text(p, 72, 117, 'The results are listed below for every group.')


def centred_underlined_title(p):
    centred(p, 297, 100, '2024')
    line(p, 283, 101.5, 311, 101.5)
    centred(p, 297, 117, '2025')


def underlined_word_in_prose(p):
    text(p, 72, 100, 'Choose 12 of the items')
    start = 72 + pymupdf.get_text_length('Choose ', fontname='tiro', fontsize=13)
    line(p, start, 101.5, start + 13, 101.5)
    text(p, start, 116, '15')


def table(p):
    for r, row in enumerate([('10', '20'), ('30', '40'), ('50', '60')]):
        for c, value in enumerate(row):
            text(p, 80 + 60 * c, 140 + 22 * r, value)
    for r in range(4):
        line(p, 72, 124 + 22 * r, 192, 124 + 22 * r)
    for c in range(3):
        line(p, 72 + 60 * c, 124, 72 + 60 * c, 190)


def one_column_table(p):
    for r, value in enumerate(['10', '30', '50']):
        centred(p, 100, 140 + 22 * r, value)
    for r in range(4):
        line(p, 80, 124 + 22 * r, 120, 124 + 22 * r)


def section_divider(p):
    centred(p, 297, 138, '3')
    line(p, 72, 143, 523, 143)
    centred(p, 297, 158, '4')


def footnote_rule(p):
    text(p, 72, 600, 'as was shown in the earlier study of 2019.')
    line(p, 72, 606, 190, 606)
    text(p, 72, 620, '1 Smith and others.', 9)


def header_rule(p):
    centred(p, 100, 28, '7', 9)
    line(p, 85, 32, 115, 32)
    centred(p, 100, 44, '8', 9)


def struck_through(p):
    centred(p, 145, 138, '29')
    centred(p, 145, 158, '761')
    line(p, 130, 134, 160, 134)


def sample_mean(p):
    text(p, 72, 160, 'x')
    line(p, 72, 151, 79, 151)
    text(p, 82, 160, '= 4')


def square_root(p):
    centred(p, 145, 120, 'value')
    line(p, 135, 143, 160, 143)
    line(p, 130, 152, 135, 143)
    line(p, 127, 150, 130, 152)
    centred(p, 147, 155, '2x')


def column_sum(p):
    for y, value in [(100, '340'), (116, '125'), (141, '465')]:
        centred(p, 145, y, value)
    line(p, 130, 123, 160, 123)


def two_line_sum(p):
    centred(p, 145, 138, '+125')
    line(p, 130, 143, 160, 143)
    centred(p, 145, 158, '465')


def wide_rule(p):
    centred(p, 145, 138, '15', 12)
    line(p, 122, 143, 168, 143)
    centred(p, 145, 158, '40', 12)


def account_rows(p):
    text(p, 72, 138, 'Sales')
    centred(p, 450, 138, '1,200')
    line(p, 430, 143, 470, 143)
    text(p, 72, 158, 'Total')
    centred(p, 450, 158, '3,400')


def big_symbol(p):
    text(p, 130, 141, '\u222b', 22)
    text(p, 142, 138, 'x')
    line(p, 128, 143, 162, 143)
    centred(p, 145, 157, '2')


def set_braces(p):
    fraction(p, 145, 143, '{2,4}', '{1,2,3}', 50)


def chart_axis(p):
    line(p, 100, 100, 100, 200)
    line(p, 100, 200, 260, 200)
    centred(p, 180, 195, '40')
    centred(p, 180, 214, '2020')


def diagram(p):
    fraction(p, 145, 143, '1', '2', 30)
    line(p, 160, 143, 200, 110)


def boxes_joined(p):
    p.draw_rect(pymupdf.Rect(120, 125, 170, 143), width=.6)
    centred(p, 145, 138, '1')
    centred(p, 145, 158, '2')


def answer_blanks(p):
    for y in (143, 165):
        centred(p, 145, y - 5, '5')
        line(p, 125, y, 165, y)
        centred(p, 145, y + 14, '6')


def words_around_rule(p):
    fraction(p, 145, 143, 'Total', 'Marks', 50)


def nested(p):
    centred(p, 145, 120, '1')
    line(p, 138, 124, 152, 124)
    centred(p, 145, 137, '2')
    line(p, 125, 143, 165, 143)
    centred(p, 145, 158, '3')


def summary_box(p):
    # Smaller labels set apart on both sides of a figure over a line are a summary box, not a fraction.
    fraction(p, 150, 143, '42', '50')
    text(p, 100, 139, 'Won', 9)
    text(p, 100, 158, 'Lost', 9)
    text(p, 178, 139, 'games', 9)
    text(p, 178, 158, 'games', 9)


for build in (summary_box, underlined_heading, centred_underlined_title, underlined_word_in_prose, table, one_column_table,
              section_divider, footnote_rule, header_rule, struck_through, sample_mean, square_root,
              column_sum, two_line_sum, wide_rule,
              account_rows, big_symbol, set_braces, chart_axis, diagram, boxes_joined, answer_blanks, words_around_rule, nested):
    expect(build.__name__, build)

# The pipeline lists the fraction, flags the page and keeps the page's own words.
with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    doc = pymupdf.open()
    page = doc.new_page()
    text(page, 72, 148, 'P(A) =')
    fraction(page, 145, 143, '29', '761')
    doc.save(folder / 'f.pdf')
    subprocess.run([sys.executable, str(ROOT / 'pdf_pipeline.py'), str(folder / 'f.pdf'), str(folder / 'out')],
                   check=True, capture_output=True)
    record = __import__('json').loads((folder / 'out' / 'pages.json').read_text(encoding='utf-8'))[0]
    assert 'P(A) = (29)/(761)' in record['markdown'], record['markdown']
    assert record['flags'], record['flags']
    assert '29' in record['text'] and '761' in record['text'], record['text']
    assert any(note.startswith('Stacked fraction') for note in record['notes']), record['notes']

print('Fraction checks passed.')
