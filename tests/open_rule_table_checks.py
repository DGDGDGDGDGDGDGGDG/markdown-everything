"""A table with rules between its columns keeps the rows below its last horizontal rule, and its heading above the first."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402

ROWS = [('pre-train', 'AP50', 'AP', 'AP75'), ('random', '64.4', '37.9', '38.6'), ('super', '81.4', '54.0', '59.1'),
        ('IN-1M', '81.1', '54.6', '59.9'), ('IG-1B', '81.6', '55.5', '61.2')]


def page_with(rules, upright_to=190, upright_from=88):
    doc = pymupdf.open()
    page = doc.new_page()
    for i, row in enumerate(ROWS):
        for x, text in zip((80, 180, 260, 340), row):
            page.insert_text((x, 100 + 20 * i), text, fontsize=10)
    for y in rules:
        page.draw_line((70, y), (400, y), width=.5)
    for x in (160, 240, 320):
        for y in range(upright_from, upright_to, 10):
            page.draw_line((x, y), (x, min(y + 10, upright_to)), width=.5)
    return doc.tobytes()


def rows_read(data):
    with pdfengine.open(stream=data) as document:
        tables = structure.rule_tables(document[0])
        return [t['header'] for t in tables] + [row for t in tables for row in t['rows']]


# rules above and below the heading and after the second row, none under the last two rows
assert rows_read(page_with((88, 106, 146))) == [list(r) for r in ROWS]
# none above the heading either
assert rows_read(page_with((106, 146))) == [list(r) for r in ROWS]
