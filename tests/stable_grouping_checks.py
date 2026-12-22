"""One page reads in the same order whatever memory addresses its text boxes get."""
from pathlib import Path
import sys

from pdfminer.layout import LAParams, LTChar, LTLayoutContainer, LTTextBoxHorizontal, LTTextLineHorizontal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdf_pipeline  # noqa: E402,F401  (importing it installs the stable grouping)


class Line(LTTextLineHorizontal):
    def __init__(self, x, y):
        super().__init__(.1)
        self.set_bbox((x, y, x + 10, y + 10))


def shape(item, names):
    return names[item] if item in names else [shape(child, names) for child in item]


def grouped(backwards):
    """A grid of equal boxes, every neighbour equally near, made in one order or the other."""
    places = [(x * 20, y * 20) for x in range(5) for y in range(5)]
    made = {}
    for place in (places[::-1] if backwards else places):
        box = LTTextBoxHorizontal()
        box.add(Line(*place))
        box.set_bbox((place[0], place[1], place[0] + 10, place[1] + 10))
        made[place] = box
    container = LTLayoutContainer((0, 0, 100, 100))
    groups = container.group_textboxes(LAParams(), [made[place] for place in places])
    names = {box: place for place, box in made.items()}
    return [shape(group, names) for group in groups]


assert grouped(False) == grouped(True)
