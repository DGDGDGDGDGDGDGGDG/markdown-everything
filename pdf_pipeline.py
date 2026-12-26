"""Extract PDF pages to Markdown and flag pages needing visual review."""
import argparse
from collections import Counter
from difflib import SequenceMatcher
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
import unicodedata
from html import escape
from pathlib import Path
from flagcodes import coded, codes as flag_codes, details as flag_details

from markitdown import MarkItDown
import pdfminer.layout

sys.path.insert(0, str(Path(__file__).parent))  # bundled Python does not add this
import code_listing
import cross_check
import equation_layout
from figure_text import figure_areas
import headings
import outline_digits
import parallel
import textlayer
import figure_text
import folder_trees
import ocr_prepare
import overlines
import pdfengine
import page_tidy
import picture_text
import screen_flows
import positions
import structure
import vector_chart
import decorations
import first_reading
import conversion_metadata
from pages import parse_pages
import ocr_guard
from ocr_guard import MISSING, OcrNotInstalled, installed, load_engine


def lost_spaces(content, text):
    """Long runs of letters that the page does not hold: the first reader dropped the spaces between words."""
    low = text.lower()
    return sum(word.lower() not in low for word in re.findall(r'[A-Za-z]{24,}', content)) >= 2


def _stable_box_grouping():
    """Make pdfminer, which reads for MarkItDown, give one page the same text order on every run.

    It breaks ties between equally distant text boxes by their memory address. Here id() inside its layout module
    numbers the boxes in the order it first meets them instead.
    """
    group = pdfminer.layout.LTLayoutContainer.group_textboxes
    if getattr(group, 'in_reading_order', False):
        return  # already patched: a worker process loads this file twice, as the main script and as a module

    def in_reading_order(self, laparams, boxes):
        order = {}
        pdfminer.layout.id = lambda box: order.setdefault(id(box), len(order))
        try:
            return group(self, laparams, boxes)
        finally:
            del pdfminer.layout.id

    in_reading_order.in_reading_order = True
    pdfminer.layout.LTLayoutContainer.group_textboxes = in_reading_order


_stable_box_grouping()


def tokens(text):
    return re.findall(r'\w+', text.casefold())


def native_table_markdown(table):
    return structure.table_markdown(table)


def grid_written(native_table, content):
    """True when every data row of the grid is already in the text, raised-figure marks aside: the page text marks
    them, a grid does not (or holds them escaped)."""
    # only a note mark set off by a space is such a mark; a power or a subscript is part of the value
    bare = lambda s: ''.join(re.sub(r'(?:\s<su[bp]>\s*|<su[bp]>\s+)([^<]*)</su[bp]>', r' \1', s).split())
    written = bare(content)
    return all(bare(row) in written for row in native_table.splitlines()[2:])


def address_shown(note, content):
    """True for a link destination that the page text already shows whole, so listing it would only repeat it."""
    if not note.startswith('Link destination: '):
        return False
    address = re.escape(note[len('Link destination: '):])
    return re.search(rf'(?<![\w/=]){address}(?![\w/=?&#%~+-]|\.\w)', content) is not None


def ocr_trail(table):
    """Notes and source lines read below a scanned table, as plain text after it."""
    return ''.join('\n\n' + line for line in table.get('trail', []) if line)


def ocr_lead(table):
    """Title or caption lines read above a scanned table, as plain text before it."""
    return ''.join(line + '\n\n' for line in table.get('lead', []) if line)


def on_page(char, page_rect):
    """True when a character from get_text('rawdict') lies on the page.

    The second letter of a split ligature ("fi" -> f, i) can arrive with an empty
    box once the layout library has been imported; an empty box never
    intersects anything, so test its origin point instead of dropping the letter.
    """
    box = pdfengine.Rect(char['bbox'])
    if box.is_empty:
        return page_rect.contains(pdfengine.Point(char['origin']))
    return box.intersects(page_rect)


OFF_PAGE_LIMIT = 600  # characters of off-page source text written out for one page


def off_page_note(pieces):
    """One line for all the text that lies outside a page: a slide export can hold thousands of one-word pieces there,
    which would bury the page. Repeats are written once, and past the limit only the number left out is given."""
    kept, used, left = [], 0, 0
    for piece in dict.fromkeys(pieces):
        if used + len(piece) > OFF_PAGE_LIMIT:
            left += 1
            continue
        kept.append(piece)
        used += len(piece) + 1
    more = f' [{left} more pieces not written; see the original]' if left else ''
    return 'Off-page PDF source text: ' + ' '.join(kept) + more


def visible_native_text(page):
    """Separate exact non-painted / off-page source glyphs, keeping visible duplicates.

    Colour is deliberately irrelevant: white text can be visible on dark artwork.
    Searchable OCR layers remain available in labelled saved extras, not discarded.
    """
    traces = page.get_texttrace()
    def key(codepoint, origin):
        return codepoint, round(origin[0], 2), round(origin[1], 2)
    visible = {key(c[0], c[2]) for s in traces if s['type'] != 3
               for c in s['chars'] if pdfengine.Rect(c[3]).intersects(page.rect)}
    blocked, extras, beyond = set(), [], []
    for span in traces:
        hidden = span['type'] == 3
        outside = not pdfengine.Rect(span['bbox']).intersects(page.rect)
        if not hidden and not outside:
            continue
        label = 'Non-painted PDF source text (render mode 3)' if hidden else 'Off-page PDF source text'
        text = ''.join(chr(c[0]) for c in span['chars'])
        if hidden:
            extras.append(label + ': ' + text)
        elif text.strip():
            beyond.append(text.strip())
        if hidden:
            blocked.update(key(c[0], c[2]) for c in span['chars'] if key(c[0], c[2]) not in visible)
    if beyond:
        extras.append(off_page_note(beyond))
    if not extras:
        return None, []
    lines = []
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            kept = ''.join(c['c'] for s in line['spans'] for c in s['chars']
                           if key(ord(c['c']), c['origin']) not in blocked and on_page(c, page.rect))
            if kept.strip():
                lines.append(kept)
    return '\n'.join(lines), extras


def vertical_native_text(lines):
    """Explicit CJK vertical runs: top-to-bottom columns, right-to-left.

    Do not infer vertical writing from rotated Latin text or OCR boxes.
    """
    vertical = [line for line in lines if line.get('wmode') == 1 and line.get('dir', (0, 0))[1] > .9]
    joined = ''.join(s['text'] for line in vertical for s in line['spans'])
    if not re.search(r'[\u3040-\u30ff\u3400-\u9fff]', joined):
        return ''
    columns = []
    for line in sorted(vertical, key=lambda l: -l['bbox'][0]):
        x = (line['bbox'][0] + line['bbox'][2]) / 2
        tolerance = (line['bbox'][2] - line['bbox'][0]) * .3
        column = next((c for c in columns if abs(c[0] - x) <= tolerance), None)
        if column is None:
            column = [x, []]
            columns.append(column)
        column[1].append(line)
    return '\n'.join(''.join(s['text'] for l in sorted(c[1], key=lambda l: l['bbox'][1]) for s in l['spans'])
                     for c in sorted(columns, reverse=True, key=lambda c: c[0]))


def hidden_layer_lines(page):
    """Lines of the text hidden under the page (render mode 3), as a scan's searchable layer holds them.

    A scan's layer seldom draws its spaces: words are placed by position and the extractor adds the gap as a
    space. Those spaces are not in the drawn-character list, so a space is kept when hidden characters lie on
    both sides of it in the line.
    """
    traces = page.get_texttrace()
    key = lambda codepoint, origin: (codepoint, round(origin[0], 2), round(origin[1], 2))
    visible = {key(c[0], c[2]) for s in traces if s['type'] != 3 for c in s['chars']}
    hidden = {key(c[0], c[2]) for s in traces if s['type'] == 3 for c in s['chars']} - visible
    lines = []
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            kept, gap = '', False
            for char in (c for s in line['spans'] for c in s['chars']):
                if char['c'].isspace():
                    gap = gap or bool(kept)
                elif key(ord(char['c']), char['origin']) in hidden:
                    kept += (' ' if gap else '') + char['c']
                    gap = False
            if kept.strip():
                lines.append(kept.strip())
    return lines


def ocr_rows(ocr_result):
    """The OCR's words grouped into rows by height, each row a list of whitespace-separated words left to right."""
    items = sorted(((sum(p[1] for p in box) / len(box), max(p[1] for p in box) - min(p[1] for p in box), min(p[0] for p in box), text)
                    for box, text, _ in ocr_result or []), key=lambda i: i[0])
    rows = []
    for centre, height, left, text in items:
        if rows and abs(centre - rows[-1]['centre']) <= .5 * max(height, rows[-1]['height']):
            rows[-1]['items'].append((left, text))
            rows[-1]['centre'] = (rows[-1]['centre'] * (len(rows[-1]['items']) - 1) + centre) / len(rows[-1]['items'])
        else:
            rows.append({'centre': centre, 'height': height, 'items': [(left, text)]})
    return [' '.join(t for _, t in sorted(row['items'])).split() for row in rows]


_LOOKALIKES = str.maketrans('IlO|oSBZ', '11010582')


def number_key(word):
    """A number's digits with the letters OCR confuses for them mapped back; '' when the word holds no digit."""
    # A comma or dot between digit groups of three is a thousands separator and dropped; any other one is a
    # decimal point and kept, so 12.5 and 125 differ.
    text = re.sub(r'(?<=\d)[.,](?=\d{3}(?!\d))', '', word.translate(_LOOKALIKES))
    key = re.sub(r'[^0-9A-Za-z.,]', '', text)
    key = key.strip('.,').replace(',', '.')
    return key if re.search(r'\d', word) and key.replace('.', '').isdigit() else ''


def layer_line_agrees(line, row):
    """A hidden-layer line agrees with one OCR row when its words occur in that row and every number matches there."""
    words = line.split()
    numbers = [number_key(w) for w in words if number_key(w)]
    if any(n not in {number_key(w) for w in row} for n in numbers):
        return False
    plain = tokens(' '.join(w for w in words if not number_key(w)))
    if not plain:
        return bool(numbers)
    seen = Counter(tokens(' '.join(row)))
    found = 0
    for word in plain:
        if seen[word] > 0:
            seen[word] -= 1
            found += 1
    return found >= (len(plain) if len(plain) <= 2 else .6 * len(plain))


def scan_layer(page, ocr_result):
    """A scan's hidden text, trusted line by line where the page's own OCR agrees with it, else ''.

    Used only when one picture covers the page and its text sits hidden under it. A line is kept when one row of
    the OCR holds most of its words (all of them, for a line of one or two) and every number in the line, so a
    wrong number cannot ride in on matching words; the layer is used at all only when its kept lines hold most of
    the OCR's words, so a stray or planted layer falls back to OCR.
    """
    covered = any((pdfengine.Rect(i['bbox']) & page.rect).get_area() >= .9 * page.rect.get_area() for i in page.get_image_info())
    if not covered:
        return ''
    rows = ocr_rows(ocr_result)
    total = sum(len(tokens(t)) for _, t, _ in ocr_result or [])
    kept = [line for line in hidden_layer_lines(page) if any(layer_line_agrees(line, row) for row in rows)]
    if len(kept) < 3 or sum(len(tokens(l)) for l in kept) < .7 * total:
        return ''
    return '\n'.join(kept)


def novel_ocr(lines, existing):
    """Keep OCR lines unless their normalized text already occurs in extraction."""
    base = ' ' + ' '.join(tokens(existing)) + ' '
    novel = []
    for line in lines:
        normalized = ' '.join(tokens(line))
        if normalized and f' {normalized} ' not in base:
            novel.append(line)
            base += normalized + ' '
    return novel


