"""Page preparation for local OCR of scanned pages.

A scan is read from a larger, cleaner picture than the review image: dark scanner edges are painted out, the
uneven lighting is divided away, noise is removed and the contrast is stretched. Pages that still read weakly
are read once more as they were drawn, and the better reading is kept.
"""
import math
from pathlib import Path

import numpy as np

from structure import ocr_weight

OCR_ZOOM = 3.0                 # 216 dpi for a page drawn at 72 points to the inch
OCR_MAX_PIXELS = 12_000_000    # keeps memory modest on large sheets
WEAK_READING = 0.9             # mean confidence per letter below which a second reading is tried


def strip_borders(gray):
    """The picture with dark scanner edges (up to a sixth of each side) painted white; the size is unchanged."""
    out = gray.copy()
    limit = np.percentile(gray, 50) * .45
    for axis, size in ((0, gray.shape[1]), (1, gray.shape[0])):
        profile = gray.mean(axis=axis)
        reach = size // 6
        low = 0
        while low < reach and profile[low] < limit:
            low += 1
        high = 0
        while high < reach and profile[size - 1 - high] < limit:
            high += 1
        if axis == 0:
            if low:
                out[:, :low + 2] = 255
            if high:
                out[:, size - high - 2:] = 255
        else:
            if low:
                out[:low + 2, :] = 255
            if high:
                out[size - high - 2:, :] = 255
    return out


def flatten(gray):
    """The picture with the paper's uneven brightness divided away."""
    import cv2
    small = cv2.resize(gray, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
    background = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    background = cv2.medianBlur(background, 31)
    background = cv2.resize(background, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
    return cv2.divide(gray, np.maximum(background, 1), scale=255)


def stretch(gray):
    """The picture with its ink at black and its paper at white."""
    low, high = np.percentile(gray, .5), np.percentile(gray, 70)
    return np.clip((gray.astype(np.float32) - low) * 255 / max(high - low, 1), 0, 255).astype(np.uint8)


def prepare(gray):
    """Gray picture (uint8) cleaned for OCR."""
    import cv2
    return stretch(cv2.fastNlMeansDenoising(flatten(strip_borders(gray)), None, 12, 5, 15))


def zoom_for(page):
    """The drawing scale for reading a page, lowered for sheets that would be too large; 0 when no gain."""
    zoom = min(OCR_ZOOM, math.sqrt(OCR_MAX_PIXELS / max(page.rect.width * page.rect.height, 1)))
    return zoom if zoom >= 2 else 0


def scaled(result, factor):
    """An OCR result with every box moved by `factor` (boxes read from a larger picture map back to the review image)."""
    return [([[x * factor, y * factor] for x, y in points], text, score) for points, text, score in result or []]


def stronger_reading(result, turned, reader, path):
    """(result, turned) of the prepared picture at `path`, read again with the medium model when it is installed.

    The medium model reads degraded print better (more facts on weak scans in the project's measurements) but
    takes several times as long, so it runs only when its model files are present (see ocr_guard.medium_ready).
    The reading with more confident text wins. Both readings are in the picture's pixels.
    """
    import ocr_guard
    if not ocr_guard.medium_ready():
        return result, turned
    try:
        better, better_turned = reader(ocr_guard.medium_engine(), path)
    except Exception:  # noqa: BLE001 - the medium model is a bonus: keep the first reading if it cannot run
        return result, turned
    if better and ocr_weight(better) > ocr_weight(result):
        return better, better_turned
    return result, turned


def read_page(engine, page, path, reader, pdfengine):
    """(result, turned) of a whole page, in the coordinates of the review image at `path` (drawn at zoom 1.5).

    `reader` is structure.upright_ocr. The page is read from a prepared picture drawn at a larger scale; when
    that reading is weak the page as drawn is read too and the one with more confident text wins.
    """
    from PIL import Image
    zoom = zoom_for(page)
    try:
        import cv2  # noqa: F401
    except ImportError:
        zoom = 0
    if not zoom:
        return reader(engine, path)
    big = f'{path}.ocr.png'
    try:
        pixmap = page.get_pixmap(matrix=pdfengine.Matrix(zoom, zoom), alpha=False)
        pixmap.save(big)
        with Image.open(big) as picture:
            gray = np.array(picture.convert('L'))
        Image.fromarray(prepare(gray)).save(big)
        del gray
        result, turned = reader(engine, big)
        result, turned = stronger_reading(result, turned, reader, big)
        result = scaled(result, 1.5 / zoom)
        letters = sum(len(t.strip()) for _, t, _ in result)
        if not letters or ocr_weight(result) / letters >= WEAK_READING:  # a blank page is not read twice
            return result, turned
        plain_result, plain_turned = reader(engine, path)
        if ocr_weight(plain_result) > ocr_weight(result):
            return plain_result, plain_turned
        return result, turned
    finally:
        Path(big).unlink(missing_ok=True)
