"""The first reading parses a page once; its text must be MarkItDown's own."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pymupdf  # noqa: E402
from markitdown import MarkItDown  # noqa: E402

import first_reading  # noqa: E402

PROSE = ['The total cost of the project is the sum of the cost of every part.',
         'Each part has a price and a count, and the price is quoted per unit.'] * 4
ROWS = [('Item', 'Count', 'Price'), ('Bolt', '12', '0.40'), ('Nut', '30', '0.10'), ('Plate', '2', '7.50')]


def prose(page):
    for i, line in enumerate(PROSE):
        page.insert_text((72, 72 + 16 * i), line)
    page.draw_rect(pymupdf.Rect(60, 50, 500, 220))
    page.draw_line((60, 230), (500, 230))


def form(page):
    for i, row in enumerate(ROWS):
        for j, cell in enumerate(row):
            page.insert_text((72 + 160 * j, 72 + 20 * i), cell)


def turned(page):
    form(page)
    page.set_rotation(90)


def moved_box(page):
    form(page)
    page.set_mediabox(pymupdf.Rect(-30, -40, 582, 752))


def placed(page):
    """Text inside a form XObject."""
    inner = pymupdf.open()
    prose(inner.new_page())
    page.show_pdf_page(page.rect, inner, 0)


class SameText(unittest.TestCase):
    def test_same_as_markitdown(self):
        converter = MarkItDown()
        with tempfile.TemporaryDirectory() as folder:
            for draw in (prose, form, turned, moved_box, placed):
                with self.subTest(draw.__name__):
                    path = str(Path(folder) / f'{draw.__name__}.pdf')
                    document = pymupdf.open()
                    draw(document.new_page())
                    document.save(path)
                    document.close()
                    expected = converter.convert(path).text_content
                    self.assertTrue(expected.strip())
                    # the one parse did the work: MarkItDown itself is not asked
                    with patch.object(MarkItDown, 'convert', side_effect=AssertionError('parsed twice')):
                        self.assertEqual(first_reading.read(path, converter), expected)


if __name__ == '__main__':
    unittest.main()
