"""Arrows and plain links between the boxes of made-up diagrams, and drawings that must give none."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import picture_text  # noqa: E402

BLACK, BLUE = (0, 0, 0), (.3, .45, .8)


def box(page, rect, label, color=BLACK, fill=None):
    shape = page.new_shape()
    shape.draw_rect(pymupdf.Rect(*rect))
    shape.finish(color=color, fill=fill)
    shape.commit()
    if label:
        page.insert_text((rect[0] + 4, rect[1] + 14), label, fontsize=9)


def line(page, *points, head=None, width=1):
    shape = page.new_shape()
    for a, b in zip(points, points[1:]):
        shape.draw_line(a, b)
    shape.finish(color=BLACK, closePath=False, width=width)
    shape.commit()
    if head:
        shape = page.new_shape()
        shape.draw_polyline([*head, head[0]])
        shape.finish(color=BLACK, fill=BLACK)
        shape.commit()


def found(page):
    return [text for text, _ in picture_text.arrows(page)]


# boxes that are filled and have no outline, a long label, and the large head of a thick line
page = pymupdf.open().new_page()
box(page, (60, 100, 180, 144), 'Browser', None, BLUE)
box(page, (300, 100, 420, 144), 'Web server', None, BLUE)
box(page, (60, 300, 420, 344), 'A client application that sends each request to the service', None, BLUE)
line(page, (180, 122), (300, 122), head=[(300, 122), (294, 119), (294, 125)])
line(page, (360, 144), (360, 286), head=[(360, 300), (352, 284), (368, 284)], width=5)
assert found(page) == ['Browser -> Web server',
                       'Web server -> A client application that sends each request to the service'], found(page)

# links with no arrowhead: straight and elbow
page = pymupdf.open().new_page()
box(page, (200, 60, 320, 100), 'Manager')
box(page, (60, 200, 180, 240), 'Sales team')
box(page, (340, 200, 460, 240), 'Support team')
line(page, (230, 100), (120, 200))
line(page, (290, 100), (290, 150), (400, 150), (400, 200))
assert found(page) == ['Manager -- Sales team', 'Manager -- Support team'], found(page)

# a wireframe: each screen is a titled frame, and an arrow leaves a button for the next screen
page = pymupdf.open().new_page()
for x, title, button in ((40, 'Login screen', 'Sign in'), (240, 'Home screen', 'Settings')):
    box(page, (x, 80, x + 160, 400), '')
    page.insert_text((x + 20, 100), title, fontsize=10)
    box(page, (x + 30, 330, x + 130, 360), button)
line(page, (170, 345), (238, 200), head=[(240, 196), (234, 201), (240, 204)])
assert found(page) == ['Sign in (in Login screen) -> Home screen'], found(page)

# a ruled table with shaded cells: a rule runs along the cells and joins nothing
page = pymupdf.open().new_page()
for y in (100, 130):
    box(page, (100, y, 170, y + 22), 'ConvNet', None, (.94, .94, .94))
    box(page, (300, y, 340, y + 22), '1170G', None, (.94, .94, .94))
    line(page, (100, y + 22), (340, y + 22))
assert found(page) == [], found(page)

# a line that passes through a third box, or stops short of one, joins nothing
page = pymupdf.open().new_page()
for x, name in ((60, 'First'), (220, 'Middle'), (380, 'Last')):
    box(page, (x, 100, x + 90, 140), name)
line(page, (150, 120), (380, 120))
line(page, (105, 140), (105, 200))
assert found(page) == [], found(page)
# a rule between columns, from a shaded header row to a shaded total row, with and without rows between
for rows in ((140, 160, 180), ()):
    page = pymupdf.open().new_page()
    for y, cells in ((100, ('Item', '2023', '2024')), (200, ('Total', '410', '395'))):
        box(page, (60, y, 360, y + 22), '', None, (.9, .9, .9))
        for x, text in zip((64, 204, 284), cells):
            page.insert_text((x, y + 14), text, fontsize=9)
    for y in rows:
        for x, text in zip((64, 204, 284), ('Rent', '200', '190')):
            page.insert_text((x, y), text, fontsize=9)
    line(page, (180, 122), (180, 200))
    assert found(page) == [], found(page)

# the same rule where the columns of the two shaded rows stand hardly further apart than words do
for head, size, gap in ((('Item', 'Notes'), 8, 4), (('Net income', 'Q1 2023'), 10, 6), (('Item', '2023'), 12, 6)):
    page = pymupdf.open().new_page()
    at = 70 + max(pymupdf.get_text_length(s, fontsize=size) for s in (head[0], 'Total')) + gap
    for y, cells in ((100, head), (200, ('Total', '410'))):
        box(page, (60, y, 300, y + 20), '', None, (.8, .8, .8))
        for x, text in zip((70, at), cells):
            page.insert_text((x, y + 14), text, fontsize=size)
    line(page, (at - gap / 2, 120), (at - gap / 2, 200))
    assert found(page) == [], (head, size, gap, found(page))

# a link that leaves two boxes through the space between their words is still a link
page = pymupdf.open().new_page()
for y in (100, 200):
    box(page, (60, y, 300, y + 40), '')
    page.insert_text((150, y + 24), 'Web server', fontsize=10)
middle = 150 + pymupdf.get_text_length('Web ', fontsize=10) - 1.4
line(page, (middle, 140), (middle, 200))
assert found(page) == ['Web server -- Web server'], found(page)

# a divider between two filled headings, with text in a column on each side
page = pymupdf.open().new_page()
box(page, (60, 100, 460, 120), 'Background', None, (.9, .9, .9))
box(page, (60, 300, 460, 320), 'Method', None, (.9, .9, .9))
for y in (150, 170, 190):
    page.insert_text((70, y), 'some text on the left', fontsize=9)
    page.insert_text((280, y), 'other text on the right', fontsize=9)
line(page, (260, 120), (260, 300))
assert found(page) == [], found(page)

# lines from corner to corner of the segments of stacked bars
page = pymupdf.open().new_page()
for x, top, middle in ((60, 200, 260), (200, 180, 250)):
    box(page, (x, top, x + 60, middle), 'Rent', None, BLUE)
    box(page, (x, middle, x + 60, 300), 'Food', None, (.8, .5, .3))
line(page, (120, 200), (200, 180))
line(page, (120, 300), (200, 300))
assert found(page) == [], found(page)

# a level link keeps its multiplicities and role names
page = pymupdf.open().new_page()
box(page, (60, 100, 180, 144), 'Order')
box(page, (360, 100, 480, 144), 'Customer')
line(page, (180, 122), (360, 122))
for x, y, text in ((184, 118, '*'), (184, 134, 'orders'), (345, 118, '1'), (310, 134, 'buyer')):
    page.insert_text((x, y), text, fontsize=9)
assert found(page) == ['Order -- Customer'], found(page)
# a label whose words stand on both sides of the line is no divider
page = pymupdf.open().new_page()
box(page, (80, 100, 240, 140), '')
box(page, (80, 200, 240, 240), 'Database')
for x, word in ((98, 'Chief'), (138, 'Executive'), (192, 'Officer')):
    page.insert_text((x, 124), word, fontsize=10)
line(page, (162, 140), (162, 200))
assert found(page) == ['Chief Executive Officer -- Database'], found(page)
page = pymupdf.open().new_page()
box(page, (60, 100, 160, 170), '')
box(page, (260, 100, 360, 170), 'Store')
for y, word in ((117, 'Order'), (129, 'Entry'), (141, 'Web'), (153, 'Service')):
    page.insert_text((90, y), word, fontsize=10)
line(page, (160, 135), (260, 135))
assert found(page) == ['Order Entry Web Service -- Store'], found(page)
print('diagram link checks passed')
