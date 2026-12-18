"""Upside-down scans are turned before OCR, and a page that reads well or cannot be read better is left alone.
The OCR engine is a stand-in that reads a picture by a corner marker; no real scan or held-out page is used."""
from pathlib import Path
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402

LINES = ['Population of the districts', 'Total persons 4,512,300', 'Males 2,300,115', 'Females 2,212,185', 'Literate 301,442']


def lines(score, texts=LINES):
    return [([[10, 10 + 20 * i], [300, 10 + 20 * i], [300, 24 + 20 * i], [10, 24 + 20 * i]], text, score) for i, text in enumerate(texts)]


def picture(path, upright=True, size=(320, 140)):
    """A white picture whose top-left pixel is black when it is upright."""
    image = Image.new('L', size, 255)
    image.putpixel((0, 0) if upright else (size[0] - 1, size[1] - 1), 0)
    image.save(path)


class Engine:
    """Good lines for an upright picture; noise for an upside-down one; a fixed result when told to."""
    def __init__(self, upright_score=.95, upside_score=.55, fixed=None):
        self.calls, self.upright_score, self.upside_score, self.fixed = 0, upright_score, upside_score, fixed

    def __call__(self, path):
        self.calls += 1
        if self.fixed is not None:
            return self.fixed, None
        with Image.open(path) as image:
            upright = image.getpixel((0, 0)) == 0
        if upright:
            return lines(self.upright_score), None
        return lines(self.upside_score, ['lPopuIation oi tbe dlstricts', 'Totai persoms 4,5I2,30O', 'Mlaes 2,3OO,II5', 'Femaies 2,2I2,I85', 'Literat 3Ol,44Z']), None


with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'scan.png')

    # An upside-down scan: the first reading is weak, the half turn reads far better and is kept.
    picture(path, upright=False)
    engine = Engine()
    result, turned = structure.upright_ocr(engine, path)
    assert turned and [t for _, t, _ in result] == LINES and engine.calls == 2, (turned, result, engine.calls)

    # Look-alike: an upright page that reads well costs no second pass.
    picture(path)
    engine = Engine()
    result, turned = structure.upright_ocr(engine, path)
    assert not turned and engine.calls == 1 and [t for _, t, _ in result] == LINES

    # Look-alike: a faint upright scan (weak everywhere); the half turn reads no better, so nothing changes.
    engine = Engine(upright_score=.6, upside_score=.55)
    result, turned = structure.upright_ocr(engine, path)
    assert not turned and engine.calls == 2 and [t for _, t, _ in result] == LINES, (turned, engine.calls)

    # Look-alike: a weak reading where the half turn is only a little better is not enough to turn the page.
    picture(path, upright=False)
    engine = Engine(upright_score=.8, upside_score=.75)
    result, turned = structure.upright_ocr(engine, path)
    assert not turned and result[0][1] != LINES[0], (turned, result)

    # Look-alike: a few short lines (a caption, a stamp) are too little to judge, whatever their confidence.
    engine = Engine(fixed=lines(.4, ['Fig 1', 'p. 7']))
    result, turned = structure.upright_ocr(engine, path)
    assert not turned and engine.calls == 1

    # A clean upright page that scores about 0.90 does not pay for a second pass (the old cut was 0.92).
    picture(path)
    engine = Engine(upright_score=.90)
    result, turned = structure.upright_ocr(engine, path)
    assert not turned and engine.calls == 1 and [t for _, t, _ in result] == LINES, (turned, engine.calls)

    # An upside-down page the engine reads line by line correctly, but last line first: most lines were
    # flipped, so it is put in upright order and place with no second pass.
    picture(path, upright=False)
    engine = Engine(fixed=lines(.95, LINES[::-1]))
    engine.flipped = 1.0
    result, turned = structure.upright_ocr(engine, path)
    assert turned and engine.calls == 1 and [t for _, t, _ in result] == LINES, (turned, engine.calls, [t for _, t, _ in result])
    tops = [min(y for _, y in box) for box, _, _ in result]
    assert tops == sorted(tops) and all(box[0][0] < 100 for box, _, _ in result), result
    # Look-alike: the same reading when few lines were flipped is an upright page and stays as it is.
    engine = Engine(fixed=lines(.95, LINES))
    engine.flipped = .2
    result, turned = structure.upright_ocr(engine, path)
    assert not turned and engine.calls == 1 and [t for _, t, _ in result] == LINES

    # An empty reading stays empty with one pass.
    engine = Engine(fixed=[])
    assert structure.upright_ocr(engine, path) == ([], False) and engine.calls == 1

print('Orientation checks passed.')
