"""Scanned pages are cleaned before OCR: edges, uneven light, noise; weak readings are retried."""
import os
os.environ['MARKDOWN_OCR_MEDIUM'] = '0'  # these tests use fake engines
from pathlib import Path
import sys
import types
import unittest

import numpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ocr_prepare


def page_with_text(shade=1.0, edge=False, noise=0):
    rng = numpy.random.default_rng(1)
    picture = numpy.full((400, 300), 235, numpy.float32)
    for row in range(40, 360, 40):
        picture[row:row + 12, 40:260] = 60
    picture *= numpy.linspace(shade, 1, 300)[None, :]
    picture += rng.normal(0, noise, picture.shape)
    picture = numpy.clip(picture, 0, 255).astype(numpy.uint8)
    if edge:
        picture[:, :20] = 0
    return picture


class Preparing(unittest.TestCase):
    def test_dark_edge_is_painted_out_and_size_kept(self):
        out = ocr_prepare.strip_borders(page_with_text(edge=True))
        self.assertEqual(out.shape, (400, 300))
        self.assertTrue((out[:, :20] == 255).all())
        self.assertEqual(int(out[46, 100]), 60)  # the text is untouched

    def test_clean_page_edges_are_untouched(self):
        page = page_with_text()
        self.assertTrue((ocr_prepare.strip_borders(page) == page).all())

    def test_uneven_light_is_evened(self):
        out = ocr_prepare.prepare(page_with_text(shade=.45, noise=6))
        left, right = out[:, 30:60][:20].mean(), out[:, 240:270][:20].mean()
        self.assertGreater(left, 200)
        self.assertLess(abs(left - right), 25)
        self.assertLess(out[44, 100], 100)  # ink stays dark

    def test_boxes_map_back(self):
        result = ocr_prepare.scaled([([[10, 20], [30, 20], [30, 40], [10, 40]], 'ab', .9)], .5)
        self.assertEqual(result[0][0][2], [15.0, 20.0])
        self.assertEqual(ocr_prepare.scaled(None, .5), [])


class Retry(unittest.TestCase):
    def run_read(self, confidences):
        calls = []
        class Page:
            rect = types.SimpleNamespace(width=612, height=792)
            def get_pixmap(self, matrix=None, alpha=False):
                from PIL import Image
                return types.SimpleNamespace(save=lambda p: Image.fromarray(page_with_text()).save(p))
        def reader(engine, path):
            calls.append(path)
            score = confidences[len(calls) - 1]
            return [([[0, 0], [10, 0], [10, 5], [0, 5]], 'hello world', score)], False
        engine = types.SimpleNamespace(Matrix=lambda a, b: types.SimpleNamespace(a=a))
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            out = ocr_prepare.read_page(None, Page(), str(Path(folder) / 'p.png'), reader, engine)
        return calls, out

    def test_confident_reading_is_read_once(self):
        calls, _ = self.run_read([.95])
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].endswith('.ocr.png'))

    def test_weak_reading_is_retried_and_better_wins(self):
        calls, (result, _) = self.run_read([.5, .8])
        self.assertEqual(len(calls), 2)
        self.assertEqual(result[0][2], .8)

    def test_weak_reading_kept_when_retry_is_worse(self):
        _, (result, _) = self.run_read([.6, .3])
        self.assertEqual(result[0][2], .6)


if __name__ == '__main__':
    unittest.main()
