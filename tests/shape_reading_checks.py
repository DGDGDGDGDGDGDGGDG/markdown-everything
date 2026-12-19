"""Lost ligatures, fonts with no character values and numbers drawn as outlines are read back. Pages are constructed here."""
from pathlib import Path
import sys
import unittest

import numpy as np
import pymupdf
import pypdfium2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import glyphshape  # noqa: E402
import outline_digits  # noqa: E402
import pdfengine  # noqa: E402
import pdftext  # noqa: E402
import textlayer  # noqa: E402


class LostLigatures(unittest.TestCase):
    PAGE = 'high productivity scenario, alternative receipts and assumptions'

    def test_code_is_filled_in_from_a_word_the_page_spells_out(self):
        content = 'Chart 3-3.  Alterna(cid:31)ve Produc(cid:31)vity and Assump(cid:31)ons\n' + self.PAGE
        fixed = textlayer.learn_ligatures(content, self.PAGE)
        self.assertIn('Alternative Productivity and Assumptions', fixed)

    def test_control_character_stands_for_the_same_letters(self):
        fixed = textlayer.learn_ligatures('Produc\x1fvity Growth', 'the productivity of a plant')
        self.assertEqual(fixed, 'Productivity Growth')

    def test_nothing_changes_when_two_answers_fit(self):
        content = 'f(cid:5)ng and a'
        self.assertEqual(textlayer.learn_ligatures(content, 'fixing fading'), content)

    def test_nothing_changes_without_a_matching_word(self):
        content = 'Produc(cid:31)vity'
        self.assertEqual(textlayer.learn_ligatures(content, 'nothing relevant here'), content)

    def test_split_word_in_figure_text_is_joined(self):
        letters = set(textlayer.ligature_codes('Produc(cid:31)vity', 'productivity').values())
        self.assertEqual(textlayer.close_ligature_gaps('Higher Produc vity Growth', letters, 'productivity'),
                         'Higher Productivity Growth')
        self.assertEqual(textlayer.close_ligature_gaps('Higher Produc vity Growth', set(), 'productivity'),
                         'Higher Produc vity Growth')


FONT = ImageFont.load_default


def drawn_chars(canvas, items, size, font):
    """Draw (text, x, y) items onto the picture (6 pixels to the point) and give each letter a Char."""
    face = FONT(size=size * glyphshape.ZOOM)
    draw = ImageDraw.Draw(canvas)
    chars = []
    for text, x, y in items:
        for letter in text:
            width = face.getlength(letter) / glyphshape.ZOOM
            draw.text((x * glyphshape.ZOOM, y * glyphshape.ZOOM), letter, font=face, fill=0, anchor='ls')
            chars.append(pdftext.Char(letter, (x, y), width, size, font, 0, 0, (1, 0), .9, -.25))
            x += width
    return chars


class ShapeNaming(unittest.TestCase):
    def setUp(self):
        self.canvas = Image.new('L', (400 * glyphshape.ZOOM, 120 * glyphshape.ZOOM), 255)

    def hidden(self, chars):
        for char in chars:
            char.c = '\ufffd'
        return chars

    def test_letters_without_values_are_named_after_the_page_letters_they_match(self):
        known = drawn_chars(self.canvas, [('Totals of the repurchases 0123456789', 10, 30)], 10, 'Body')
        lost = self.hidden(drawn_chars(self.canvas, [('total repurchase 2019', 10, 80)], 8, 'Body'))
        named = glyphshape.recognise(np.asarray(self.canvas), lost, known)
        read = ''.join(named.get(id(c), '?') for c in lost)
        truth = 'total repurchase 2019'
        self.assertTrue(all(r in ('?', t) for r, t in zip(read, truth)), read)  # never a wrong letter
        self.assertGreaterEqual(sum(r != '?' for r in read), 15, read)  # and most are named

    def test_a_letter_the_page_never_shows_is_left_unnamed(self):
        known = drawn_chars(self.canvas, [('0124568 repurchases', 10, 30)], 10, 'Body')
        lost = self.hidden(drawn_chars(self.canvas, [('3', 10, 80), ('9', 30, 80)], 10, 'Body'))
        named = glyphshape.recognise(np.asarray(self.canvas), lost, known)
        self.assertEqual(named, {})

    def test_blank_glyph_inside_a_line_is_a_space(self):
        known = drawn_chars(self.canvas, [('ab cd', 10, 30)], 10, 'Body')
        lost = self.hidden(drawn_chars(self.canvas, [('ab', 10, 80), ('cd', 30, 80)], 10, 'Body'))
        lost.insert(2, pdftext.Char('\ufffd', (22, 80), 3, 10, 'Body', 0, 0, (1, 0), .9, -.25))
        for char in lost:
            char.object = 1
        named = glyphshape.recognise(np.asarray(self.canvas), lost, known)
        self.assertEqual(named.get(id(lost[2])), ' ')


