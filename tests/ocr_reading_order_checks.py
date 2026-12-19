"""OCR lines of a scanned page: columns are read one after the other and a price table keeps its rows level."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import structure


def box(x0, y0, x1, y1, text):
    return ([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], text, .95)


def page():
    """A title, a text column left and right and a short-entry table between them, then a footer."""
    boxes = [box(200, 10, 650, 60, 'Rules and Regulations')]
    for i in range(10):
        y = 100 + i * 14
        boxes.append(box(60, y, 310, y + 12, f'left text line number {i} goes here'))
        boxes.append(box(584, y, 835, y + 12, f'right text line number {i} goes here'))
        boxes.append(box(360, y, 415, y + 12, f'{i}-{i + 9}'))
        boxes.append(box(540, y, 575, y + 12, f'{i}.50'))
    boxes.append(box(275, 300, 613, 312, 'FEDERAL REGISTER footer line'))
    return boxes


class ReadingOrder(unittest.TestCase):
    def setUp(self):
        self.lines = [b[1] for b in structure.ocr_in_reading_order(page())]

    def test_table_rows_stay_level(self):
        self.assertIn('3-12 3.50', self.lines)

    def test_columns_are_read_whole(self):
        left = [i for i, t in enumerate(self.lines) if t.startswith('left text')]
        right = [i for i, t in enumerate(self.lines) if t.startswith('right text')]
        self.assertEqual(left, list(range(left[0], left[0] + 10)))
        self.assertLess(max(left), min(right))

    def test_title_first_and_footer_last(self):
        self.assertEqual(self.lines[0], 'Rules and Regulations')
        self.assertEqual(self.lines[-1], 'FEDERAL REGISTER footer line')

    def test_single_column_unchanged(self):
        single = [box(60, 20 + i * 14, 400, 32 + i * 14, f'line {i} of one column text') for i in range(12)]
        self.assertEqual([b[1] for b in structure.ocr_in_reading_order(single)], [b[1] for b in single])


if __name__ == '__main__':
    unittest.main()