def held_at(page, earlier, scale=1, origin=(0, 0)):
    """Test whether an OCR box, in picture pixels, stands where the page already has words: the file's own text,
    or a line read from an earlier picture (`earlier`, as (x0, y0, x1, y1, text) in page points)."""
    words = [w[:4] for w in page.get_text('words')] + [w[:4] for w in earlier]

    def held(points):
        xs, ys = [origin[0] + p[0] / scale for p in points], [origin[1] + p[1] / scale for p in points]
        return any(min(xs) <= (x0 + x1) / 2 <= max(xs) and min(ys) <= (y0 + y1) / 2 <= max(ys) for x0, y0, x1, y1 in words)

    return held


def picture_lines(result, existing, held):
    """The lines read from a picture that the page does not already have.

    A line is left out only when its words are in the text and stand at that very place. A label of a diagram or
    a cell of a pictured table is kept however often the same word occurs elsewhere on the page or in the picture.
    """
    base = ' ' + ' '.join(tokens(existing)) + ' '
    kept = []
    for points, line, _ in result or []:
        normalized = ' '.join(tokens(line))
        if normalized and not (f' {normalized} ' in base and held(points)):
            kept.append(line)
    return kept


CHART_REASON = coded('image', 'chart labels sorted by kind (axis values, categories, value labels, legend); verify values against the page')


def ocr_chart_block(result, where, content):
    """The labels of a charted picture read by OCR, sorted by kind, as a block for the page; '' when it is no chart.

    Prose lines the OCR read beside the chart follow as plain OCR unless the page already holds them.
    """
    lines, prose = structure.ocr_chart(result)
    if not lines:
        return ''
    block = f'\n\n[Chart labels read by OCR from {where}, sorted by kind; verify against the page]\n' + '\n'.join(lines)
    extra = novel_ocr(prose, content)
    if extra:
        block += '\n\n[Local OCR; verify against page]\n' + '\n'.join(extra)
    return block


FIGURE_REASON = coded('image', 'text inside a drawn figure (axis titles, tick labels, legend, boxes) rebuilt label by label; verify against the page')
PLACED_NOTE = '\n(a number in square brackets is placed by the logarithmic scale between two read ones; it was not read from the page)'
FIGURE_OCR_REASON = coded('image', 'labels of a drawn figure had no text layer and were read by OCR; verify against the page')


def outlined_numbers(page, area):
    """Tick labels the figure draws as outlined shapes, read by their shape: one line per row of numbers."""
    import numpy
    known = [item[0] for item in page._chars() if item[0].c != '\ufffd']
    image = numpy.asarray(page.get_pixmap(matrix=pdfengine.Matrix(outline_digits.ZOOM, outline_digits.ZOOM)).image.convert('L'))
    lines = []  # [centre height, run, words]: labels of different axes never share a line, even at the same height
    for item in outline_digits.read(page, area, figure_text.LABEL_REACH, known, image):
        word = '[%s]' % item[4] if item[6] else item[4]  # a number placed by the fitted scale is shown as such, not as read
        for line in lines:
            if line[1] == item[5] and abs(line[0] - (item[1] + item[3]) / 2) < 2:
                line[2].append(word)
                break
        else:
            lines.append([(item[1] + item[3]) / 2, item[5], [word]])
    return [' '.join(words) for _, _, words in lines]


DOT_LEFTOVERS = re.compile(r'(?:\s*\ufffd)+\s*$')  # what is left of a row's dot leader whose dot has no character value


def add_figure_text(page, n, output, content, tables, reasons, regions, get_ocr, ligatures=(), pictured_text=None):
    """Append the labels of each drawn figure on the page, rebuilt from the text layer or, if outlined, read by OCR.

    pictured_text collects the same labels as picture-text records; labels that could not be read are flagged."""
    pictured_text = [] if pictured_text is None else pictured_text
    try:
        plots = [r[0] for r in structure.chart_regions(page)[0]]
        areas = figure_text.figure_areas(page, [t['bbox'] for t in tables if t.get('bbox')])
        # side-by-side panels are read whole with the page text: their labels are not listed again
        panels = [pdfengine.Rect(p) for p in structure.side_panels(page)]
        areas = [a for a in areas if not any(p.intersects(pdfengine.Rect(*a)) for p in panels)]
        charted = [any(figure_text._inside(a, p) > .3 for p in plots) for a in areas]
        base = content  # the labels of one figure are never held as already written by the label block of another figure
        for number, (area, plotted) in enumerate(zip(areas, charted), 1):
            # a chart whose values were read from its shapes keeps its own labels; only the text it has not written is added
            if figure_text.word_count(page, area, areas) >= figure_text.OUTLINED_WORDS:
                labels = [textlayer.close_ligature_gaps(l, ligatures, base) for l in figure_text.figure_labels(page, area, areas)]
                numbers = novel_labels(outlined_numbers(page, area), base)
                labels = [l for l in (DOT_LEFTOVERS.sub('', l) for l in labels) if l]
                labels = novel_labels(labels, base) + numbers + novel_labels(figure_text.negative_powers(page, area), base) \
                    + novel_labels(figure_text.negative_ticks(page, area), base)
                # one label alone is added only when it is a phrase (an axis title), not a stray tick
                if len(labels) >= 2 or numbers or any(len(re.findall(r'[A-Za-z]{2,}', l)) >= 2 for l in labels):
                    pictured_text.append(picture_text.entry('figure', labels, area))
                    content += '\n\n[Text inside the figure at the top left (%d, %d), label by label; verify against the page]\n' % (area[0], area[1]) + '\n'.join('- ' + l for l in labels) + PLACED_NOTE * any('[' in l for l in numbers)
                    if FIGURE_REASON not in reasons:
                        reasons.append(FIGURE_REASON)
                continue
            signed = novel_labels(figure_text.negative_ticks(page, area), base)
            if signed:
                pictured_text.append(picture_text.entry('figure', signed, area))
                content += '\n\n[Tick labels of the figure at the top left (%d, %d) whose minus sign is drawn as a bar; verify against the page]\n' % (area[0], area[1]) + '\n'.join('- ' + l for l in signed)
                if FIGURE_REASON not in reasons:
                    reasons.append(FIGURE_REASON)
            if plotted:
                continue  # no OCR for a plot the shape reader has handled
            drawn = novel_labels(outlined_numbers(page, area), base)
            if drawn:
                pictured_text.append(picture_text.entry('figure', drawn, area))
                content += '\n\n[Numbers the figure at the top left (%d, %d) draws as outlined shapes, read by their shape; verify against the page]\n' % (area[0], area[1]) + '\n'.join('- ' + l for l in drawn) + PLACED_NOTE * any('[' in l for l in drawn)
                if FIGURE_REASON not in reasons:
                    reasons.append(FIGURE_REASON)
            clip = pdfengine.Rect(*area)
            # a picture OCR has already read (alone or with the whole page) is not read and written a second time
            if any(e['kind'] == 'ocr' and e['bbox'] and (clip & pdfengine.Rect(e['bbox'])).get_area() >= .8 * clip.get_area()
                   for e in pictured_text):
                continue
            region = output / f'page-{n}-figure-{number}.png'
            page.get_pixmap(matrix=pdfengine.Matrix(3, 3), clip=clip, alpha=False).save(str(region))
            result, _ = get_ocr()(str(region))
            held = held_at(page, [], 3, (clip.x0, clip.y0))
            written = ' ' + ' '.join(tokens(base)) + ' '
            result = [item for item in result or []
                      if not (f" {' '.join(tokens(item[1]))} " in written and held(item[0]))]
            lines = figure_text.ocr_labels(result)
            if figure_text.wants_turned_reads(result):
                turned = figure_text.sideways_labels(get_ocr(), str(region), lines)
                lines = [l for l in lines if not any(re.sub(r'\W', '', t).lower().startswith(re.sub(r'\W', '', l).lower())
                                                     and len(re.sub(r'\W', '', l)) >= 6 and l != t for t in turned)]  # a cut title
                lines += novel_labels(turned, base)
            if len(lines) >= 2:
                regions.append({'image': region.name, 'bbox': list(clip)})
                pictured_text.append(picture_text.entry('ocr', lines, area))
                content += '\n\n[Text inside the figure at the top left (%d, %d), read by OCR; verify against the page]\n' % (area[0], area[1]) + '\n'.join('- ' + l for l in lines)
                if FIGURE_OCR_REASON not in reasons:
                    reasons.append(FIGURE_OCR_REASON)
    except OcrNotInstalled:
        reasons.append(picture_text.UNREAD_REASON)
    except Exception as exc:
        reasons.append(coded('other', f'Could not read the text inside drawn figures: {exc}'))
    return content


def novel_labels(labels, content):
    """The labels that are not already in the page text (markup and spacing ignored).

    A label is held when it is a whole line, or its words stand as a run inside a short line (a printed line that
    was read from several PDF lines holds the labels of a figure side by side). A label of under four characters
    (a tick number) is held that way only by a line of figure-like pieces, never by a sentence or a heading.
    """
    lines = [re.sub(r'<[^>]+>', '', line).split() for line in content.splitlines()]
    # a chart summary line ("- Vertical axis values, top to bottom: 30, 25, 20") holds its numbers as a list after a colon:
    # the list is a short line of its own, its separators are no part of the numbers
    for line in list(lines):
        text = ' '.join(line)
        if ': ' in text:
            lines.append([w.strip(',;:') for w in text.split(': ', 1)[1].split()])
    have = {''.join(words) for words in lines}
    short = [words for words in lines if 0 < len(words) <= 14]
    figure_like = [words for words in short if all(re.fullmatch(r'[^A-Za-z]*[A-Za-z]{0,3}[^A-Za-z]*', w) for w in words)]

    def held(label):
        words = re.sub(r'<[^>]+>', '', label).split()
        if not words or ''.join(words) in have:
            return bool(words)
        pool = short if len(''.join(words)) >= 4 else figure_like
        return any(line[i:i + len(words)] == words for line in pool for i in range(len(line) - len(words) + 1))

    return [l for l in labels if not held(l)]


def held_text(page, text, scale, origin=(0, 0)):
    """Skip OCR over words already extracted, unless the file's own text is too thin or broken to trust."""
    if len(text.split()) < 20 or '\ufffd' in text:
        return None
    return structure.text_covered(page, scale, origin)


def only_decoration(drawings, clusters, words, page_rect):
    """Whether everything drawn on a page is furniture: margin marks, a line or two, a box behind text.

    Anything else, or any doubt, keeps the diagram flag: slanted or upright lines, curves, empty shapes,
    boxes side by side, or more lines than a heading and a footer need.
    """
    width, height = page_rect.width, page_rect.height
    def in_margin(r):
        return (r.y1 <= page_rect.y0 + height * .12 or r.y0 >= page_rect.y1 - height * .12
                or r.x1 <= page_rect.x0 + width * .06 or r.x0 >= page_rect.x1 - width * .06)
    rules, backdrops = 0, []
    for drawing in drawings:
        r = drawing['rect'] & page_rect
        if in_margin(r):
            continue
        if r.height <= 2 and r.width > 20:
            rules += 1
        elif (drawing.get('color') is None and r.width >= width * .4
              and any(r.x0 <= (w[0] + w[2]) / 2 <= r.x1 and r.y0 <= (w[1] + w[3]) / 2 <= r.y1 for w in words)):
            backdrops.append(r)
        else:
            return False
    side_by_side = any(min(a.y1, b.y1) > max(a.y0, b.y0) and (a.x1 <= b.x0 or b.x1 <= a.x0)
                       for i, a in enumerate(backdrops) for b in backdrops[i + 1:])
    return rules <= 2 and not side_by_side and all(in_margin(r) for r in clusters)