class LeaderDots(unittest.TestCase):
    def line(self, text):
        return [pdftext.Char('\ufffd' if c == '.' else c, (10 + 3 * n, 50), 3, 10, 'Body', 0, 0, (1, 0), .9, -.25)
                for n, c in enumerate(text)]

    def test_a_dotted_run_is_not_named_but_a_decimal_point_is(self):
        chars = self.line('2011 . . . 17.8')
        for char in chars:
            char.object = 1
        named = {id(c): '.' for c in chars if c.c == '\ufffd'}
        kept = glyphshape._without_leaders(dict(named), chars)
        self.assertEqual([chars.index(c) for c in chars if id(c) in kept], [13])  # only the point inside 17.8 stays


def vector_clone(source_page, labels, boxes_zoom=8):
    """A page whose labels (boxes, in points) are replaced by filled paths, one path each, with the very same ink."""
    ink = np.asarray(source_page.render(scale=boxes_zoom).to_pil().convert('L')) < 128
    document = pymupdf.open()
    page = document.new_page(width=source_page.get_width(), height=source_page.get_height())
    step = 1 / boxes_zoom
    for x0, y0, x1, y1 in labels:
        shape = page.new_shape()
        top, left = int(y0 * boxes_zoom), int(x0 * boxes_zoom)
        area = ink[top:int(y1 * boxes_zoom), left:int(x1 * boxes_zoom)]
        for row in np.where(area.any(axis=1))[0]:
            edges = np.diff(np.concatenate(([0], area[row].astype(int), [0])))
            for start, end in zip(np.where(edges == 1)[0], np.where(edges == -1)[0]):
                a, b = (left + start) * step, (left + end) * step
                c, d = (top + row) * step, (top + row + 1) * step
                shape.draw_bezier((a, c), (a + step, c), (b - step, c), (b, c))  # a curve item marks it as drawn
                shape.draw_line((b, c), (b, d))
                shape.draw_line((b, d), (a, d))
                shape.draw_line((a, d), (a, c))
        shape.finish(fill=(0, 0, 0), color=None, closePath=True)
        shape.commit()
    return document, page


class OutlinedNumbers(unittest.TestCase):
    def numbers_page(self):
        document = pymupdf.open()
        page = document.new_page(width=300, height=200)
        for x, label in zip((60, 110, 160, 210), ('2000', '2010', '2020', '2030')):
            page.insert_text((x, 150), label, fontsize=9, fontname='helv')
        pdf = pypdfium2.PdfDocument(document.tobytes())
        clone, clone_page = vector_clone(pdf[0], [(x - 1, 140, x + 24, 153) for x in (60, 110, 160, 210)])
        clone_page.insert_text((60, 40), 'Years 0123456789 are shown', fontsize=9, fontname='helv')
        return pdfengine.open(stream=clone.tobytes())[0]

    def test_a_row_of_outlined_years_is_read_by_shape(self):
        page = self.numbers_page()
        known = [item[0] for item in page._chars() if item[0].c != '\ufffd']
        image = np.asarray(page.get_pixmap(matrix=pdfengine.Matrix(outline_digits.ZOOM, outline_digits.ZOOM)).image.convert('L'))
        found = outline_digits.read(page, (40, 120, 260, 170), 32, known, image)
        self.assertEqual([item[4] for item in found], ['2000', '2010', '2020', '2030'])

    def test_numbers_that_do_not_form_a_progression_are_dropped(self):
        self.assertFalse(outline_digits._progression([(0, 2000.), (50, 2010.), (100, 2030.)]))
        self.assertFalse(outline_digits._progression([(0, 5.), (50, 5.), (100, 5.)]))
        self.assertTrue(outline_digits._progression([(0, 0.), (50, 0.5), (150, 1.5)]))

    def test_unreadable_label_between_read_ones_is_filled_from_the_progression(self):
        group = [(10, 100, 30, 106, '2000'), (110, 100, 130, 106, '2020'), (160, 100, 180, 106, '2030')]
        made = outline_digits._gaps(group, lambda i: (i[0] + i[2]) / 2)
        self.assertEqual([item[4] for item in made], ['2010'])


if __name__ == '__main__':
    unittest.main()
