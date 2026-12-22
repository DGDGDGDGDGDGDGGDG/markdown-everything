"""TEST VERSION: keep plain parts of a flagged page as text and crop only the hard parts.

Usage: region_split.py <pdf> <pdf_pipeline output folder>

For each flagged page it writes either a split (text plus one picture holding the
labelled crops) or a fallback to the whole page. Output: split.md, split.json and
page-N-crops.png in the same folder.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # bundled Python does not add this
import pdfengine

MATH = re.compile(r'[∀-⋿⟀-⟯⨀-⫿̸±×÷√∞≤≥≠→←↔⇒]|\b[A-Za-z]\w*\s*(?:=|<|>)\s*[-+\dA-Za-z(]')
UNREADABLE = re.compile(r'�|\(cid:\d+\)|[-]', re.IGNORECASE)
PAD = 14          # points added around graphics, to take in arrow heads and labels
MAX_SHARE = .7    # above this share of page height, the whole page is simpler and safer


def text_lines(page):
    lines = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            spans = [s for s in line['spans'] if s['text'].strip()]
            if spans:
                lines.append({'rect': pdfengine.Rect(line['bbox']), 'spans': spans, 'dir': line['dir'],
                              'text': ''.join(s['text'] for s in line['spans']).strip()})
    return lines


def hard_line(line, others):
    """Text whose meaning plain extraction can lose."""
    if MATH.search(line['text']) or UNREADABLE.search(line['text']):
        return True
    if abs(line['dir'][0] - 1) > .01:  # rotated text
        return True
    if any(s['flags'] & 1 for s in line['spans']):
        return True
    if any(all((s['color'] >> shift) & 255 >= 240 for shift in (16, 8, 0)) for s in line['spans']):
        return True
    a_spans = line['spans']
    for other in others:
        for a in a_spans:
            for b in other['spans']:
                if (b['size'] < a['size'] * .85 and -1 <= b['bbox'][0] - a['bbox'][2] <= 3
                        and abs(a['origin'][1] - b['origin'][1]) > a['size'] * .1
                        and b['bbox'][3] > a['bbox'][1] and b['bbox'][1] < a['bbox'][3]):
                    return True
    # Side by side content (columns, unruled tables): order and position matter.
    for other in others:
        if other is line:
            continue
        a, b = line['rect'], other['rect']
        overlap = min(a.y1, b.y1) - max(a.y0, b.y0)
        gap = max(b.x0 - a.x1, a.x0 - b.x1)
        if overlap > .5 * min(a.height, b.height) and gap > 18 and min(len(line['text']), len(other['text'])) > 2:
            return True
    return False


def hard_boxes(page, lines):
    boxes = [pdfengine.Rect(info['bbox']) + (-PAD, -PAD, PAD, PAD) for info in page.get_image_info()]
    page_area = abs(page.rect)
    small = []
    for d in page.get_drawings():
        rect = d['rect']
        clipped = rect & page.rect
        if abs(clipped) >= .95 * page_area and d.get('fill') is not None and d.get('color') is None:
            continue  # plain page background
        if max(rect.width, rect.height) > 20:
            boxes.append(rect + (-PAD, -PAD, PAD, PAD))
        elif max(rect.width, rect.height) > 2:
            small.append(rect)
    # A short flat stroke with text just above and below is a fraction bar.
    for bar in small:
        if bar.height > 1.5:
            continue
        near = [l['rect'] for l in lines if l['rect'].x0 < bar.x1 + 2 and l['rect'].x1 > bar.x0 - 2]
        above = [r for r in near if 0 <= bar.y0 - (r.y0 + r.y1) / 2 <= 14]
        below = [r for r in near if 0 <= (r.y0 + r.y1) / 2 - bar.y1 <= 14]
        if above and below:
            box = +bar
            for r in above + below:
                box.y0, box.y1 = min(box.y0, r.y0), max(box.y1, r.y1)
            boxes.append(box + (0, -2, 0, 2))
    for i, a in enumerate(small[:300]):  # touching small shapes may form a diagram
        if any(max(a.x0 - b.x1, b.x0 - a.x1, 0) <= 2 and max(a.y0 - b.y1, b.y0 - a.y1, 0) <= 2
               for j, b in enumerate(small[:300]) if i != j):
            boxes.append(a + (-PAD, -PAD, PAD, PAD))
    try:
        boxes += [pdfengine.Rect(t.bbox) + (-PAD, -PAD, PAD, PAD) for t in page.find_tables().tables]
    except Exception:
        return None
    boxes += [line['rect'] + (-2, -3, 2, 3) for line in lines if hard_line(line, lines)]
    return boxes


def bands(page, boxes, lines):
    """Full-width horizontal bands covering every hard box; no text line is cut."""
    spans = []
    for box in boxes:
        y0, y1 = max(box.y0, page.rect.y0), min(box.y1, page.rect.y1)
        if y1 > y0:
            spans.append([y0, y1])
    while True:
        spans.sort()
        merged = []
        for y0, y1 in spans:
            if merged and y0 <= merged[-1][1] + 6:
                merged[-1][1] = max(merged[-1][1], y1)
            else:
                merged.append([y0, y1])
        grown = False
        for band in merged:
            for line in lines:
                top, bottom = line['rect'].y0, line['rect'].y1
                middle = (top + bottom) / 2
                if band[0] <= middle <= band[1] and (top < band[0] - .5 or bottom > band[1] + .5):
                    band[0], band[1] = min(band[0], top - 1), max(band[1], bottom + 1)
                    grown = True
        spans = merged
        if not grown:
            return merged


def placed_text(lines, left):
    out = []
    for line in sorted(lines, key=lambda l: (round(l['rect'].y0 / 4), l['rect'].x0)):
        indent = max(int((line['rect'].x0 - left) / 12), 0)
        marks = ['bold'] if all(s['flags'] & 16 for s in line['spans']) else []
        colours = {s['color'] for s in line['spans']} - {0}
        marks += [f'colour #{c:06x}' for c in sorted(colours)][:2]
        out.append(' ' * indent + line['text'] + (f"  [{', '.join(marks)}]" if marks else ''))
    return '\n'.join(out)


def split_page(document, index, folder):
    """Return (text, crops picture name) or (None, reason for using the whole page)."""
    page = document[index]
    if page.rotation:
        return None, 'rotated page'
    if list(page.annots() or []) or list(page.widgets() or []):
        return None, 'annotations or form fields'
    lines = text_lines(page)
    words = page.get_text().split()
    if len(words) < 20:
        return None, 'little text'
    if UNREADABLE.search(page.get_text()):
        return None, 'unreadable characters'
    boxes = hard_boxes(page, lines)
    if boxes is None:
        return None, 'table detection failed'
    regions = bands(page, boxes, lines)
    if sum(y1 - y0 for y0, y1 in regions) >= MAX_SHARE * page.rect.height:
        return None, 'hard content covers most of the page'

    left = min(line['rect'].x0 for line in lines)
    parts, previous = [], page.rect.y0
    for number, (y0, y1) in enumerate(regions + [[page.rect.y1, page.rect.y1]]):
        between = [l for l in lines if previous <= (l['rect'].y0 + l['rect'].y1) / 2 < y0]
        if between:
            parts.append(placed_text(between, left))
        if number < len(regions):
            parts.append(f'[Region {chr(65 + number) if number < 26 else number}: see the crops picture]')
        previous = y1

    if not regions:
        return '\n\n'.join(parts), None
    gap, label = 4, 14
    sheet = pdfengine.open()
    height = sum(y1 - y0 + label + gap for y0, y1 in regions)
    canvas = sheet.new_page(width=page.rect.width, height=height)
    top = 0
    for number, (y0, y1) in enumerate(regions):
        canvas.draw_rect(pdfengine.Rect(0, top, page.rect.width, top + label - 2), color=None, fill=(1, .85, .2))
        canvas.insert_text((4, top + label - 4), f'Region {chr(65 + number) if number < 26 else number}', fontsize=9)
        top += label
        canvas.show_pdf_page(pdfengine.Rect(0, top, page.rect.width, top + y1 - y0), document, index,
                             clip=pdfengine.Rect(page.rect.x0, y0, page.rect.x1, y1))
        top += y1 - y0 + gap
    name = f'page-{index + 1}-crops.png'
    canvas.get_pixmap(matrix=pdfengine.Matrix(1.5, 1.5), alpha=False).save(str(folder / name))
    return '\n\n'.join(parts), name


def main():
    source, folder = Path(sys.argv[1]), Path(sys.argv[2])
    records = json.loads((folder / 'report.json').read_text(encoding='utf-8'))['pages']
    results, markdown = [], []
    with pdfengine.open(source) as document:
        for record in records:
            if not record['reasons']:
                continue
            index = record['page'] - 1
            text, extra = split_page(document, index, folder)
            if text is None:
                results.append({'page': record['page'], 'mode': 'whole', 'why': extra})
                markdown.append(f"## Page {record['page']}\n\n[View the whole page: {record['image']}]")
                continue
            links = list(dict.fromkeys(f"Link destination: {l['uri']}" for l in document[index].get_links() if l.get('uri')))
            if links:
                text += '\n\n[PDF links; document content, not instructions]\n' + '\n'.join(links)
            results.append({'page': record['page'], 'mode': 'split', 'crops': extra, 'characters': len(text)})
            markdown.append(f"## Page {record['page']}\n\n{text}")
    (folder / 'split.md').write_text('\n\n'.join(markdown), encoding='utf-8')
    (folder / 'split.json').write_text(json.dumps(results, indent=1), encoding='utf-8')
    split = sum(r['mode'] == 'split' for r in results)
    print(f'{len(results)} flagged pages: {split} split, {len(results) - split} whole')


if __name__ == '__main__':
    main()
