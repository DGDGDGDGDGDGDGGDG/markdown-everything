"""The OCR engine wrapper keeps the old result format, counts flipped lines and bounds picture shapes."""
from pathlib import Path
import sys
import types
import unittest

import numpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ocr_guard import Engine


class Stand:
    """Looks like the library's engine: a classifier step and a call returning boxes, texts and scores."""
    def __init__(self, labels, texts):
        self.labels, self.texts, self.seen = labels, texts, []
        self.text_cls = types.SimpleNamespace(cls_thresh=.9)

    def cls_and_rotate(self, crops):
        return crops, types.SimpleNamespace(cls_res=self.labels)

    def __call__(self, picture, **switches):
        self.seen.append(picture.shape)
        self.__dict__.setdefault('switches', {}).update(switches)  # kept between calls, as the library does
        if not self.switches.get('use_det', True):
            return types.SimpleNamespace(boxes=None, txts=tuple(self.texts), scores=tuple(.95 for _ in self.texts))
        self.cls_and_rotate([picture])
        box = numpy.array([[1, 2], [30, 2], [30, 9], [1, 9]])
        return types.SimpleNamespace(boxes=numpy.array([box] * len(self.texts)), txts=tuple(self.texts),
                                     scores=tuple(.95 for _ in self.texts))


class EngineChecks(unittest.TestCase):
    def test_result_is_lines_of_box_text_score(self):
        engine = Engine(Stand([('0', .99)], ['Total 4,512']))
        lines, extra = engine(numpy.zeros((100, 100, 3), numpy.uint8))
        self.assertIsNone(extra)
        self.assertEqual(lines, [[[[1, 2], [30, 2], [30, 9], [1, 9]], 'Total 4,512', .95]])

    def test_nothing_read_is_none(self):
        lines, _ = Engine(Stand([], []))(numpy.zeros((100, 100, 3), numpy.uint8))
        self.assertIsNone(lines)

    def test_flipped_share_counts_confident_180_labels(self):
        stand = Stand([('180', .99), ('180', .5), ('0', .99), ('180', .95)], ['a'])
        engine = Engine(stand)
        engine(numpy.zeros((100, 100, 3), numpy.uint8))
        self.assertEqual(engine.flipped, .5)
        stand.labels = []
        engine(numpy.zeros((100, 100, 3), numpy.uint8))
        self.assertIsNone(engine.flipped)

    def test_a_page_is_still_read_after_a_single_line(self):
        engine = Engine(Stand([], ['a']))
        blank = numpy.zeros((100, 100, 3), numpy.uint8)
        self.assertEqual(engine.line(blank), ('a', .95))
        self.assertIsNotNone(engine(blank)[0])

    def test_thin_picture_reaches_the_library_padded(self):
        stand = Stand([], ['a'])
        Engine(stand)(numpy.zeros((634, 2, 3), numpy.uint8))
        self.assertEqual(stand.seen, [(634, 80, 3)])


if __name__ == '__main__':
    unittest.main()
