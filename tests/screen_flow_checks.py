"""Arrows drawn over made-up screen mock-ups, the text a dimmed pop-up hides, nested bullets and a running header."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
from engine_pages import engine  # noqa: E402
import page_tidy  # noqa: E402
import screen_flows  # noqa: E402
import textlayer  # noqa: E402

RED, BLUE, GREY = (.8, .2, .2), (.1, .4, .7), (.7, .7, .7)


def path(page, points, color=None, fill=None, close=False, opacity=1):
    shape = page.new_shape()
    shape.draw_polyline(points)
    shape.finish(color=color, fill=fill, closePath=close, fill_opacity=opacity, width=1 if color else 0)
    shape.commit()


def rounded(page, rect, color=GREY, fill=None):
    page.draw_rect(pymupdf.Rect(*rect), color=color, fill=fill, radius=.05)


def screens(page):
    for left, name in ((40, 'A01'), (340, 'A02')):
        page.insert_text((left, 60), f'{name} Screen', fontsize=11)
        rounded(page, (left, 70, left + 160, 500))


def arrow(page, start, end, colour):
    """A dot on the tapped thing, a level line and a head whose tip is at `end`."""
    path(page, [start, end], color=colour)
    page.draw_circle(start, 4, color=(1, 1, 1), fill=colour)
    side = 8 if end[0] < start[0] else -8
    path(page, [end, (end[0] + side, end[1] - 5), (end[0] + side, end[1] + 5)], fill=colour, close=True)


def found(page):
    return [text for text, _ in screen_flows.arrows(engine(page))]


page = pymupdf.open().new_page(width=600, height=600)
screens(page)
rounded(page, (60, 190, 180, 220))
page.insert_text((80, 210), 'Start now', fontsize=10)
arrow(page, (170, 205), (338, 205), RED)
arrow(page, (380, 400), (202, 400), BLUE)
assert found(page) == ['A01 Screen, "Start now" -> A02 Screen', 'A02 Screen -> A01 Screen'], found(page)

# a line with no dot, and two tall boxes with no heading, are not screens joined by arrows
page = pymupdf.open().new_page(width=600, height=600)
screens(page)
path(page, [(170, 205), (338, 205)], color=RED)
path(page, [(338, 205), (330, 200), (330, 210)], fill=RED, close=True)
assert found(page) == [], found(page)
page = pymupdf.open().new_page(width=600, height=600)
for left in (40, 340):
    rounded(page, (left, 70, left + 160, 500))
arrow(page, (170, 205), (338, 205), RED)
assert found(page) == [], found(page)


# the form behind a dimmed pop-up is left out; a note with no shade behind it hides nothing from the reader
def popup(shaded):
    page = pymupdf.open().new_page(width=600, height=600)
    page.insert_text((110, 150), 'hidden field', fontsize=10)
    page.insert_text((110, 450), 'below the box', fontsize=10)
    if shaded:
        page.draw_rect(pymupdf.Rect(50, 50, 550, 550), color=None, fill=(0, 0, 0), fill_opacity=.4)
    page.draw_rect(pymupdf.Rect(80, 100, 300, 260), color=None, fill=(1, 1, 1))
    page.insert_text((110, 220), 'Remove this?', fontsize=12)
    return ' '.join(w[4] for w in engine(page).get_text('words'))


assert 'hidden' not in popup(True) and 'below the box' in popup(True) and 'Remove this?' in popup(True), popup(True)
assert 'hidden field' in popup(False), popup(False)

# bullets set further in are nested, and take their wrapped line with them
page = pymupdf.open().new_page()
writer, font = pymupdf.TextWriter(page.rect), pymupdf.Font('cjk')  # this face has a bullet
for x, y, text in ((60, 100, '• Outer point'), (80, 120, '• Inner point that runs'), (86, 134, 'on to a second line'),
                   (60, 160, '• Next point')):
    writer.append((x, y), text, font=font, fontsize=11)
writer.write_text(page)
text = '• Outer point\n• Inner point that runs\n\non to a second line\n• Next point'
nested = page_tidy.nest_bullets(text, engine(page))
assert nested == '- Outer point\n  - Inner point that runs on to a second line\n- Next point', repr(nested)

# a running header written among the lines under it goes back to the top
page = pymupdf.open().new_page()
page.insert_text((72, 100), 'Question 5', fontsize=11)
page.insert_text((72, 120), 'Two samples are drawn.', fontsize=11)
page.insert_text((480, 40), 'AB1234', fontsize=9)
moved = page_tidy.header_first('Question 5\nAB1234\nTwo samples are drawn.', engine(page))
assert moved == 'AB1234\nQuestion 5\nTwo samples are drawn.', repr(moved)

# a diaeresis TeX set beside its letter joins the letter after it
assert textlayer.overlaid_accents([], {'Schr¨odinger', 'plain'}) == {'Schr¨odinger': 'Schrödinger'}
print('screen flow checks passed')
