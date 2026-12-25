"""A picture the OCR engine has already read in this document is not read again."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ocr_guard  # noqa: E402
import pdf_pipeline  # noqa: E402


class Counting(ocr_guard.Engine):
    def __init__(self):
        self.calls, self.flipped = 0, None

    def __call__(self, picture):
        self.calls += 1
        self.flipped = .25
        return [[[[0, 0], [1, 0], [1, 1], [0, 1]], Path(picture).read_text(), .9]], None


class Repeats(unittest.TestCase):
    def test_same_picture_read_once(self):
        engine = Counting()
        reader = pdf_pipeline.FlipCounting(engine)
        with tempfile.TemporaryDirectory() as folder:
            first, second, other = (Path(folder) / name for name in ('a.png', 'b.png', 'c.png'))
            first.write_text('logo')
            second.write_text('logo')
            other.write_text('chart')
            read, _ = reader(str(first))
            read[0][1] = 'changed by the caller'
            engine.flipped = None
            again, _ = reader(str(second))
            self.assertEqual((engine.calls, again[0][1], reader.flipped), (1, 'logo', .25))
            self.assertEqual(reader(str(other))[0][0][1], 'chart')
            self.assertEqual(engine.calls, 2)

    def test_stand_in_reads_every_time(self):
        calls = []
        reader = pdf_pipeline.FlipCounting(lambda picture: (calls.append(picture), None))
        reader('same.png')
        reader('same.png')
        self.assertEqual(len(calls), 2)


if __name__ == '__main__':
    unittest.main()
