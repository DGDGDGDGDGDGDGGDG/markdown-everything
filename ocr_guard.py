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
        result = self.engine(bounded_picture(picture))
        if getattr(result, 'txts', None) is None or getattr(result, 'boxes', None) is None or len(result.txts) == 0:
            return None, None
        return [[box.tolist(), text, float(score)] for box, text, score in zip(result.boxes, result.txts, result.scores)], None

    def load(self, source):
        from rapidocr.utils.load_image import LoadImage
        return LoadImage()(source)
