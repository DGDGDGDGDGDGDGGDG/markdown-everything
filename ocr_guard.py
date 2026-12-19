"""Keeps the local OCR model's memory use bounded."""


class BoundedDetector:
    """The OCR engine's text finder, kept from enlarging a hair-thin picture to hundreds of megapixels.

    It scales a picture until its shorter side is 736 px, so a 2 x 634 px rule drawn as an image became
    736 x 233,000 px and took over 20 GB of memory. A very tall picture is widened with white on the right,
    which leaves every position unchanged. Very wide ones already skip the text finder.
    """
    def __init__(self, detect):
        self.detect = detect

    def __call__(self, picture):
        height, width = picture.shape[:2]
        if height > 8 * width:
            import numpy
            blank = numpy.full((height, -(-height // 8) - width, *picture.shape[2:]), 255, dtype=picture.dtype)
            picture = numpy.concatenate([picture, blank], axis=1)
        return self.detect(picture)

    def __getattr__(self, name):
        return getattr(self.detect, name)


def bounded_ocr(engine):
    """The OCR engine with its memory use bounded for any picture shape."""
    if getattr(engine, 'text_detector', None) is not None:
        engine.text_detector = BoundedDetector(engine.text_detector)
    return engine
