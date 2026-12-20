"""Tick labels drawn as outlines are read by shape against built-in digits, with their minus signs, powers of ten and
logarithmic axes; a minus drawn as a bar next to a text exponent is written; a sign in a table cell stays in order.
Pages are constructed here; no held-out page is used."""
from pathlib import Path
import math
import sys
import unittest

import numpy as np
import pymupdf
import pypdfium2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import figure_text  # noqa: E402
import outline_digits  # noqa: E402
import pdfengine  # noqa: E402
from shape_reading_checks import vector_clone  # noqa: E402


def outlined(labels, body='Axis values 0123456789 as text', size=9):
    """A page whose labels, (x, y baseline, text, size), are paths in Helvetica while the page's own digits are Times."""
    source = pymupdf.open()
    page = source.new_page(width=300, height=300)
    boxes = []
    for x, y, text, fontsize in labels:
        page.insert_text((x, y), text, fontsize=fontsize, fontname='helv')
        boxes.append((x - 1, y - fontsize, x + .62 * fontsize * len(text) + 1, y + .3 * fontsize))
    clone, clone_page = vector_clone(pypdfium2.PdfDocument(source.tobytes())[0], boxes)
    clone_page.insert_text((40, 20), body, fontsize=9, fontname='tiro')
    return clone, clone_page


def read(document, area=(0, 30, 300, 300)):
    page = pdfengine.open(stream=document.tobytes())[0]
    known = [item[0] for item in page._chars() if item[0].c != '\ufffd']
    image = np.asarray(page.get_pixmap(matrix=pdfengine.Matrix(outline_digits.ZOOM, outline_digits.ZOOM)).image.convert('L'))
    return outline_digits.read(page, area, 32, known, image)


class BuiltInShapes(unittest.TestCase):
    def test_decimals_in_a_sans_font_are_read_though_the_page_digits_are_serif(self):
        values = ['4.2', '3.9', '3.6', '3.3', '3.0', '2.7']
        document, _ = outlined([(100, 60 + 30 * i, v, 9) for i, v in enumerate(values)])
        found = read(document)
        self.assertEqual([item[4] for item in found], values)

    def test_a_logarithmic_axis_of_evenly_stepped_numbers_is_read_and_its_gap_filled(self):
        values = [4.2, 3.9, 3.6, 3.3, 3.0, 2.7]
        where = [250 - 140 * math.log(v / 2.7) / math.log(4.2 / 2.7) for v in values]
        labels = [(100, y, '%.1f' % v, 9) for v, y in zip(values, where) if v != 3.3]
        document, _ = outlined(labels)
        self.assertEqual([item[4] for item in read(document)], ['4.2', '3.9', '3.6', '3.3', '3.0', '2.7'])

    def test_stepped_numbers_that_are_not_on_a_logarithmic_line_are_dropped(self):
        pairs = [(10, 4.2), (30, 3.9), (70, 3.6), (75, 3.0)]
        self.assertFalse(outline_digits._log_progression(pairs))
        self.assertFalse(outline_digits._log_progression([(0, 1.), (10, 2.), (20, 3.), (30, 4.)]))  # a straight axis is no log axis

    def test_powers_of_ten_with_a_drawn_minus_are_read(self):
        labels, exponents = [], []
        for i, k in enumerate((9, 6, 3)):
            labels.append((60 + 50 * i, 200, '10', 9))
            labels.append((60 + 50 * i + 13.5, 196, str(k), 6))
        document, page = outlined(labels)
        for i in range(3):
            page.draw_rect((60 + 50 * i + 10.5, 193.4, 60 + 50 * i + 13.2, 193.8), color=None, fill=(0, 0, 0))
        found = read(document)
        self.assertEqual([item[4] for item in found], ['10^-9', '10^-6', '10^-3'])

    def test_two_neighbouring_powers_of_ten_are_enough(self):
        labels = []
        for i, k in enumerate((7, 9)):
            labels.append((60 + 70 * i, 200, '10', 9))
            labels.append((60 + 70 * i + 10.8, 196, str(k), 6))
        document, _ = outlined(labels)
        self.assertEqual([item[4] for item in read(document)], ['10^7', '10^9'])

    def test_numbers_with_a_dropped_decimal_point_are_not_written_as_whole_numbers(self):
        document, _ = outlined([(100, 60 + 30 * i, v, 9) for i, v in enumerate(['10', '05', '00'])])
        self.assertEqual(read(document), [])


class DrawnMinusOnATextExponent(unittest.TestCase):
    def test_minus_bar_between_ten_and_a_raised_digit_is_written(self):
        document = pymupdf.open()
        page = document.new_page(width=300, height=300)
        for x in (70, 120, 170):
            page.draw_line((x, 100), (x, 104))
        for i, k in enumerate((4, 3, 2)):
            x = 62 + 50 * i
            page.insert_text((x, 115), '10', fontsize=9, fontname='helv')
            page.insert_text((x + 13.5, 111), str(k), fontsize=6, fontname='helv')
            page.draw_rect((x + 10.3, 108.4, x + 12.7, 108.8), color=None, fill=(0, 0, 0))
        for i in range(30):
            page.draw_circle((72 + 3 * i, 98 - i), 1, fill=(.2, .4, .8))
        for y in (40, 60, 80):
            page.insert_text((40, y), '%.1f' % (y / 20), fontsize=8, fontname='helv')
            page.draw_line((50, y - 3), (54, y - 3))
        page.draw_line((55, 100), (200, 100))
        pdf = pdfengine.open(stream=document.tobytes())
        self.assertEqual(figure_text.negative_powers(pdf[0], (40, 30, 220, 130)), ['10^-4', '10^-3', '10^-2'])

    def test_a_plain_power_without_a_bar_is_left_alone(self):
        document = pymupdf.open()
        page = document.new_page(width=300, height=300)
        page.insert_text((62, 115), '10', fontsize=9, fontname='helv')
        page.insert_text((73.5, 111), '4', fontsize=6, fontname='helv')
        for i in range(30):
            page.draw_circle((72 + 3 * i, 98 - i), 1, fill=(.2, .4, .8))
        pdf = pdfengine.open(stream=document.tobytes())
        self.assertEqual(figure_text.negative_powers(pdf[0], (40, 60, 200, 130)), [])


class SignInATableCell(unittest.TestCase):
    def test_a_tilde_cut_lower_than_its_digits_stays_before_them(self):
        document = pymupdf.open()
        page = document.new_page(width=300, height=200)
        for x in (50, 150, 250):
            page.draw_line((x, 50), (x, 130))
        for y in (50, 90, 130):
            page.draw_line((50, y), (250, y))
        for x, y, text in ((60, 75, 'Name'), (160, 75, 'Score'), (60, 115, 'Oracle'), (160, 115, '~45')):
            page.insert_text((x, y), text, fontsize=10, fontname='helv')
        pdf = pdfengine.open(stream=document.tobytes())[0]
        original = pdf._text_blocks

        def cut():  # the sign's own box sits lower than the digits' (a math font)
            blocks = original()
            for lines in blocks:
                for line in lines:
                    for char in line:
                        if char.c == '~':
                            char.y0 = char.y1 - 3.3
            return blocks

        pdf._text_blocks = cut
        rows = [row for table in pdf.find_tables().tables for row in table.extract()]
        self.assertEqual(rows[1], ['Oracle', '~45'])


if __name__ == '__main__':
    unittest.main()
