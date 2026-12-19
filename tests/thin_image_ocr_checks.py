"""A hair-thin picture must not be enlarged by the OCR model until memory runs out."""
from pathlib import Path
import sys
import unittest

import numpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ocr_guard import BoundedDetector, bounded_ocr


class ThinPictures(unittest.TestCase):
    def seen(self, height, width):
        shapes = []
        BoundedDetector(lambda picture: shapes.append(picture.shape))(numpy.zeros((height, width, 3), numpy.uint8))
        return shapes[0]

    def test_tall_rule_is_widened(self):
        self.assertEqual(self.seen(634, 2), (634, 80, 3))

    def test_other_shapes_are_left_alone(self):
        for shape in ((634, 80), (400, 300), (2, 472), (1700, 1200)):
            self.assertEqual(self.seen(*shape), (*shape, 3))

    def test_engine_without_a_text_finder_is_left_alone(self):
        engine = object()
        self.assertIs(bounded_ocr(engine), engine)

    def test_real_engine_reads_a_thin_rule_in_little_memory(self):
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            self.skipTest('RapidOCR is not installed')
        engine = bounded_ocr(RapidOCR())
        shapes, resize = [], engine.text_detector.detect.preprocess_op[0]

        def watched(data):
            out = resize(data)
            shapes.append(out['image'].shape)
            return out

        engine.text_detector.detect.preprocess_op[0] = watched
        engine(numpy.full((634, 2, 3), 0, numpy.uint8))
        self.assertLess(shapes[0][0] * shapes[0][1], 8_000_000)


if __name__ == '__main__':
    unittest.main()
