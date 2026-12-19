"""A hair-thin picture must not be enlarged by the OCR model until memory runs out."""
from pathlib import Path
import sys
import unittest

import numpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ocr_guard import bounded_picture


class ThinPictures(unittest.TestCase):
    def test_tall_rule_is_widened_to_one_eighth(self):
        self.assertEqual(bounded_picture(numpy.zeros((634, 2, 3), numpy.uint8)).shape, (634, 80, 3))

    def test_wide_rule_is_heightened(self):
        self.assertEqual(bounded_picture(numpy.zeros((2, 634, 3), numpy.uint8)).shape, (80, 634, 3))

    def test_sliver_is_padded_to_a_minimum(self):
        self.assertEqual(bounded_picture(numpy.zeros((10, 3000), numpy.uint8)).shape, (375, 3000))
        self.assertEqual(bounded_picture(numpy.zeros((5, 5, 3), numpy.uint8)).shape, (32, 32, 3))

    def test_padding_is_white_and_keeps_positions(self):
        picture = numpy.zeros((634, 2, 3), numpy.uint8)
        out = bounded_picture(picture)
        self.assertTrue((out[:, :2] == 0).all() and (out[:, 2:] == 255).all())

    def test_other_shapes_are_left_alone(self):
        for shape in ((634, 80), (400, 300), (100, 472), (1700, 1200)):
            picture = numpy.zeros((*shape, 3), numpy.uint8)
            self.assertIs(bounded_picture(picture), picture)

    def test_real_engine_reads_thin_pictures_in_little_memory(self):
        try:
            import resource
            from ocr_guard import load_engine
            engine = load_engine()
        except ImportError:
            self.skipTest('OCR or resource module is not available')
        engine(numpy.full((100, 400, 3), 255, numpy.uint8))  # load the models first
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        for shape in ((634, 2), (2, 634), (10, 3000), (3000, 10), (1, 1)):
            result, _ = engine(numpy.zeros((*shape, 3), numpy.uint8))
            self.assertTrue(result is None or isinstance(result, list))
        grown = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before  # kilobytes on Linux
        self.assertLess(grown, 2_000_000)


if __name__ == '__main__':
    unittest.main()
