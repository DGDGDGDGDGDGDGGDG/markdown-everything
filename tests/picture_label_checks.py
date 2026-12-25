"""A word read from a picture is kept even when the page's text has the same word somewhere else."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pymupdf
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdf_pipeline  # noqa: E402

PROSE = ['The client sends a request to the load balancer, which picks a web server.',
         'The web server looks in the cache first and then asks the database for the reply.',
         'A diagram of the parts follows, with one box for each of them and their names.']


def box(left, top, text):
    """One OCR line in the pixels of the 2x picture of the image region."""
    right, bottom = left + 120, top + 30
    return [[left, top], [right, top], [right, bottom], [left, bottom]], text, .99


class PictureLabels(unittest.TestCase):
    def test_labels_repeated_elsewhere_are_kept(self):
        labels = [box(40, 40, 'Client'), box(40, 140, 'database'), box(300, 40, 'Client'), box(300, 140, 'the cache')]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            folder = Path(folder)
            picture = io.BytesIO()
            Image.new('RGB', (400, 200), 'gray').save(picture, 'PNG')
            with pymupdf.open() as document:
                page = document.new_page(width=600, height=500)
                for number, line in enumerate(PROSE):
                    page.insert_text((40, 60 + 20 * number), line)
                page.insert_image(pymupdf.Rect(60, 200, 460, 400), stream=picture.getvalue())
                document.save(folder / 'page.pdf')
            with patch.object(pdf_pipeline, 'load_engine', lambda: lambda path: (labels, None)), \
                    contextlib.redirect_stdout(io.StringIO()):
                records = pdf_pipeline.extract_pdf(folder / 'page.pdf', folder / 'out')
            markdown = (folder / 'out' / 'extracted.md').read_text(encoding='utf-8')
        block = markdown.split('[Local OCR from image region 1; verify against page]\n')[1].split('\n\n')[0]
        self.assertEqual(sorted(block.split('\n')), ['Client', 'Client', 'database', 'the cache'])

    def test_line_already_written_at_that_place_is_left_out(self):
        here = lambda points: points[0][0] == 0
        result = [box(0, 0, 'load balancer'), box(200, 0, 'load balancer'), box(0, 90, 'new words')]
        self.assertEqual(pdf_pipeline.picture_lines(result, 'the load balancer', here), ['load balancer', 'new words'])


if __name__ == '__main__':
    unittest.main()
