"""Find repeated margin-image candidates; repetition never implies insignificance."""
from collections import defaultdict
import hashlib
import json

import pdfengine


def margin_image(bounds, page):
    """A deliberately narrow geometry filter, not a semantic logo classifier."""
    if bounds.is_empty or bounds.is_infinite or page.is_empty:
        return False
    if bounds.get_area() > page.get_area() * .02:
        return False
    horizontal = ((bounds.y1 <= page.y0 + page.height * .12
                   or bounds.y0 >= page.y1 - page.height * .12)
                  and bounds.width <= page.width * .25)
    vertical = ((bounds.x1 <= page.x0 + page.width * .12
                 or bounds.x0 >= page.x1 - page.width * .12)
                and bounds.height <= page.height * .25)
    return horizontal or vertical


def discover(document):
    """Return image placements and candidates repeated on at least three pages.

    Fingerprint the rendered region, including masks, transforms and anything
    overlapping it. Include its relative position, so moving the same artwork
    into the body cannot inherit a margin approval. Text-overlapping regions
    are excluded. These strict rules prefer missed candidates to hidden content.
    """
    placements, groups = [], defaultdict(list)
    for number, page in enumerate(document, 1):
        if page.rotation:
            page.remove_rotation()
        images = page.get_image_info()
        placements.append(images)
        words = None  # reading the page's text is costly, so only when some picture sits in a margin
        for index, info in enumerate(images):
            bounds = pdfengine.Rect(info['bbox']) & page.rect
            if not margin_image(bounds, page.rect):
                continue
            if words is None:
                words = [pdfengine.Rect(w[:4]) for w in page.get_text('words')]
            if any(bounds.intersects(w) for w in words):
                continue
            preview = page.get_pixmap(matrix=pdfengine.Matrix(2, 2), clip=bounds, alpha=False)
            position = [round((bounds.x0 - page.rect.x0) / page.rect.width, 5),
                        round((bounds.y0 - page.rect.y0) / page.rect.height, 5),
                        round(bounds.width / page.rect.width, 5), round(bounds.height / page.rect.height, 5)]
            digest = hashlib.sha256(json.dumps([preview.width, preview.height, position]).encode()
                                    + preview.samples).hexdigest()
            groups[digest].append({'page': number, 'index': index, 'bbox': list(bounds)})
    candidates = []
    for digest, occurrences in groups.items():
        pages = sorted({item['page'] for item in occurrences})
        if len(pages) >= 3:
            candidates.append({'id': digest, 'pages': pages, 'occurrences': occurrences,
                               'preview': f'decoration-{digest}.png',
                               'reason': 'identical rendered margin image on at least three pages; meaning not assessed'})
    return placements, candidates


def save_previews(document, candidates, folder):
    for item in candidates:
        first = item['occurrences'][0]
        page = document[first['page'] - 1]
        page.get_pixmap(matrix=pdfengine.Matrix(2, 2), clip=pdfengine.Rect(first['bbox']),
                        alpha=False).save(str(folder / item['preview']))
