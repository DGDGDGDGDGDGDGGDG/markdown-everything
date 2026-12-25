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
print('diagram link checks passed')
