"""A scan read weakly by the small model is read again with the medium model when that is installed."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ocr_guard  # noqa: E402
import ocr_prepare  # noqa: E402

BOX = [[0, 0], [100, 0], [100, 20], [0, 20]]


class Medium:
    def __init__(self, result):
        self.result = result

    def __call__(self, path):
        return self.result, False


def reader(engine, path):
    return engine(path)


class Escalation(unittest.TestCase):
    def test_medium_reading_wins_when_it_holds_more_confident_text(self):
        small = [(BOX, 'Fedral Regster', .7)]
        medium = [(BOX, 'Federal Register', .95), (BOX, 'Notice of rule', .9)]
        with patch.object(ocr_guard, 'medium_ready', return_value=True), \
                patch.object(ocr_guard, 'medium_engine', return_value=Medium(medium)):
            result, turned = ocr_prepare.stronger_reading(small, False, reader, 'x.png')
        self.assertEqual(result, medium)
        self.assertFalse(turned)

    def test_small_reading_kept_when_medium_reads_less(self):
        small = [(BOX, 'Federal Register notice', .95)]
        with patch.object(ocr_guard, 'medium_ready', return_value=True), \
                patch.object(ocr_guard, 'medium_engine', return_value=Medium([(BOX, 'Fed', .5)])):
            self.assertEqual(ocr_prepare.stronger_reading(small, False, reader, 'x.png')[0], small)

    def test_nothing_changes_without_the_medium_files(self):
        small = [(BOX, 'Federal', .7)]
        with patch.object(ocr_guard, 'medium_ready', return_value=False), \
                patch.object(ocr_guard, 'medium_engine', side_effect=AssertionError('must not load')):
            self.assertEqual(ocr_prepare.stronger_reading(small, False, reader, 'x.png'), (small, False))

    def test_medium_failure_keeps_the_small_reading(self):
        small = [(BOX, 'Federal', .7)]
        with patch.object(ocr_guard, 'medium_ready', return_value=True), \
                patch.object(ocr_guard, 'medium_engine', side_effect=MemoryError()):
            self.assertEqual(ocr_prepare.stronger_reading(small, False, reader, 'x.png'), (small, False))

    def test_failed_medium_build_is_not_retried(self):
        import rapidocr
        calls = []

        def broken(*args, **kwargs):
            calls.append(1)
            raise OSError('no network')

        before = list(ocr_guard._medium_failed)
        ocr_guard._medium_failed.clear()
        try:
            with patch.object(rapidocr, 'RapidOCR', broken):
                for _ in range(3):
                    with self.assertRaises(OSError):
                        ocr_guard.medium_engine()
            self.assertEqual(len(calls), 1)
        finally:
            ocr_guard._medium_failed[:] = before


if __name__ == '__main__':
    unittest.main()
