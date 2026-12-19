"""Equation numbers on two-column pages, sparse table columns and filled-rectangle underscores.
Pages and boxes are built here."""
from pathlib import Path
import sys
import unittest

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402


def box(text, x, y):
    return (x, y, x + 9 * len(text), y + 20, text)


class Checks(unittest.TestCase):
    def test_equation_in_one_column_takes_no_prose_from_the_other(self):
        doc = pymupdf.open()
        page = doc.new_page(width=612, height=792)
        for row in range(14):
            y = 100 + 14 * row
            page.insert_text((54, y), 'the method works well here and more', fontsize=10)
            if row not in (5, 6):
                page.insert_text((318, y), 'other column prose that goes on too', fontsize=10)
        page.insert_text((360, 170), 'y = a + b', fontsize=10)
        page.insert_text((520, 170), '(3)', fontsize=10)
        page.insert_text((368, 184), '= c + d', fontsize=10)
        found = structure.equation_lines(pdfengine.open(stream=doc.tobytes())[0])
        self.assertEqual(found, ['y = a + b  (3)', 'y = a + b = c + d'])

    def test_a_mostly_empty_column_is_kept_and_noise_is_counted(self):
        items, low = [], set()
        for row in range(20):
            y = 80 + 34 * row
            items.append(box('name', 40, y))
            items += [box(str(100 + row), 200 + 60 * k, y) for k in range(14)]
            if row < 3:
                items.append(box('7', 1150, y))  # a real column filled in few rows
        noise = [box('~', 1250 + 30 * k, 80 + 34 * k + 2) for k in range(3)]
        low.update(noise)
        found = structure.body_table(items + noise, low)
        if found is None:
            self.fail('the table was not read')
        cells = [cell for row in found['rows'] for cell in row]
        self.assertEqual(sum(cell.split()[:1] == ['7'] for cell in cells), 3, found['rows'])
        self.assertEqual(found['doubtful'], 3)

    def test_filled_rectangle_underscore(self):
        doc = pymupdf.open()
        page = doc.new_page()
        font = pymupdf.Font('helv')
        page.insert_text((72, 100), 'block2', fontsize=10)
        x = 72 + font.text_length('block2', 10)
        page.draw_rect(pymupdf.Rect(x + .3, 101.2, x + 4.3, 101.6), color=None, fill=(0, 0, 0))
        page.insert_text((x + 4.6, 100), 'x', fontsize=10)
        self.assertEqual(structure.drawn_underscores(pdfengine.open(stream=doc.tobytes())[0]), [('block2', 'x')])


if __name__ == '__main__':
    unittest.main()
