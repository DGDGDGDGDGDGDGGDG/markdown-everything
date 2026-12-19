"""Split exponents, stacked fractions and prose columns, with look-alikes left alone."""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure


def run(page, text, point, size=12):
    page.insert_text(point, text, fontsize=size)
    return pymupdf.Point(point[0] + pymupdf.get_text_length(text, fontsize=size), point[1])


doc = pymupdf.open()
# An exponent high enough that PDF extraction cuts the line in two at it.
page = doc.new_page()
end = run(page, 'The number of outcomes is n', (72, 100))
end = run(page, '7', (end.x, 94), 7)
run(page, ' in total.', (end.x, 100))
lines = structure.superscript_lines(page)
assert lines == ['The number of outcomes is n<sup>7</sup> in total.'], lines
assert 'is n7 in total.' in structure.page_text(page, [])[0], structure.page_text(page, [])[0]
marked = structure.mark_in_place('The number of outcomes is n7 in total.\nOther', lines)
assert marked == 'The number of outcomes is n<sup>7</sup> in total.\nOther', marked
# A subscript the first extractor read onto its own line goes back where it belongs.
marked = structure.mark_in_place('We pick a from the list.\n\n3\n37', ['We pick a<sub>3</sub> from the list.'])
assert marked == 'We pick a<sub>3</sub> from the list.\n\n37', marked
# Comparison signs stay as written, and a line that appears twice is not guessed at.
assert structure.mark_in_place('x > 10', ['x &gt; 1<sup>0</sup>']) == 'x > 1<sup>0</sup>'
assert structure.mark_in_place('a2\na2', ['a<sup>2</sup>']) == 'a2\na2'
# Small raised words after a word, such as a label, are not an exponent.
page = doc.new_page()
end = run(page, 'Chapter', (72, 100))
run(page, 'revised 2026 edition', (end.x, 94), 7)
assert not any('<sup>' in line for line in structure.superscript_lines(page))

# A fraction is reported; underlined headings and ruled table rows are not.
page = doc.new_page()
run(page, 'P(A) =', (72, 165))
run(page, '37', (135, 155))
run(page, '481', (132, 175))
page.draw_line((128, 160), (158, 160))
run(page, 'Heading', (72, 300))
page.draw_line((72, 303), (118, 303))
run(page, 'the body text that follows the heading', (72, 316))
for y in (400, 420, 440):
    page.draw_line((72, y), (200, y))
run(page, '12', (120, 415))
run(page, '34', (120, 435))
assert structure.stacked_fractions(page) == ['P(A) = (37)/(481)'], structure.stacked_fractions(page)

joined = structure.join_fractions('Title\n37\nP(A) =\n481\nEnd', ['P(A) = (37)/(481)'])
assert joined == 'Title\nP(A) = (37)/(481)\nEnd', joined
assert structure.join_fractions('37\nother\n481', ['(37)/(481)']) == '37\nother\n481'

# A rounded box in a diagram is not a fraction rule.
page = doc.new_page()
run(page, '00', (100, 95))
run(page, '01', (100, 112))
shape = page.new_shape()
shape.draw_line((96, 100), (118, 100))
shape.draw_curve((118, 100), (124, 100), (124, 106))
shape.finish()
shape.commit()
assert structure.stacked_fractions(page) == [], structure.stacked_fractions(page)

page = doc.new_page()
end = run(page, 'so it is ', (72, 100), 11)
run(page, '2', (end.x, 95), 7)
run(page, '4', (end.x, 103), 7)
page.draw_line((end.x, 97), (end.x + 4, 97))
run(page, 'Also it is 2 or 3 here', (72, 113), 11)
assert structure.stacked_fractions(page) == ['so it is (2)/(4)'], structure.stacked_fractions(page)

# A short mark close under the bar, as a root sign is: the loose reading lists it, the strict one finds a glyph it
# cannot place, so no fraction is listed at all.
page = doc.new_page()
run(page, '12', (100, 97))
run(page, 'v', (94, 106), 4)
run(page, '481', (99, 113))
page.draw_line((93, 100), (120, 100))
assert structure.loose_fractions(page) == ['(12)/(<sup>v</sup> 481)'], structure.loose_fractions(page)
assert structure.stacked_fractions(page) == [], structure.stacked_fractions(page)

# Two columns of prose are read one after the other; a table of short cells is left alone.
left = ['Left one the river starts', 'Left two in the hills', 'Left three and flows on']
right = ['Right one the works opened', 'Right two after the war', 'Right three and then closed']
page = doc.new_page()
for i, (a, b) in enumerate(zip(left, right)):
    run(page, a, (72, 100 + 20 * i))
    run(page, b, (320, 100 + 20 * i))
    run(page, 'North', (72, 300 + 20 * i))
    run(page, '41', (320, 300 + 20 * i))
assert structure.prose_columns(page) == [(left, right)], structure.prose_columns(page)
table = '\n'.join(['| A | B |', '| --- | --- |'] + [f'| {a} | {b} |' for a, b in zip(left, right)])
tidied = structure.tidy_tables(table, page, [])
assert '\n'.join(left) in tidied and '\n'.join(right) in tidied, tidied
# A lone sentence loses its false table; a lone cell without sentence punctuation keeps its column.
assert structure.tidy_tables('| We pick a term. |  |\n| --- | --- |', page, []) == 'We pick a term.'
lone = '|     |     | 6.3 Sends order |\n| --- | --- | --- |'
assert structure.tidy_tables(lone, page, []) == lone
print('PDF layout checks passed')
