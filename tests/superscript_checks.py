"""Preserve source placement without turning fraction text into powers."""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import structure


doc = pymupdf.open()
page = doc.new_page()


def run(text, point, size=12):
    page.insert_text(point, text, fontsize=size)
    return pymupdf.Point(point[0] + pymupdf.get_text_length(text, fontsize=size), point[1])


point = run('V(aX+b) = a', (50, 80))
end = run('2', (point.x, point.y - 4), 8)
run('V(X)', (end.x, point.y))
point = run('(a) e', (50, 120))
end = run('-2', (point.x, point.y - 4), 8)
run('/4', (end.x, point.y))
point = run('x < y', (50, 160))
run('3', (point.x, point.y - 4), 8)

# A subscript is marked <sub>. Ordinary numbers, detached small text and a full-size raised
# fraction numerator must not become superscripts in this supplemental text.
run('Room 2', (50, 200))
point = run('x', (50, 240))
run('2', (point.x, point.y + 4), 8)
point = run('z', (50, 280))
run('3', (point.x + 25, point.y - 4), 8)
point = run('P = ', (50, 320))
run('12', (point.x, point.y - 5), 12)
run('34', (point.x, point.y + 9), 12)

# A smaller fraction numerator after a base/operator is also reported as a
# superscript by PDF extraction; its drawn bar must prevent that false claim.
point = run('k +/- ', (50, 360))
run('1', (point.x, point.y - 4), 8)
page.draw_line((point.x, point.y - 2), (point.x + 5, point.y - 2))
run('2', (point.x, point.y + 7), 8)
point = run('P = ', (50, 440))
run('2', (point.x, point.y - 4), 8)
page.draw_rect((point.x, point.y - 2, point.x + 5, point.y - 1.5), fill=(0, 0, 0))
run('4', (point.x, point.y + 7), 8)
point = run('probability ', (50, 400))
run('1', (point.x, point.y - 4), 8)
page.draw_line((point.x, point.y - 2), (point.x + 5, point.y - 2))
run('2', (point.x, point.y + 7), 8)

lines = structure.superscript_lines(page)
assert 'V(aX+b) = a<sup>2</sup>V(X)' in lines, lines
assert '(a) e<sup>-2</sup>/4' in lines, lines
assert 'x &lt; y<sup>3</sup>' in lines, lines
assert 'x<sub>2</sub>' in lines, lines
assert len(lines) == 4, lines
assert structure.superscript_lines(doc.new_page()) == []
print('pass superscripts, subscripts, signed exponents, HTML escaping and non-power negatives')
