"""Loads the optional local OCR engine and keeps its memory use bounded."""
import importlib.util

MISSING = 'local OCR is not installed (pip install ".[ocr]")'


class OcrNotInstalled(RuntimeError):
    def __init__(self):
        super().__init__(MISSING)


def installed():
    try:
        return importlib.util.find_spec('rapidocr') is not None
    except ValueError:  # a stand-in module already loaded, without a spec
        return True


def load_engine():
    """A new OCR engine; OcrNotInstalled when the optional package is absent.

    Calling it returns `(lines, None)` with lines as `[box, text, score]` (None when nothing was read),
    and `flipped` is the share of lines the angle classifier turned upside-up in the last call.
    """
    try:
        from rapidocr import RapidOCR
    except ImportError:
        if installed():
            raise  # installed but broken: keep the real error
        raise OcrNotInstalled() from None
    engine = RapidOCR()
    # a stand-in without the library's classifier step (the tests' fake engines) is used as it is
    if not hasattr(engine, 'cls_and_rotate'):
        return engine
    from rapidocr.utils.log import logger
    logger.setLevel('ERROR')  # the library reports every model it loads
    return Engine(engine)


MEDIUM_FILES = ('PP-OCRv6_det_medium.onnx', 'PP-OCRv6_rec_medium.onnx')
_medium = []
_medium_failed = []  # set once the medium engine could not be built (for example no network)


def medium_ready():
    """True when the larger PP-OCRv6 medium model may be used: its files are already in the library's model
    folder (put there by a first run with MARKDOWN_OCR_MEDIUM=1, which downloads them, about 140 MB);
    MARKDOWN_OCR_MEDIUM=0 turns it off."""
    import os
    if os.environ.get('MARKDOWN_OCR_MEDIUM') == '0':  # switched off (the tests use fake engines)
        return False
    if os.environ.get('MARKDOWN_OCR_MEDIUM') == '1':
        return installed()
    if not installed():
        return False
    import rapidocr
    from pathlib import Path
    folder = Path(rapidocr.__file__).parent / 'models'
    return all((folder / name).exists() for name in MEDIUM_FILES)


def medium_engine():
    """The OCR engine with the medium models, built once and kept (about 1.3 GB at its peak on a large page)."""
    if _medium_failed:
        raise _medium_failed[0]  # do not retry the download on every scanned page
    if not _medium:
        from rapidocr import ModelType, OCRVersion, RapidOCR
        try:
            engine = RapidOCR(params={'Det.model_type': ModelType.MEDIUM, 'Det.ocr_version': OCRVersion.PPOCRV6,
                                      'Rec.model_type': ModelType.MEDIUM, 'Rec.ocr_version': OCRVersion.PPOCRV6})
        except Exception as error:  # noqa: BLE001 - remember the failure for the life of the process
            _medium_failed.append(error)
            raise
        from rapidocr.utils.log import logger
        logger.setLevel('ERROR')
        _medium.append(Engine(engine))
    return _medium[0]


# A picture whose longer side is more than this many times its shorter side is padded with white (at the
# right or bottom, so every position stays unchanged). The text finder enlarges the shorter side to 736 px,
# so a hair-thin picture (2 x 634 px) became a multi-gigabyte array and exhausted memory.
MAX_ASPECT = 8
# Pictures with a side under this are padded to it: the models fail on slivers of a few pixels.
MIN_SIDE = 32


def bounded_picture(picture):
    """The picture, padded with white so neither its shape nor its aspect ratio can blow up memory."""
    import numpy
    height, width = picture.shape[:2]
    new_height = max(height, MIN_SIDE, -(-width // MAX_ASPECT))
    new_width = max(width, MIN_SIDE, -(-height // MAX_ASPECT))
    if (new_height, new_width) == (height, width):
        return picture
    blank = numpy.full((new_height, new_width, *picture.shape[2:]), 255, dtype=picture.dtype)
    blank[:height, :width] = picture
    return blank


class Engine:
    """The RapidOCR engine with bounded memory use and the older call and result format."""
    def __init__(self, engine):
        self.engine, self.flipped = engine, None
        classify = getattr(engine, 'cls_and_rotate', None)
        if classify is not None:
            def counted(crops):
                turned, result = classify(crops)
                labels = result.cls_res or []
                threshold = getattr(getattr(engine, 'text_cls', None), 'cls_thresh', .9)
                self.flipped = (sum(1 for label, score in labels if '180' in str(label) and score > threshold) / len(labels)
                                if labels else None)
                return turned, result
            engine.cls_and_rotate = counted

    def __call__(self, picture):
        import numpy
        self.flipped = None
        if isinstance(picture, (str, bytes)) or hasattr(picture, 'read') or hasattr(picture, '__fspath__'):
            picture = self.load(picture)
        elif not isinstance(picture, numpy.ndarray):
            picture = numpy.asarray(picture)
        if picture.ndim < 2 or min(picture.shape[:2]) < 1:
            return None, None
        # The library keeps these switches from one call to the next, so line() would leave text finding off.
        result = self.engine(bounded_picture(picture), use_det=True, use_cls=True, use_rec=True)
        if getattr(result, 'txts', None) is None or getattr(result, 'boxes', None) is None or len(result.txts) == 0:
            return None, None
        return [[box.tolist(), text, float(score)] for box, text, score in zip(result.boxes, result.txts, result.scores)], None

    def line(self, picture):
        """(text, score) of a picture of one line of text, read without looking for text in it first."""
        result = self.engine(bounded_picture(picture), use_det=False, use_cls=False)
        texts = getattr(result, 'txts', None)
        return (texts[0], float(result.scores[0])) if texts else ('', 0.0)

    def upright(self, picture):
        """(text, score) of one line already cut out, read as it stands: not turned over first."""
        result = self.engine(picture, use_det=False, use_cls=False, use_rec=True)
        texts = getattr(result, 'txts', None)
        return (texts[0], float(result.scores[0])) if texts else ('', 0.0)

    def load(self, source):
        from rapidocr.utils.load_image import LoadImage
        return LoadImage()(source)
