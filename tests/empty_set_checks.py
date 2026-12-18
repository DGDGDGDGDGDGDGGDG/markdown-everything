"""The empty set drawn as a slash over a zero reads as ∅; a genuine "/0" is left alone."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pymupdf  # noqa: E402
import pdf_pipeline  # noqa: E402
import structure  # noqa: E402


def page_with(drawn_text, overstrike=True):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 100), 'P(', fontsize=11)
    if overstrike:   # TeX's \emptyset here: the slash is printed over the zero
        page.insert_text((90.1, 100), '/', fontsize=11)
        page.insert_text((88.9, 100), '0', fontsize=11)
    page.insert_text((96, 100), drawn_text, fontsize=11)
    return document, page


def convert(document):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / 'in.pdf'
        document.save(source)
        return pdf_pipeline.extract_pdf(source, Path(folder) / 'out')[0]


class EmptySet(unittest.TestCase):
    def test_overstruck_slash_becomes_empty_set(self):
        document, page = page_with(') = 0 and 3/05')
        self.assertEqual(structure.empty_set_fixer(page)('P( /0) and 3/05'), 'P( ∅) and 3/05')
        record = convert(document)
        self.assertIn('P( ∅)', record['markdown'])
        self.assertIn('3/05', record['markdown'])

    def test_page_with_a_genuine_slash_zero_is_left_alone(self):
        document, page = page_with(') and 1 /0 too')
        self.assertEqual(structure.empty_set_fixer(page)('/0 and 1 /0'), '/0 and 1 /0')
        self.assertNotIn('∅', convert(document)['markdown'])

    def test_plain_slash_then_zero_is_not_an_empty_set(self):
        document, page = page_with(')', overstrike=False)
        page.insert_text((72, 130), 'speed 5 /0 here', fontsize=11)
        self.assertNotIn('∅', convert(document)['markdown'])


class LetterSubscripts(unittest.TestCase):
    def test_lowered_letters_are_marked_and_plain_lines_are_not(self):
        document = pymupdf.open()
        page = document.new_page()
        x = 72
        for text, size, drop in [('Let X', 12, 0), ('i', 8, 3), (' be and ', 12, 0), ('x', 12, 0), ('n', 8, 3), (' too', 12, 0)]:
            page.insert_text((x, 100 + drop), text, fontsize=size)
            x += pymupdf.get_text_length(text, fontsize=size)
        page.insert_text((72, 140), 'Plain text with no marks here.', fontsize=12)
        self.assertEqual(structure.superscript_lines(page), ['Let X<sub>i</sub> be and x<sub>n</sub> too'])


if __name__ == '__main__':
    unittest.main()