def same_order(markdown, *readings):
    """Whether the Markdown follows one of the page's own readings, give or take spacing and script tags."""
    words = tokens(re.sub(r'</?su[bp]>', '', markdown))
    for reading in readings:
        other = tokens(reading)
        if ''.join(other) == ''.join(words):
            return True
        matcher = SequenceMatcher(None, other, words)
        edits = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != 'equal')
        if matcher.ratio() >= .995 or edits < 4:
            return True
    return False


def layout_checks(page):
    """Find meaning carried by position or styling that plain extraction drops."""
    lines = [l for b in page.get_text('dict')['blocks'] if 'lines' in b for l in b['lines']]
    spans = [s for l in lines for s in l['spans'] if s['text'].strip()]
    if not spans:
        return False, False, []
    sizes = sorted(s['size'] for s in spans for _ in s['text'])
    body_size = sizes[len(sizes) // 2]

    raised = False
    for a in spans:
        for b in spans:
            if (b['size'] < a['size'] * .85 and -1 <= b['bbox'][0] - a['bbox'][2] <= 3
                    and abs(a['origin'][1] - b['origin'][1]) > a['size'] * .1
                    and b['bbox'][3] > a['bbox'][1] and b['bbox'][1] < a['bbox'][3]):
                raised = True

    def near_white(s):
        return all((s['color'] >> shift) & 255 >= 240 for shift in (16, 8, 0))
    white = any(near_white(s) for s in spans)

    body = [s for s in spans if s['size'] <= body_size * 1.3]
    total = sum(len(s['text']) for s in body) or 1
    colours = Counter()
    for s in body:
        colours[s['color']] += len(s['text'])
    main = colours.most_common(1)[0][0] if colours else 0
    bold_share = sum(len(s['text']) for s in body if s['flags'] & 16) / total
    styled = []
    for s in body:
        marks = []
        if s['color'] != main and colours[s['color']] / total < .5:
            marks.append(f"colour #{s['color']:06x}")
        if s['flags'] & 16 and bold_share < .5:
            marks.append('bold')
        if marks and s['text'].strip().strip('{}•‣▪◦●○■□➢❖»·:–- \uf07d'):  # a coloured bullet or colon says nothing
            styled.append(f"{', '.join(marks)}: {s['text'].strip()}")

    return raised, white, styled


LIST_MARKER = re.compile(r'(?:[•●▪■◦‣]|\[\d{1,3}\]|\d{1,3}[.)])(?=\s|$)')


def without_hanging_lines(rows):
    """Rows and left edges with each list item's continuation lines left out and a bare marker joined to its words.

    Where an item starts is told by its marker, so the lines hung under it add no layout of their own.
    """
    kept, lefts, marker = {}, [], None
    for key in sorted(rows):
        pieces = sorted(rows[key])
        if len(pieces) > 1 and LIST_MARKER.fullmatch(pieces[0][1]):
            pieces = [(pieces[0][0], pieces[0][1] + ' ' + pieces[1][1])] + pieces[2:]
        left, text = pieces[0]
        if LIST_MARKER.match(text):
            marker = left
        elif len(pieces) == 1 and marker is not None and 6 < left - marker <= 40:
            continue
        elif marker is not None and left <= marker + 6:
            marker = None
        kept[key] = pieces
        lefts += [x for x, _ in pieces]
    return kept, lefts


def plain_prose(rows, lefts):
    """Lines that start at the margin or at one paragraph indent, all but the odd row in one piece: the view would only repeat them."""
    if len(lefts) < 8:
        return False
    rows, lefts = without_hanging_lines(rows)
    if sum(len(pieces) > 1 for pieces in rows.values()) > len(lefts) // 30:
        return False
    counts = Counter(round(left / 3) for left in lefts)
    margin = counts.most_common(1)[0][0]
    indents = Counter({key: n for key, n in counts.items() if 1 < key - margin <= 14})
    indent = indents.most_common(1)[0][0] if indents else margin
    elsewhere = sum(n for key, n in counts.items() if abs(key - margin) > 1 and abs(key - indent) > 1)
    return elsewhere <= max(2, len(lefts) // 20)


def layout_view(page):
    """Text placed by position, so indentation and spatial arrangement survive."""
    rows = {}
    lefts = []
    for b in page.get_text('dict')['blocks']:
        for l in b.get('lines', []):
            text = ''.join(s['text'] for s in l['spans']).strip()
            if text:
                rows.setdefault(round(l['bbox'][1] / 4), []).append((l['bbox'][0], text))
                lefts.append(l['bbox'][0])
    if not lefts or max(lefts) - min(lefts) < 14 or plain_prose(rows, lefts):
        return ''
    base, out = min(lefts), []
    for key in sorted(rows):
        line = ''
        for x, text in sorted(rows[key]):
            column = int((x - base) / 6)
            line += ' ' * max(column - len(line), 1 if line else 0) + text
        out.append(line)
    return '\n'.join(out)


class FlipCounting:
    """The OCR engine, noting what share of the lines it turned upright before reading them (`flipped`).

    The engine reads each flipped line correctly but hands lines back in the order of the picture, so a page
    scanned upside down comes out last line first; the share lets the caller put it right without a second pass.
    The engine itself (`ocr_guard.Engine`) counts the lines its angle classifier turned.

    A picture seen before in this document, such as a logo on every slide, is not read again.
    """
    def __init__(self, engine):
        self.engine = engine
        self.readings = {} if isinstance(engine, ocr_guard.Engine) else None  # a stand-in reads every time
        if hasattr(engine, 'upright'):
            self.upright = engine.upright

    @property
    def flipped(self):
        return getattr(self.engine, 'flipped', None)

    def __call__(self, picture):
        key = None
        if self.readings is not None and isinstance(picture, str):
            key = hashlib.sha256(Path(picture).read_bytes()).digest()
            if key in self.readings:
                result, self.engine.flipped = self.readings[key]
                return copy.deepcopy(result)
        if hasattr(self.engine, 'flipped'):
            self.engine.flipped = None
        result = self.engine(picture)
        if key:
            self.readings[key] = copy.deepcopy(result), self.engine.flipped
        return result

    def line(self, picture):
        return self.engine.line(picture)


# A scan with a hidden text layer is not cleaned (see ocr_prepare), but the review picture (108 dots per inch) is
# too coarse for small or faded print, so it is read from a sharper one. A very large page is held to 3000 px on
# its longer side so memory stays bounded.
OCR_SCALE, OCR_SIDE = 200 / 72, 3000


def sharper_reading(engine, page, path):
    """(result, turned) of a whole page read at 200 dpi, in the coordinates of the review picture at `path` (1.5)."""
    scale = max(1.5, min(OCR_SCALE, OCR_SIDE / max(page.rect.width, page.rect.height)))
    big = f'{path}.ocr.png'
    try:
        page.get_pixmap(matrix=pdfengine.Matrix(scale, scale), alpha=False).save(big)
        result, turned = structure.upright_ocr(engine, big)
        result, turned = ocr_prepare.stronger_reading(result, turned, structure.upright_ocr, big)
    finally:
        Path(big).unlink(missing_ok=True)
    return ocr_prepare.scaled(result, 1.5 / scale), turned


LOW_CONFIDENCE = 0.9  # mean engine confidence per letter; MARKDOWN_OCR_CONFIDENCE overrides it


def ocr_confidence(result, threshold):
    """The OCR engine's own confidence in one page reading, or None when it read nothing.

    It is not a measure of accuracy, and engines are not comparable with each other."""
    lines = [(len(text.strip()), float(score)) for _, text, score in result or [] if text.strip()]
    if not lines:
        return None
    return {'mean': round(sum(n * score for n, score in lines) / sum(n for n, _ in lines), 3),
            'min_line': round(min(score for _, score in lines), 3),
            'low_lines': sum(score < threshold for _, score in lines), 'lines': len(lines)}


def section_paths(outline, pages):
    """For each page, every heading path on it, in bookmark order; each path is bookmark titles, outermost first.

    The first is the one carried over from the pages before (text above a new heading), then one for each
    bookmark starting on the page, so the last is the one in force at its end. [] before the first bookmark."""
    starts, stack, paths = {}, [], []
    for level, title, index in outline:
        starts.setdefault(index, []).append((level, title))
    for index in range(pages):
        here = [[title for _, title in stack]] if stack else []
        for level, title in starts.get(index, []):
            stack = [entry for entry in stack if entry[0] < level] + [(level, title)]
            here.append([title for _, title in stack])
        paths.append(here)
    return paths


REVIEW_SCALE, MAX_IMAGE_SCALE = 1.5, 4
PICTURE_SIDE = 8000  # pixels on the longer side of a picture at non-default settings
MANY_PICTURES = 200


def contents_block(outline):
    """The bookmarks as a nested list with page numbers."""
    return '## Contents\n\n' + '\n'.join(f"{'  ' * level}- {title} (page {index + 1})" for level, title, index in outline)


def mark_headings(outline, page_lines, slides, records, structured, markdown):
    """Write the headings of each page as Markdown headings, in the file and in the page records. A scanned page is
    left alone: what its text layer calls large or bold is not to be trusted."""
    titles = {}
    for level, title, index in outline:
        titles.setdefault(index + 1, []).append((level, title))
    for position, (record, page) in enumerate(zip(records, structured)):
        number = record['page']
        entries = list(titles.get(number, []))
        lines = page_lines[number - 1] if number - 1 < len(page_lines) else []
        if not slides:
            below = min(max((level for level, _ in entries), default=-1) + 1, 3)
            known = {title for _, title in entries}
            entries += [(below, title) for title in headings.subheadings(lines) if title not in known]
        if not entries or 'scan' in record['flags']:
            continue
        try:
            page['markdown'], changes = headings.mark(page['markdown'], entries)
            for at, text, span in changes:
                kept = []
                for line in page.get('lines', []):
                    if at < line['line'] < at + span:
                        continue  # joined to the line above
                    if line['line'] == at:
                        line = {**line, 'text': text}
                    elif line['line'] >= at + span:
                        line = {**line, 'line': line['line'] - span + 1}
                    kept.append(line)
                page['lines'] = kept
            markdown[position] = headings.mark(markdown[position], entries)[0]
        except Exception as exc:  # heading marks are an extra: the page itself is never lost for them
            print(f'Page {number}: could not mark the headings: {exc}', file=sys.stderr)


def extract_pdf(source, output, *, ignore_decoration=(), ocr_pages=(), password=None,
                page_images='flagged', image_scale=REVIEW_SCALE, image_format='png', link_pages=False, jobs=1,
                _part=None):
    """Extract a PDF and write the existing page-review files; return page records.

    Paths are accepted as strings or Path objects. Reviewed decoration IDs apply only
    to this invocation; unknown IDs raise ValueError. No model review is performed.
    ocr_pages (numbers, ranges such as "8-12" or "all") also runs local OCR on those whole
    pages, flagged or not; an invalid page raises ValueError.
    password opens a protected PDF; a missing or wrong one raises pdfengine.PasswordError.
    It is never written to the output folder.
    page_images 'flagged' saves page-N pictures of pages that need a look, 'all' of every page, at
    image_scale times 72 dots per inch in image_format; link_pages shows each saved one in extracted.md.
    jobs is the number of processes that convert pages at once (0 picks by page count and cores, see parallel);
    a script that passes another value than 1 needs the usual `if __name__ == '__main__':` guard.
    The extraction summary is printed just as it is for the command-line workflow.
    """
    source, output = Path(source), Path(output)
    check_picture_options(page_images, image_scale, image_format)
    # OCR reads the review picture: a 1.5x PNG. Other settings give it a private copy, so reading never changes.
    default_pictures = (image_scale, image_format) == (REVIEW_SCALE, 'png')
    output.mkdir(parents=True, exist_ok=True)
    converter = MarkItDown()
    ocr_engine = None
    ocr_error = None

    unread_pages = set()

    def unread(number, message):
        unread_pages.add(number)
        return f'\n\n[{message}; {MISSING}]'

    def get_ocr():
        nonlocal ocr_engine, ocr_error
        if _part and installed() and not ocr_guard.remote():
            raise parallel.NeedsParent()
        if ocr_engine is None and ocr_error is None:
            try:
                ocr_engine = FlipCounting(load_engine())
            except Exception as exc:
                ocr_error = str(exc)
        if ocr_engine is None:
            if ocr_error == MISSING:
                raise OcrNotInstalled()
            raise RuntimeError(ocr_error or 'OCR is unavailable')
        return ocr_engine

    records, markdown, structured = [], [], []
    try:
        threshold = float(os.environ.get('MARKDOWN_OCR_CONFIDENCE', LOW_CONFIDENCE))
    except ValueError:
        raise ValueError('MARKDOWN_OCR_CONFIDENCE must be a number between 0 and 1') from None
    with pdfengine.open(source, password=password) as document, tempfile.TemporaryDirectory() as tmp:
        if document.needs_pass:
            raise pdfengine.PasswordError(pdfengine.PASSWORD_WRONG if document.wrong_password
                                          else pdfengine.PASSWORD_NEEDED)
        if document.is_repaired:
            raise ValueError('PDF is damaged and required structural repair; conversion refused because pages or content may be missing.')
        if not document.page_count:
            raise ValueError('PDF contains no pages.')
        if document.restricted:
            print('This PDF restricts printing or copying but needs no password; converted as usual.')
        if page_images == 'all' and document.page_count > MANY_PICTURES:
            print(f'Saving a picture of all {document.page_count} pages; expect up to about '
                  f'{document.page_count} MB (--image-format jpg is smaller).')
        outline = document.outline()
        sections = section_paths(outline, document.page_count)
        page_lines, wide_pages = {}, set()  # without bookmarks the section names come from the headings on the pages
        attachments = []
        for attachment_index in range(document.embfile_count()):
            info = document.embfile_info(attachment_index)
            attachments.append('Embedded attachment (not opened or extracted): ' + json.dumps(
                {key: info.get(key) for key in ('name', 'filename', 'ufilename', 'desc', 'size')}, ensure_ascii=False))
        layers = document.get_ocgs()
        # a layer that is switched off can hide content; layers that are all on (a printer's marks layer, say) hide none,
        # so the table and layout readers run as on any page, though the text still comes from the original page
        hiding_layers = {key: v for key, v in layers.items() if not v.get('on')} if layers else {}
        image_placements, candidates = _part[1] if _part else decorations.discover(document)
        approved = set(ignore_decoration)
        unknown = approved - {item['id'] for item in candidates}
        if unknown:
            raise ValueError('unknown decoration ID(s) for this PDF: ' + ', '.join(sorted(unknown)))
        forced_ocr = parse_pages(ocr_pages, range(1, document.page_count + 1))
        added_by_request = set()
        ignored = {}
        for item in candidates:
            item['ignored'] = item['id'] in approved
            if item['ignored']:
                for occurrence in item['occurrences']:
                    ignored[(occurrence['page'], occurrence['index'])] = item['id']
        if not _part:
            decorations.save_previews(document, candidates, output)
            (output / 'decorations.json').write_text(json.dumps(candidates, indent=2), encoding='utf-8')

        def convert_page(index, page):
            n = index + 1
            ignored_ids = sorted({value for (pn, _), value in ignored.items() if pn == n})
            if page.rotation:  # same appearance, but text positions then read the right way up
                page.remove_rotation()
            if not outline:
                try:
                    if page.rect.width > page.rect.height * 1.2:
                        wide_pages.add(index)
                    page_lines[index] = headings.lines_of(page)
                except Exception:  # section names are extra: they never cost the page
                    page_lines[index] = []
            normalized_orientation = False
            shown_size = (page.rect.width, page.rect.height)
            picture_turn = 0  # degrees, anticlockwise, that bring a picture of such a page back to how it is shown
            turn_back = None  # maps a box of a page turned here back to the page as it is shown
            # A landscape table can be physically painted sideways without /Rotate.
            # Normalize only a strongly dominant quarter-turn on vector/text pages;
            # embedded-image placements were discovered in the original coordinates.
            if not image_placements[index]:
                orientations = Counter()
                for block in page.get_text('dict')['blocks']:
                    for line in block.get('lines', []):
                        if line.get('wmode') == 1:
                            continue  # native vertical writing is not sideways Latin text
                        direction = tuple(round(v) for v in line.get('dir', (1, 0)))
                        orientations[direction] += sum(len(s['text'].strip()) for s in line['spans'])
                total = sum(orientations.values())
                direction, count = orientations.most_common(1)[0] if orientations else ((1, 0), 0)
                if total and count / total > .8 and direction in ((0, -1), (0, 1)):
                    page.turn(90 if direction == (0, -1) else 270)
                    page.remove_rotation()
                    width, height = shown_size
                    turn_back = ((lambda b, h=height: (b[1], h - b[2], b[3], h - b[0])) if direction == (0, -1)
                                 else (lambda b, w=width: (w - b[3], b[0], w - b[1], b[2])))
                    picture_turn = 90 if direction == (0, -1) else -90
                    normalized_orientation = True
            single = pdfengine.open()
            single.insert_pdf(document, from_page=index, to_page=index)
            page_pdf = Path(tmp) / f'page-{n}.pdf'
            single.save(page_pdf)
            single.close()
            try:
                content = first_reading.read(str(page_pdf), converter)
            except Exception as exc:
                content = page.get_text()
                extraction_error = str(exc)
            else:
                extraction_error = None
            text = page.get_text()
            visible_body, nonvisible_metadata = visible_native_text(page)
            # Text that is hidden under the page (an OCR layer) must not feed layout helpers that read
            # positions; a stray glyph that merely lies outside the page is skipped by them.
            hidden_text = any(item.startswith('Non-painted') for item in nonvisible_metadata)
            if visible_body is not None:
                text = content = visible_body
            reasons = []
            ligatures = set()
            metadata = []
            if nonvisible_metadata and all(item.startswith('Off-page') for item in nonvisible_metadata):
                # print-shop slug lines in the margin outside the page box: kept as a note, but they hide nothing,
                # so the table and layout readers run as on any other page
                metadata.extend(nonvisible_metadata)
                nonvisible_metadata = []
                reasons.append(coded('other', 'text outside the page box kept as a note; inspect the original for stray or hidden text'))
            if nonvisible_metadata:
                reasons.append(coded('other', 'non-painted or off-page PDF source text separated from visible body; inspect saved extras and original'))
                metadata.extend(nonvisible_metadata)
            if normalized_orientation:
                content = text
                reasons.append(coded('order', 'dominant sideways text normalized by a quarter-turn; verify table structure and reading order'))
            if n == 1 and attachments:
                reasons.append(coded('other', 'PDF contains embedded attachments; their contents were not read'))
                metadata.extend(attachments)
            if layers:
                # insert_pdf does not preserve optional-content configurations. Use the
                # original page's visible text rather than the split copy's hidden layers.
                content = text
                reasons.append(coded('other', 'PDF optional-content layers present; used original visible text, verify layout and alternate layer states'))
                metadata.append('Optional-content layers: ' + json.dumps(
                    [{'name': v.get('name'), 'visible': v.get('on')} for v in layers.values()], ensure_ascii=False))
            # the tops and bottoms of fractions that page_text writes into their lines
            sides = [] if (nonvisible_metadata or hiding_layers) else structure.inline_fractions(page)
            rtl = any(unicodedata.bidirectional(c) in ('R', 'AL') for c in text)
            if rtl:
                content = text
                reasons.append(coded('order', 'right-to-left text: preserved native logical character order; verify columns and mixed-direction layout'))
            source_lines = [line for block in page.get_text('dict')['blocks'] for line in block.get('lines', [])]
            rotated_lines = [line for line in source_lines if abs(line.get('dir', (1, 0))[1]) > .1 or line.get('dir', (1, 0))[0] < 0]
            rotated_text = [] if nonvisible_metadata else [''.join(s['text'] for s in line['spans']) for line in rotated_lines]
            vertical_native = '' if nonvisible_metadata else vertical_native_text(source_lines)
            side_note = ''  # sideways lines beside a page of upright text, kept below it
            if rotated_text:
                reasons.append(coded('order', 'rotated or vertical text present; verify reading direction and table relationships'))
                if sum(len(t) for t in rotated_text) > len(text.strip()) * .5:
                    content = text
                else:
                    side_note = '\n\n[Rotated/vertical native source text; layout unresolved]\n' + '\n'.join(rotated_text)
                    content += side_note
            if vertical_native and len(vertical_native.replace('\n', '')) > len(text.strip()) * .5:
                content = vertical_native
                reasons.append(coded('order', 'explicit vertical CJK writing read top-to-bottom, columns right-to-left; verify layout'))
            try:
                annotations = list(page.annots() or [])
                if annotations:
                    reasons.append(coded('other', 'PDF annotations present; inspect highlights, ink and notes'))
                for annot in annotations:
                    info = annot.info or {}
                    value = info.get('content', '')
                    if value:
                        metadata.append(f"Annotation ({annot.type[1]}): {value}")
            except Exception as exc:
                reasons.append(coded('other', f'Could not inspect PDF annotations: {exc}'))
            try:
                widgets = list(page.widgets() or [])
                if widgets:
                    reasons.append(coded('other', 'PDF form fields present; verify relevant values'))
                for widget in widgets:
                    if widget.field_value is not None:
                        state = ''
                        if widget.field_type == pdfengine.PDF_WIDGET_TYPE_CHECKBOX:
                            state = ' [ ] (unchecked)' if str(widget.field_value).casefold() in ('off', 'false', '0', '') else ' [x] (checked)'
                        metadata.append(f'Form field {widget.field_name}: {widget.field_value}{state}')
            except Exception as exc:
                reasons.append(coded('other', f'Could not inspect PDF form fields: {exc}'))
            try:
                for link in page.get_links():
                    # one address is listed once, however many places on the page lead to it
                    if link.get('uri') and f"Link destination: {link['uri']}" not in metadata:
                        metadata.append(f"Link destination: {link['uri']}")
            except Exception as exc:
                reasons.append(coded('other', f'Could not inspect PDF links: {exc}'))
            images = [info for image_index, info in enumerate(image_placements[index])
                      if (n, image_index) not in ignored]
            if images:
                reasons.append(coded('image', 'embedded image may contain meaningful content'))
            drawings = page.get_drawings()
            def meaningful_drawing(d):
                rect = d['rect'] & page.rect
                page_area = page.rect.width * page.rect.height
                full_background = (page_area > 0 and rect.width * rect.height / page_area >= .95
                                   and d.get('fill') is not None and d.get('color') is None)
                return not full_background and max(rect.width, rect.height) > 20

            small_rects = [d['rect'] for d in drawings if not meaningful_drawing(d)
                           and d['rect'].width * d['rect'].height < page.rect.width * page.rect.height * .95
                           and max(d['rect'].width, d['rect'].height) > 2]
            def adjacent(a, b):
                dx = max(a.x0 - b.x1, b.x0 - a.x1, 0)
                dy = max(a.y0 - b.y1, b.y0 - a.y1, 0)
                return dx <= 2 and dy <= 2
            # Connected small pieces may form a diagram; isolated bullet points usually don't.
            clusters = [a for i, a in enumerate(small_rects[:300])
                        if any(adjacent(a, b) for b in small_rects[i + 1:300])]
            meaningful = [d for d in drawings if meaningful_drawing(d)]
            has_graphics = bool(meaningful or clusters)
            if len(text.split()) < 20 and (not text.strip() or images or has_graphics):
                reasons.append(coded('scan', 'little extractable text; possible scan or short visual page'))
            decorated = has_graphics and only_decoration(meaningful, clusters, page.get_text('words'), page.rect)
            if has_graphics and not decorated:
                reasons.append(coded('diagram', 'vector graphics may include charts, diagrams or tables'))
            table_found = False
            written_rows = 0  # table rows the page was rewritten with from its own checked tables
            ocr_found = []
            tables, rejected = structure.checked_tables(page)
            if nonvisible_metadata or hiding_layers:
                tables = []  # raw table/format supplements can reintroduce hidden glyphs
            columned = ''
            if normalized_orientation and not (nonvisible_metadata or hiding_layers) and structure.number_table(page):
                rows, _ = structure.page_text(page, tables, horizontal_only=True)
                content = '[Native numeric table rows after orientation normalization; verify column headers and values]\n\n' + rows
                if rotated_text:
                    content += '\n\n[Sideways marginal source text, separate from numeric rows]\n' + '\n'.join(rotated_text)
            elif not (nonvisible_metadata or hiding_layers) and (columned := structure.account_columns(page)):
                content, tables = columned, []  # a table found on one side is already there, row by row
                reasons.append(coded('order', 'two account tables set side by side: each read whole, one row to a line; verify values'))
            elif not (nonvisible_metadata or hiding_layers) and not tables and structure.number_table(page) and structure.figure_rows_scattered(page, content):
                # The first reading wrote a page of figure rows one column at a time: read each row whole instead.
                before = content
                content, _ = structure.page_text(page, tables)
                if content != before:
                    reasons.append(coded('order', 'figure rows rebuilt from the page, one row to a line; first reading wrote them by columns; verify values'))
            if not (nonvisible_metadata or hiding_layers) and not tables and structure.highlighted_prose(page) and re.search(r'^\s*\|?.*\|.*\n\s*\|?\s*:?-{3,}', content, re.MULTILINE):
                # MarkItDown can turn inline highlight boxes into table cells even
                # when the independent grid detector finds no table. Rebuild the
                # page's prose in geometric order before appending OCR and extras.
                content, _ = structure.page_text(page, [])
                reasons.append(coded('order', 'inline highlights were misread as a table; prose rebuilt in reading order, verify visually'))
            if not (nonvisible_metadata or hiding_layers or rtl or vertical_native or tables or side_note) \
                    and not re.search(r'^\s*\|', content, re.MULTILINE) and sides and (not structure.in_columns(page) or structure.two_prose_columns(page)) \
                    and not figure_areas(page):  # a rebuilt page would take a figure's labels into the text
                # The first reading wrote the top and bottom of a fraction away from the line it stands in.
                content, _ = structure.page_text(page, [])
                reasons.append(coded('order', 'stacked fractions in a line: text rebuilt in reading order with each written as top/bottom in its line; verify visually'))
            if not (nonvisible_metadata or hiding_layers or rtl or vertical_native or tables or side_note) and structure.side_panels(page):
                content, _ = structure.page_text(page, [])
                reasons.append(coded('order', 'panels drawn side by side: each read whole, left to right; verify visually'))
            if not (nonvisible_metadata or hiding_layers or rtl or vertical_native or side_note or columned) \
                    and structure.side_headings(page):
                tables = []  # a box of rules around a heading and its section is not a table
                content, _ = structure.page_text(page, [])
                reasons.append(coded('order', 'headings in the margin: each written before the text beside it; verify visually'))
            if not (nonvisible_metadata or hiding_layers or rtl or vertical_native or tables or side_note or columned) \
                    and structure.dated_columns(structure.page_words(page)) and not structure.side_panels(page):
                content, _ = structure.page_text(page, [])
                reasons.append(coded('order', 'dated entries in columns: each column read whole; verify visually'))
            if not (nonvisible_metadata or hiding_layers):
                content = structure.tidy_tables(content, page, tables)
                for step in (structure.wrapped_item_labels, structure.joined_run_ins):
                    try:
                        content = step(content, page)
                    except Exception as exc:  # an optional tidy-up never costs the page: keep the text as it was
                        reasons.append(coded('other', f'Skipped {step.__name__}: {exc}'))
                ruled = [t for t in tables if t.get('rule') and not t.get('plain')]  # a plain one is added below the text
                if not ruled and tables and not any(structure.column_joins(page)) and structure.table_body_scrambled(content, tables):
                    ruled = tables  # a grid the first reading wrote one column at a time, with its words loose around it
                if ruled and not all(row in content for t in ruled for row in native_table_markdown(t).splitlines()[2:]):
                    # Rows whose cells run over several lines come out of the first extractor with labels and values
                    # on different lines. Write the page from its own words, with each such table read by its columns.
                    original_name = f'page-{n}-first-reading.md'
                    (output / original_name).write_text(content, encoding='utf-8')
                    content, _ = structure.page_text(page, [{**t, 'rule': True} for t in tables], markdown=True)
                    written_rows = sum(len(t['rows']) + 2 for t in ruled) if all(t.get('stepped') for t in ruled) else 0
                    reasons.append(coded('table', f'table with multi-line cells rebuilt from the page by columns and rows; first reading saved as {original_name}; verify visually'))
            detected_rows = 0
            try:
                if page.find_tables().tables:
                    detected_rows = sum(t.row_count for t in page.find_tables().tables)
                    table_found = True
                    reasons.append(coded('table', 'table detected; verify structure and values'))
            except Exception:
                reasons.append(coded('table', 'table detection failed; review layout if relevant'))
            if '\ufffd' in textlayer.without_leaders(text):
                reasons.append(coded('other', 'replacement characters in extracted text'))
            content = structure.repair_cmex_codes(page, content)
            content = textlayer.fix_text(content)
            content = textlayer.drop_doubled_lines(content, text)
            content = textlayer.repair_lines(content, text)
            ligatures = set(textlayer.ligature_codes(content, text).values())
            content = textlayer.learn_ligatures(content, text)
            damaged = {key: count for key, count in textlayer.damage(content).items() if count and key != 'replacement'}
            if damaged:
                reasons.append(coded('other', 'unreadable characters in the text layer (' + ', '.join(
                    f'{count} {key}' for key, count in damaged.items()) + '); verify symbols visually'))
            if re.search(r'\(cid:\d+\)', text + '\n' + content, re.IGNORECASE):
                reasons.append(coded('other', 'unreadable PDF character codes in extracted text; verify symbols visually'))
            # Text extraction can flatten exponents, subscripts, and relationships
            # even when it retains the words. A flag is a request for inspection,
            # not evidence that any particular expression was damaged.
            spans = (span for block in page.get_text('dict')['blocks'] if 'lines' in block
                     for line in block['lines'] for span in line['spans'])
            has_superscript = any(span.get('flags', 0) & 1 for span in spans)
            math_symbols = re.search(r'[\u2200-\u22ff\u27c0-\u27ef\u2a00-\u2aff\u0338±×÷√∞≤≥≠]', text + content)
            equation = re.search(r'\b[A-Za-z]\w*\s*(?:=|<|>)\s*[-+\dA-Za-z(]', text)
            if has_superscript or math_symbols or equation:
                reasons.append(coded('formula', 'possible equation or superscript; verify relevant formulas visually'))
            pipe_rows = len(re.findall(r'^\s*\|', content, re.MULTILINE))
            detected_rows = max(detected_rows, written_rows)  # two tables of one page: one grid is no measure of both
            # Words run together (no spaces) show the first extractor lost the line layout on this page.
            run_together = any(word.lower() not in text.lower() for word in re.findall(r'[A-Za-z]{25,}', content))
            if (not (nonvisible_metadata or hiding_layers or columned) and pipe_rows >= 6
                    and ((((not tables and not table_found) or detected_rows * 4 <= pipe_rows) and (has_superscript or math_symbols or equation or '(cid:' in content))
                         or (run_together and pipe_rows >= 2 * detected_rows)
                         or structure.columns_mixed(page, content))):
                # No independent detector sees a table (or the words ran together), but the first extractor wrote many table rows
                # around formulas (and sometimes (cid:N) codes for symbols). Use the page's own text in
                # reading order and keep the first reading beside it.
                original_name = f'page-{n}-first-reading.md'
                (output / original_name).write_text(content, encoding='utf-8')
                kept_tables = structure.real_table_blocks(content, text, page.get_text(sort=True))
                own = [t for t in tables if t.get('leaders') or t.get('loose')]  # tables read from the page's own words stay tables
                content, _ = structure.page_text(page, own, markdown=True) if own else structure.page_text(page, [])
                if own:  # a block of the first reading that the page's own tables already hold is not kept again
                    held = structure.words(' '.join(c for t in own for row in [t['header'], *t['rows']] for c in row))
                    kept_tables = [k for k in kept_tables if sum((structure.words(k) - held).values()) > .3 * sum(structure.words(k).values())]
                reasons.append(coded('table', f'first extractor wrote table rows that do not match the page (no table detected, words run together, or columns mixed); text rebuilt in reading order, '
                               f'first reading saved as {original_name}; verify visually'))
                kept_tables = [k for k in kept_tables if not structure.merged_copy(k, content)]
                if kept_tables:
                    content += ('\n\n[Table rows kept from the first reading: regular rows whose every word is on the page; verify against the page]\n\n'
                                + '\n\n'.join(kept_tables))
                    reasons.append(coded('table', 'table rows of the first reading kept beside the rebuilt text'))
            words = structure.page_words(page)
            body_pairs = structure.side_figure(words, page.rect.width)[1] or structure.column_pairs(words)
            if (not (nonvisible_metadata or hiding_layers or rtl or normalized_orientation or extraction_error or columned)
                    # a page with sideways lines is judged only if they are a note beside three columns of prose or a side figure
                    and (not rotated_text or lost_spaces(content, text) or side_note and content.endswith(side_note) and (structure.set_in_three_columns(page) or body_pairs))
                    and not tables and len(text.split()) >= 10):
                # Last check between the two readers: keep the better one, or flag the page when each is better somewhere.
                # A page with a table detected is only judged when it is set in two columns of prose, where the first
                # reader may have run across the columns line by line.
                content = content.removesuffix(side_note)  # both readings are judged without the sideways lines
                joins = structure.column_joins(page)
                glued = [t for t in re.findall(r'[A-Za-z\u201c\u201d\u2018\u2019\'",.:;()\-]{24,}', content)
                         if len(re.findall(r'[a-z]', t)) >= 18 and t.lower() not in text.lower()]
                if table_found and not joins and len(glued) < 3 and not body_pairs:
                    verdict = 'first'
                else:
                    second_reading, _ = structure.page_text(page, [])
                    verdict, first_scores, second_scores = cross_check.compare(
                        content, second_reading, text, detected_rows, joins)
                    if table_found and len(glued) < 3 and (cross_check.crossed(content, joins) < 3
                                        or cross_check.crossed(second_reading, joins) * 3 > cross_check.crossed(content, joins)):
                        verdict = 'first'
                    # the first reading runs a side figure's lines into the body, or sets the running head between columns
                    apart = [cross_check.parted(reading, body_pairs) for reading in (content, second_reading)]
                    if apart[0] >= 2 and apart[1] * 3 <= apart[0]:
                        verdict = 'second'
                    # three columns of prose have one order, the page's: a reading that moved blocks of it loses
                    if apart[0] - apart[1] >= 3 and structure.set_in_three_columns(page):
                        verdict = 'second'
                if verdict == 'second':
                    original_name = f'page-{n}-first-reading.md'
                    (output / original_name).write_text(content, encoding='utf-8')
                    kept_tables = structure.real_table_blocks(content, text, page.get_text(sort=True))
                    content = second_reading
                    kept_tables = [k for k in kept_tables if not structure.merged_copy(k, content)]
                    if kept_tables:
                        content += ('\n\n[Table rows kept from the first reading: regular rows whose every word is on the page; verify against the page]\n\n'
                                    + '\n\n'.join(kept_tables))
                        reasons.append(coded('table', 'table rows of the first reading kept beside the rebuilt text'))
                    reasons.append(coded('table', 'the two text readers disagreed and the page text was better (fewer unreadable codes, false table rows or lost signs); '
                                   f'text rebuilt in reading order, first reading saved as {original_name}; verify visually'))
                elif verdict == 'neither':
                    reasons.append(coded('other', 'the two text readers disagree and neither is clearly better; compare the first reading with the page text and verify visually'))
                content += side_note
            content = structure.repair_bar_codes(page, content)
            content = textlayer.capital_case(content, page)
            if extraction_error:
                reasons.append(coded('other', 'MarkItDown failed; used PDF text extractor'))
            missing = Counter(tokens(text)) - Counter(tokens(content))
            missing_count = sum(missing.values())
            source_count = len(tokens(text))
            if missing_count >= 3 and missing_count / max(source_count, 1) >= .05:
                reasons.append(coded('other', f'MarkItDown differs from independent text extraction ({missing_count} word occurrences absent)'))
            elif any(any(ch.isdigit() for ch in word) for word in missing):
                reasons.append(coded('other', 'Number or alphanumeric token present in independent extraction but absent from Markdown'))
            # The same words can still have a different meaning if reordered.
            sorted_words = tokens(page.get_text(sort=True))
            md_words = tokens(content)
            order_disagreement = reordered = False
            if 20 <= len(sorted_words) <= 4000 and md_words:
                matcher = SequenceMatcher(None, sorted_words, md_words)
                edits = sum(max(i2 - i1, j2 - j1)
                            for tag, i1, i2, j1, j2 in matcher.get_opcodes()
                            if tag != 'equal')
                order_disagreement = matcher.ratio() < .995 and edits >= 4
                if order_disagreement and same_order(content, page.get_text(sort=True), page.get_text()):
                    order_disagreement, reordered = False, True
                if order_disagreement:
                    reasons.append(coded('order', 'Reading order differs between text extractors; verify important passages'))
            image_name = None
            regions = []
            table_alternative = None
            reading_order_alternative = None
            if (table_found or order_disagreement) and not hiding_layers and not nonvisible_metadata:
                try:
                    # The page from its own words, with the checked tables set as Markdown.
                    alternative = structure.page_text(page, [{**t, 'rule': True} for t in tables], markdown=True)[0]
                    if alternative.strip():
                        alternative_name = f'page-{n}-layout-alternative.md'
                        (output / alternative_name).write_text(alternative, encoding='utf-8')
                        if table_found:
                            table_alternative = alternative_name
                        if order_disagreement:
                            reading_order_alternative = alternative_name
                except Exception as exc:
                    reasons.append(coded('other', f'Alternative layout extraction unavailable: {exc}'))
            raised, white_text, styled = layout_checks(page)
            if raised:
                reasons.append(coded('formula', 'raised small text; possible exponent, subscript or footnote, verify visually'))
            if white_text:
                reasons.append(coded('other', 'white or invisible text present; page may differ from extracted text'))
            if styled and not reasons:
                note = '\n'.join(styled)
                content += '\n\n[Styled text on this page; colour or bold may carry meaning]\n' + note[:2000]
            if hidden_text or hiding_layers:
                fractions = []
            else:
                try:
                    fractions = structure.stacked_fractions(page, tables)
                except Exception as exc:
                    fractions = []
                    reasons.append(coded('formula', f'Could not check for fractions: {exc}'))
            if fractions:
                reasons.append(coded('formula', 'possible equation: stacked fraction; verify it visually'))
            if any(t.get('fractions') for t in tables):
                reasons.append(coded('formula', 'possible equation: stacked fraction in a table cell, written as (top)/(bottom); verify it visually'))
            if any(t.get('refilled') for t in tables):
                reasons.append(coded('table', 'table grid kept although its cell text differed from the page words; cells were refilled from the words by position; verify cell text'))
            if hidden_text or hiding_layers:
                operators = []
            else:
                try:
                    operators = structure.operator_limits(page, tables)
                except Exception as exc:
                    operators = []
                    reasons.append(coded('other', f'Could not check for sums and limits: {exc}'))
            if operators:
                reasons.append(coded('formula', 'possible equation: sum, product or limit with limits above and below; verify it visually'))
            if hidden_text or hiding_layers:
                cases = []
            else:
                try:
                    cases = structure.case_layouts(page)
                except Exception as exc:
                    cases = []
                    reasons.append(coded('other', f'Could not check for brace layouts: {exc}'))
            if cases:
                reasons.append(coded('formula', 'possible equation: large brace with rows (cases); verify it visually'))
            if hidden_text or hiding_layers:
                equations = []
            else:
                try:
                    equations = structure.equation_lines(page)
                except Exception as exc:
                    equations = []
                    reasons.append(coded('formula', f'Could not check for numbered or split equations: {exc}'))
            if equations:
                reasons.append(coded('formula', 'possible equation: numbered or split over lines; verify it visually'))
            placed_equations, coefficients = [], []
            if hidden_text or hiding_layers:
                whole_equations = []
            else:
                try:
                    whole_equations = equation_layout.equation_text(page, placed_equations, coefficients)
                except Exception as exc:
                    whole_equations = []
                    reasons.append(coded('formula', f'Could not read displayed equations as whole lines: {exc}'))
            if whole_equations:
                reasons.append(coded('formula', 'possible equation: displayed formula read as a whole line; verify it visually'))
            # A page excused from a flag above has its words in order already; a second copy adds nothing.
            if not reasons and not decorated and not reordered:
                view = layout_view(page)
                if view:
                    content += '\n\n[Positions on the page]\n```\n' + view + '\n```'
            pictured = []

            def page_picture():
                """The name of this page's saved picture, rendering it the first time."""
                name = f'page-{n}.{image_format}'
                if not pictured:
                    scale = image_scale
                    if not default_pictures:  # a very large sheet must not exhaust memory
                        scale = min(scale, PICTURE_SIDE / max(page.rect.width, page.rect.height))
                    picture = page.get_pixmap(matrix=pdfengine.Matrix(scale, scale), alpha=False)
                    if picture_turn:  # saved as the page is shown, which is what the boxes in pages.json refer to
                        picture.image.rotate(picture_turn, expand=True).save(str(output / name))
                    else:
                        picture.save(str(output / name))
                    pictured.append(name)
                return name

            def reading_picture():
                """The path of the 1.5x PNG of this page that OCR reads."""
                if default_pictures and not picture_turn:  # OCR reads a page turned here upright
                    return str(output / page_picture())
                path = Path(tmp) / f'read-{n}.png'
                if not path.is_file():
                    page.get_pixmap(matrix=pdfengine.Matrix(REVIEW_SCALE, REVIEW_SCALE), alpha=False).save(str(path))
                return str(path)

            whole_page_ocr_attempted = False
            pictured_text, read_words = [], []  # words that are pictures; where OCR found each of its lines
            unread_pictures = False

            def note_ocr(result, scale, origin=(0, 0)):
                for box, words, _ in result or []:
                    xs, ys = [p[0] / scale + origin[0] for p in box], [p[1] / scale + origin[1] for p in box]
                    read_words.append((min(xs), min(ys), max(xs), max(ys), words))
            ocr_status, confidence = None, None  # set only when the whole page was wanted read
            if reasons:
                image_name = page_picture()
                whole = (len(text.split()) < 20 or '\ufffd' in text) and not (vertical_native and not images)
                reading = None
                beside_code = []  # what a whole-page reading found outside the pictures of a page with pictured code
                if whole and images and not (hidden_text or picture_turn):
                    try:
                        reading = ocr_prepare.read_page(get_ocr(), page, reading_picture(), structure.upright_ocr, pdfengine)
                    except Exception:  # the whole-page reading below meets and reports it
                        pass
                    # a screenshot of code keeps its lines only when the picture is read by itself
                    areas = [[v * 1.5 for v in pdfengine.Rect(i['bbox']) & page.rect] for i in images]
                    if reading and not reading[1] and code_listing.pictured_code(reading[0], areas):
                        whole = False
                        beside_code = [item for item in code_listing.outside(reading[0], areas)
                                       if not code_listing.noise(item[1], float(item[2]))]
                        ocr_status, confidence = 'read', ocr_confidence(reading[0], threshold)
                if whole:
                    whole_page_ocr_attempted = True
                    try:
                        result, turned = reading or (
                            sharper_reading(get_ocr(), page, reading_picture()) if hidden_text else
                            ocr_prepare.read_page(get_ocr(), page, reading_picture(), structure.upright_ocr, pdfengine))
                        ocr_status, confidence = 'read', ocr_confidence(result, threshold)
                        found_table = structure.ocr_table(result)
                        if not turned:
                            note_ocr(result, 1.5)
                        pictured_text += [picture_text.entry('ocr', [item[1] for item in result or []], page.rect)] if result else []
                        ocr_found += structure.ocr_entries(result, None if turned else held_text(page, text, 1.5))
                        layer = scan_layer(page, result) if hidden_text else ''
                        if layer:
                            content += '\n\n[Embedded text layer of the scan, kept line by line where local OCR agrees; verify against page]\n' + layer
                            reasons.append(coded('scan', "scan's hidden text layer used where it agrees with local OCR; verify against page"))
                        ordered = structure.ocr_in_reading_order(result)
                        if turned or picture_turn:  # the boxes of a turned reading do not say where on the page they are
                            ocr_text = '\n'.join(novel_ocr([item[1] for item in ordered], content))
                        else:
                            ocr_text = '\n'.join(picture_lines(ordered, content, held_at(page, [], 1.5)))
                        if found_table and ocr_text.strip():
                            content += '\n\n[Local OCR, read as a table by columns and rows; verify against page]\n\n' + ocr_lead(found_table) + native_table_markdown(found_table) + ocr_trail(found_table)
                            reasons.append(coded('table', 'scanned table read from OCR boxes by columns and rows; verify headers, merged cells and values'
                                           + (f'; {found_table["doubtful"]} cells were read with low confidence' if found_table.get('doubtful') else '')
                                           + ('; headings that span columns are listed above the table, check which column each value is in'
                                              if found_table.get('loose_headings') else '')))
                        elif ocr_text.strip():
                            chart = ocr_chart_block(result, 'the page', content)
                            if chart:
                                content += chart
                                reasons.append(CHART_REASON)
                            else:
                                content += '\n\n[Local OCR; verify against page]\n' + ocr_text
                        if turned:
                            reasons.append(coded('scan', 'scan is turned (sideways or upside down); it was read after turning the picture upright'))
                    except OcrNotInstalled:
                        ocr_status = 'not_run'
                        unread_pictures = bool(images)
                        content += unread(n, f'Page not read by OCR: it may be a scan. Check {image_name}')
                        reasons.append(coded('scan', f'Local OCR not run: unread scan or short visual page, {MISSING}'))
                    except Exception as exc:
                        ocr_status = 'failed'
                        unread_pictures = bool(images)
                        reasons.append(coded('scan', f'Local OCR unavailable or failed: {exc}'))
                elif images:
                    # words only OCR can read, such as a heading drawn as shapes, are in no picture read below
                    if beside_code:
                        held = held_at(page, [], 1.5)
                        note_ocr(beside_code, 1.5)
                        ocr_found += structure.ocr_entries(beside_code, held_text(page, text, 1.5))
                        ocr_text = '\n'.join(picture_lines(structure.ocr_in_reading_order(beside_code), content, held))
                        if ocr_text.strip():
                            pictured_text.append(picture_text.entry('ocr', [item[1] for item in beside_code], page.rect))
                            found_table = structure.ocr_table(beside_code)
                            if found_table:
                                content += '\n\n[Local OCR, read as a table by columns and rows; verify against page]\n\n' + ocr_lead(found_table) + native_table_markdown(found_table) + ocr_trail(found_table)
                                reasons.append(coded('table', 'table read from OCR boxes by columns and rows; verify headers, merged cells and values'))
                            else:
                                content += '\n\n[Local OCR; verify against page]\n' + ocr_text
                    try:
                        # in the order they stand on the page, whatever order the file draws them in
                        for image_index, info in enumerate(sorted(images, key=lambda i: (i['bbox'][1], i['bbox'][0])), 1):
                            bounds = pdfengine.Rect(info['bbox']) & page.rect
                            if bounds.is_empty or bounds.is_infinite:
                                continue
                            region = output / f'page-{n}-image-{image_index}.png'
                            page.get_pixmap(matrix=pdfengine.Matrix(2, 2), clip=bounds, alpha=False).save(str(region))
                            regions.append({'image': region.name, 'bbox': list(bounds)})
                            result, _ = get_ocr()(str(region))
                            zoom = 2
                            code, numbered = code_listing.code_lines(get_ocr(), result, str(region))
                            if code:  # small code reads much better from a larger picture
                                page.get_pixmap(matrix=pdfengine.Matrix(3, 3), clip=bounds, alpha=False).save(str(region))
                                closer, _ = get_ocr()(str(region))
                                closer_code, closer_numbered = code_listing.code_lines(get_ocr(), closer, str(region))
                                if closer_code:
                                    result, zoom, code, numbered = closer, 3, closer_code, closer_numbered
                            result = [item for item in result or [] if not code_listing.noise(item[1], float(item[2]))]
                            if code_listing.stray(result):
                                result = []
                            held = held_at(page, read_words, zoom, (bounds.x0, bounds.y0))  # before this region is noted
                            note_ocr(result, zoom, (bounds.x0, bounds.y0))
                            if code:
                                kind = ('Code listing read by OCR from image region %d, one line per numbered line' if numbered else
                                        'Code or terminal screenshot read by OCR from image region %d, line by line') % image_index
                                pictured_text.append(picture_text.entry('ocr', [item[1] for item in result], bounds))
                                content += f'\n\n[{kind}; verify against page]\n```\n' + '\n'.join(code) + '\n```'
                                continue
                            if result:
                                pictured_text.append(picture_text.entry('ocr', [item[1] for item in result], bounds))
                            ocr_found += structure.ocr_entries(result, held_text(page, text, 2, (bounds.x0, bounds.y0)))
                            ocr_text = '\n'.join(picture_lines(result, content, held))
                            chart = ocr_chart_block(result, f'image region {image_index}', content) if ocr_text.strip() else ''
                            if chart:
                                content += chart
                                reasons.append(CHART_REASON)
                            elif ocr_text.strip():
                                content += f'\n\n[Local OCR from image region {image_index}; verify against page]\n' + ocr_text
                    except OcrNotInstalled:
                        unread_pictures = True
                        content += unread(n, f'Words inside the pictures on this page were not read. Check {image_name}')
                        reasons.append(coded('image', f'Image-region OCR not run: words inside pictures are unread, {MISSING}'))
                    except Exception as exc:
                        unread_pictures = True
                        reasons.append(coded('image', f'Image-region OCR unavailable or failed: {exc}'))
            # Short or garbled pages with reasons have had the whole page read above.
            if n in forced_ocr and not whole_page_ocr_attempted:
                image_name = page_picture()
                try:
                    result, turned = (sharper_reading(get_ocr(), page, reading_picture()) if hidden_text else
                                      ocr_prepare.read_page(get_ocr(), page, reading_picture(), structure.upright_ocr, pdfengine))
                    ocr_status, confidence = 'read', ocr_confidence(result, threshold)
                    found_table = structure.ocr_table(result)
                    held = held_at(page, read_words, 1.5)  # before this reading is noted
                    if not turned:
                        note_ocr(result, 1.5)
                    pictured_text += [picture_text.entry('ocr', [item[1] for item in result or []], page.rect)] if result and images else []
                    ocr_found += structure.ocr_entries(result, None if turned else held_text(page, text, 1.5))
                    layer = scan_layer(page, result) if hidden_text else ''
                    if layer:
                        content += '\n\n[Embedded text layer of the scan, kept line by line where local OCR agrees; verify against page]\n' + layer
                        reasons.append(coded('scan', "scan's hidden text layer used where it agrees with local OCR; verify against page"))
                    if turned or picture_turn:  # the boxes of a turned reading do not say where on the page they are
                        ocr_text = '\n'.join(novel_ocr([item[1] for item in (result or [])], content))
                    else:
                        ocr_text = '\n'.join(picture_lines(result, content, held))
                    if ocr_text.strip():
                        if found_table:
                            content += '\n\n[Local OCR of the whole page, on request, read as a table by columns and rows; verify against page]\n\n' + ocr_lead(found_table) + native_table_markdown(found_table) + ocr_trail(found_table)
                        else:
                            content += '\n\n[Local OCR of the whole page, on request; verify against page]\n' + ocr_text
                        reasons.append(coded('other', 'Requested OCR read text that the extraction does not have; verify against page'))
                        added_by_request.add(n)
                except OcrNotInstalled:
                    ocr_status = 'not_run'
                    content += unread(n, f'Requested OCR did not run. Check {image_name}')
                    reasons.append(coded('scan', f'Local OCR not run: requested page is unread, {MISSING}'))
                except Exception as exc:
                    ocr_status = 'failed'
                    reasons.append(coded('scan', f'Local OCR unavailable or failed: {exc}'))
            if confidence and confidence['mean'] < threshold:
                reasons.append(coded('low_confidence', f"OCR engine confidence is low (mean {confidence['mean']:.2f}); "
                                     'verify the page against its picture'))
            source_blocks = [] if (nonvisible_metadata or hiding_layers) else [block for block in structure.indented_source_blocks(page) if block not in content]
            if source_blocks:
                content = structure.whole_source_rows(content, source_blocks)
                content += '\n\n[Supplemental monospaced source text; leading spacing estimated, verify]\n'
                for source_block in source_blocks:
                    fence = '`' * max(3, max((len(m.group()) + 1 for m in re.finditer(r'`+', source_block)), default=3))
                    content += '\n' + fence + '\n' + source_block + '\n' + fence + '\n'
            positioned = [] if (hidden_text or hiding_layers) else structure.superscript_lines(page)
            # a top or bottom already written in its line is no superscript or subscript
            positioned = [line for line in positioned
                          if not any(mark in sides for mark in re.findall(r'<su[pb]>(.*?)</su[pb]>', line))]
            if positioned:
                content = structure.mark_in_place(content, positioned)
                content += ('\n\n[Supplemental source text with superscripts and subscripts marked; lines may be incomplete, verify]\n'
                            + '\n'.join('- ' + line for line in positioned))
            if sides and not rtl:
                content = structure.mend_inline_fractions(content, page)
            if fractions:
                content = structure.join_fractions(content, fractions)
                content += ('\n\n[Stacked fractions on this page, as (top)/(bottom); verify]\n'
                            + '\n'.join('- ' + line for line in fractions))
            if operators:
                content = structure.join_operators(content, operators)
                content += ('\n\n[Sums, products and limits, written sign<sub>below</sub><sup>above</sup>; '
                            'lines may be incomplete, verify]\n'
                            + '\n'.join('- ' + line for line in operators))
            if equations:
                content += ('\n\n[Equations with their numbers put back and = lines joined; verify]\n'
                            + '\n'.join('- ' + line for line in equations))
            if whole_equations:
                content += ('\n\n[Displayed equations read as whole lines; fractions top/bottom, roots √(...), scripts _{...} ^{...}; '
                            'verify]\n' + '\n'.join('- ' + line for line in whole_equations))
            if cases:
                content += ('\n\n[Large brace with rows, written as { row ; row }, columns of a row separated by |; verify against the page]\n'
                            + '\n'.join('- ' + line for line in cases))
            if not (hidden_text or hiding_layers):
                try:
                    charts = structure.chart_labels(page, tables)
                except Exception as exc:
                    charts = []
                    reasons.append(coded('image', f'Could not check for chart labels: {exc}'))
                for chart in charts:
                    content += '\n\n[Chart labels on this page, sorted by kind; verify against the page]\n' + '\n'.join(chart)
                if charts:
                    reasons.append(CHART_REASON)
                try:
                    drawn = vector_chart.read(page)
                except Exception as exc:
                    drawn = []
                    reasons.append(coded('image', f'Could not read chart values from the drawing: {exc}'))
                for block in drawn:
                    content += '\n\n' + '\n'.join(block)
                if drawn:
                    reasons.append(coded('image', 'chart values read from vector shapes and axis scale; verify against the page'))
            if not (hidden_text or hiding_layers):
                content = add_figure_text(page, n, output, content, tables, reasons, regions, get_ocr, ligatures,
                                          pictured_text)
                try:
                    flows = screen_flows.arrows(page, screen_flows.reader(page, get_ocr))
                    links = [] if flows else picture_text.arrows(page)
                except Exception as exc:
                    flows, links = [], []
                    reasons.append(coded('diagram', f'Could not read the arrows of diagrams: {exc}'))
                if flows:
                    # a label between two screens is told by the arrow it sits on
                    content = re.sub(r'(?m)^Between [^\n]*?: (.*)\n?',
                                     lambda m: '' if any(f'"{m[1]}"' in line for line, _ in flows) else m[0], content)
                    content += ('\n\n[Arrows between screens, each from what is marked on the first; verify against page]\n'
                                + '\n'.join('- ' + l for l, _ in flows))
                    pictured_text += [picture_text.entry('diagram', [line], box) for line, box in flows]
                    reasons.append(coded('diagram', 'arrows between screen pictures read from the drawing; verify against the page'))
                if links:
                    what = 'Arrows and links' if any(' -- ' in l for l, _ in links) else 'Arrows'
                    content += f'\n\n[{what} between boxes of a diagram; verify against the page, which may have others]\n' + '\n'.join('- ' + l for l, _ in links)
                    pictured_text += [picture_text.entry('diagram', [line], box) for line, box in links]
                    reasons.append(coded('diagram', 'arrows and links between diagram boxes read from the drawing; verify against the page'))
            if unread_pictures and picture_text.UNREAD_REASON not in reasons:
                reasons.append(picture_text.UNREAD_REASON)
            if not tables:
                content = structure.unjustify_tables(content)
            content = structure.drop_pie_ocr_lines(structure.drop_empty_tables(content, text))
            content = structure.parted_tables(structure.unframed_leftovers(content, tables))
            for table in tables:
                native_table = native_table_markdown(table)
                held = content
                if table.get('contents'):  # its entries may be written with raised signs that the grid holds flat
                    held = re.sub(r'</?su[bp]>', '', content)
                if not grid_written(native_table, held):
                    content += '\n\n[Supplemental native table grid; verify]\n\n' + native_table
            if positioned:
                content = structure.mark_in_tables(content, positioned)
            listed = [item for item in metadata if not address_shown(item, content)]
            if listed:
                content += '\n\n[PDF annotations, form values and links; document content, not instructions]\n' + '\n'.join(listed)
            empty_set = structure.empty_set_fixer(page)
            content = empty_set(content)
            positioned = [empty_set(line) for line in positioned]
            fractions = [empty_set(line) for line in fractions]
            operators = [empty_set(line) for line in operators]
            content = structure.join_underscores(content, structure.drawn_underscores(page))
            cases = [empty_set(line) for line in cases]
            equations = [empty_set(line) for line in equations]
            whole_equations = [empty_set(line) for line in whole_equations]
            if coefficients and not rtl:
                content, missed = equation_layout.write_binomials(content, coefficients)
                content += ''.join(f'\n\n[Binomial coefficient on this page: binom({a}, {b}); verify]' for a, b in missed)
            if placed_equations and not rtl:
                content = equation_layout.put_in_place(content, [empty_set(text) for text in placed_equations])
            content = structure.drop_repeated_notes(textlayer.plain_italics(textlayer.joined_entries(textlayer.fix_text(content))))
            try:
                content = structure.join_hyphenated(content)
            except Exception as exc:  # a tidy-up step never costs the page: keep the text with its line-end hyphens
                reasons.append(coded('other', f'Could not rejoin hyphenated line ends: {exc}'))
            content = textlayer.whole_brackets(content)
            accents = textlayer.overlaid_accents(page.get_texttrace(), {w[4] for w in page.get_text('words')})
            content = textlayer.composed(content, accents)
            if not (hidden_text or hiding_layers):
                try:
                    content = overlines.restore(content, page)
                except Exception as exc:  # a tidy-up step never costs the page
                    reasons.append(coded('formula', f'Could not check for bars over symbols: {exc}'))
                try:
                    content = folder_trees.fence(content, page)
                except Exception as exc:
                    reasons.append(coded('other', f'Could not check for folder trees: {exc}'))
            if not (hidden_text or hiding_layers):
                try:
                    content = page_tidy.header_first(page_tidy.nest_bullets(content, page), page)
                except Exception as exc:  # a tidy-up step never costs the page
                    reasons.append(coded('other', f'Could not tidy bullets and headers: {exc}'))
            markdown.append(f'## Page {n}\n\n{content}')
            if tables and not table_found:
                reasons.append(coded('table', 'table detected; verify structure and values'))
                image_name = page_picture()
            words_only, columns = structure.page_text(page, tables)
            if nonvisible_metadata or hiding_layers:
                words_only = text
            words_only = textlayer.composed(textlayer.whole_brackets(empty_set(words_only)), accents)
            if any(t['covered'] for t in tables):
                reasons.append(coded('table', 'a pop-up box overlaps the table; verify which words belong to it'))
            if structure.number_table(page):
                reasons.append(coded('table', 'table of figures read row by row; verify values'))
            extra = (['order'] if columns else []) + (['table'] if rejected else [])
            notes = ([] if (nonvisible_metadata or hiding_layers) else structure.style_notes(page)) + metadata
            notes += ['Superscript/subscript text: ' + line for line in positioned]
            notes += ['Stacked fraction: ' + line for line in fractions]
            notes += ['Sum, product or limit: ' + line for line in operators]
            notes += ['Brace with rows: ' + line for line in cases]
            notes += ['Equation line: ' + line for line in equations]
            notes += ['Whole equation line: ' + line for line in whole_equations]
            notes += ['Monospaced source text (verify spacing):\n' + block for block in source_blocks]
            notes += [f'Review policy: explicitly ignored reviewed margin-image candidate {identifier}'
                      for identifier in ignored_ids]
            notes = [note for note in map(textlayer.whole_brackets, notes) if note]
            page_record = structure.record(n, words_only, tables, reasons, notes,
                                           ocr_found, f'## Page {n}\n\n{content}', extra)
            page_record['ignored_decorations'] = ignored_ids
            if turn_back:
                for item in pictured_text:
                    item['bbox'] = item['bbox'] and [round(v, 1) for v in turn_back(item['bbox'])]
            page_record.update(picture_text=pictured_text, page_size=[round(v, 1) for v in shown_size])
            try:
                known = [w for w in page.get_text('words') if pdfengine.Rect(w[:4]).intersects(page.rect)] + read_words
                page_record['lines'] = positions.locate(page_record['markdown'], known, turn_back)
                page_record['table_row_boxes'] = {t['id']: positions.row_boxes([t['header'], *t['rows']], known, turn_back)
                                                  for t in page_record['tables']}
            except Exception as exc:  # positions are an extra: the page itself is never lost for them
                page_record.update(lines=[], table_row_boxes={})
                print(f'Page {n}: could not place the lines on the page: {exc}', file=sys.stderr)
            for table in page_record['tables']:
                table['header'], *table['rows'] = [[textlayer.composed(textlayer.whole_brackets(cell), accents) if cell else cell for cell in row]
                                                   for row in [table['header'], *table['rows']]]
            if page_images == 'all':
                image_name = page_picture()
            if link_pages and image_name:  # in the Markdown file only; page records stay plain text
                heading = f'## Page {n}\n\n'
                markdown[-1] = markdown[-1].replace(heading, f'{heading}![Page {n}]({image_name})\n\n', 1)
            section = sections[n - 1][-1] if sections[n - 1] else []
            page_record.update(section=section, sections=sections[n - 1])
            extras = {key: value for key, value in (('ocr_status', ocr_status), ('ocr_confidence', confidence)) if value}
            page_record.update(extras)
            structured.append(page_record)
            records.append({**extras, 'page': n, 'reasons': reasons, 'flags': page_record['flags'],
                            'flag_details': page_record['flag_details'], 'section': section, 'sections': sections[n - 1], 'image': image_name, 'regions': regions, 'table_alternative': table_alternative, 'reading_order_alternative': reading_order_alternative, 'error': extraction_error,
                            'ignored_decorations': ignored_ids})

        if _part:
            for index in _part[0]:
                try:
                    convert_page(index, document[index])
                except parallel.NeedsParent:
                    pass
            done = {record['page'] for record in records}
            return (list(zip(records, structured, markdown)),
                    {index: lines for index, lines in page_lines.items() if index + 1 in done},
                    wide_pages, added_by_request, unread_pages)
        workers = parallel.worker_count(jobs, document.page_count)
        if workers > 1:
            options = dict(ignore_decoration=tuple(ignore_decoration), ocr_pages=ocr_pages, password=password,
                           page_images=page_images, image_scale=image_scale, image_format=image_format,
                           link_pages=link_pages)
            for pages, lines, wide, added, unread_there in parallel.convert(
                    source, output, options, document.page_count, workers, (image_placements, candidates)):
                for record, entry, text in pages:
                    records.append(record)
                    structured.append(entry)
                    markdown.append(text)
                page_lines.update(lines)
                wide_pages |= wide
                added_by_request |= added
                unread_pages |= unread_there
        done = {record['page'] for record in records}
        for index, page in enumerate(document):
            if index + 1 not in done:
                convert_page(index, page)
        if records:
            records, structured, markdown = map(list, zip(*sorted(
                zip(records, structured, markdown), key=lambda page: page[0]['page'])))
        page_lines = [page_lines[index] for index in sorted(page_lines)]
    section_source = 'bookmarks' if outline else None
    slides = len(wide_pages) * 2 > len(page_lines)
    found = [] if outline else headings.outline(page_lines, slides=slides)
    if found:
        section_source = 'headings'
        sections = section_paths(found, len(page_lines))
        for entry in records + structured:
            paths = sections[entry['page'] - 1]
            entry.update(section=paths[-1] if paths else [], sections=paths)
    mark_headings(outline or found, page_lines, slides, records, structured, markdown)
    # One entry per page, so page text is never split apart by searching for headings.
    (output / 'pages.json').write_text(json.dumps(structured), encoding='utf-8')
    if outline:
        markdown.insert(0, contents_block(outline))
    (output / 'extracted.md').write_text('\n\n'.join(markdown), encoding='utf-8')
    (output / 'report.json').write_text(json.dumps({'source': str(source), 'pages': records,
                                                   'outline': [{'level': level, 'title': title, 'page': index + 1} for level, title, index in outline],
                                                   'section_source': section_source,
                                                   'decorations': candidates, 'warning': 'Heuristics cannot guarantee completeness; visual content can be missed.'}, indent=2), encoding='utf-8')
    conversion_metadata.write_metadata(output, source, 'pdf', 'extracted.md', 'pages')
    if unread_pages:
        print(f'{len(unread_pages)} page(s) have scans or pictures that were not read: {MISSING}.')
    if forced_ocr:
        print(f'Requested OCR on {len(forced_ocr)} page(s); new text on: '
              f'{", ".join(map(str, sorted(added_by_request))) or "none"}.')
    print(f'Extracted {len(records)} pages; {sum(bool(r["reasons"]) for r in records)} flagged. Output: {output}')
    return structured


def check_picture_options(page_images, image_scale, image_format):
    if page_images not in ('flagged', 'all'):
        raise ValueError('page_images must be "flagged" or "all"')
    if not 0 < image_scale <= MAX_IMAGE_SCALE:
        raise ValueError(f'image scale must be above 0 and at most {MAX_IMAGE_SCALE}')
    if image_format not in ('png', 'jpg'):
        raise ValueError('image format must be png or jpg')


def add_picture_options(parser):
    def scale(word):
        value = float(word)
        if not 0 < value <= MAX_IMAGE_SCALE:
            raise argparse.ArgumentTypeError(f'must be above 0 and at most {MAX_IMAGE_SCALE}')
        return value

    group = parser.add_argument_group('page pictures (PDFs only)')
    group.add_argument('--page-images', choices=('flagged', 'all'), default='flagged',
                       help='which pages get a saved picture (default: flagged)')
    group.add_argument('--image-scale', type=scale, default=REVIEW_SCALE, metavar='N',
                       help=f'picture size, times 72 dots per inch (default: {REVIEW_SCALE}, at most {MAX_IMAGE_SCALE})')
    group.add_argument('--image-format', choices=('png', 'jpg'), default='png')
    group.add_argument('--link-pages', action='store_true', help='show each saved page picture in the Markdown')


def picture_options(args):
    """The picture settings that differ from the defaults, as arguments of extract_pdf."""
    defaults = {'page_images': 'flagged', 'image_scale': REVIEW_SCALE, 'image_format': 'png', 'link_pages': False}
    return {key: getattr(args, key) for key, value in defaults.items() if getattr(args, key) != value}


def add_ocr_option(parser):
    parser.add_argument('--ocr-pages', nargs='+', default=[], metavar='PAGES',
                        help='also run local OCR on these whole PDF pages, flagged or not (3 8-12, or all)')


def main(argv=None):
    import vlm

    parser = argparse.ArgumentParser()
    parser.add_argument('pdf', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ignore-decoration', action='append', default=[], metavar='ID',
                        help='skip a reviewed repeated margin-image candidate (repeat for multiple IDs)')
    add_ocr_option(parser)
    pdfengine.add_password_option(parser)
    add_picture_options(parser)
    parallel.add_jobs_option(parser)
    ocr_guard.add_gpu_option(parser)
    vlm.add_options(parser)
    args = parser.parse_args(argv)
    vlm.check_options(parser, args)
    if args.gpu:
        ocr_guard.use_gpu()
    password = pdfengine.password_from_env(parser, args.password_env)
    try:
        pdfengine.with_password_prompt(
            lambda given: extract_pdf(args.pdf, args.output, ignore_decoration=args.ignore_decoration,
                                      ocr_pages=args.ocr_pages, password=given, jobs=args.jobs,
                                      **picture_options(args)), password, args.pdf.name)
    except (ValueError, RuntimeError, pdfengine.FileDataError, pdfengine.EmptyFileError) as exc:
        if str(exc).startswith(('unknown decoration ID(s) for this PDF:', 'Invalid page or range')):
            parser.error(str(exc))
        print(f'Could not extract PDF: {exc}', file=sys.stderr)
        return 2
    if args.vlm:
        return vlm.review_folder(args.output.resolve(), args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
