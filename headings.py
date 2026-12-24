"""Section headings read from the pages of a PDF that has no bookmarks.

A heading is a short line set apart from the body text: numbered and bold or larger ("3.1 Results"), plainly larger,
a Roman-numbered line in capitals, or a bold "Abstract", "References" and the like. The rules prefer to miss a
heading to naming a sentence, a table cell or a running head as one. The entries have the shape of
pdfengine.Document.outline(): (level, title, page index)."""
import re
from collections import Counter

NUMBERED = re.compile(r'(?:(?:Chapter|CHAPTER|Section|SECTION|Part|PART|Appendix|APPENDIX)\s+[\dIVXLA-H]+[.:]?|'
                      r'\d{1,2}(?:\.\d{1,2}){0,3}\.?|[A-H](?:\.\d{1,2}){1,3}\.?|[IVX]{1,5}\.|[A-H]\.?)(?=\s+[A-Z\u201c"(])')
NAMED = {'abstract', 'introduction', 'background', 'related work', 'methods', 'method', 'methodology', 'results',
         'discussion', 'conclusion', 'conclusions', 'references', 'bibliography', 'acknowledgments',
         'acknowledgements', 'appendix', 'contents', 'summary', 'preface', 'foreword'}
CAPTION = re.compile(r'(?:figure|fig\.|table|algorithm|listing|chart|box|source|note)\b', re.IGNORECASE)
BOLD = r'bold|medi|black|heavy|CMBX|SFBX|CMBSY|CMMIB|txb|rtxb'
NUMBER_ALONE = re.compile(r'(?:\d{1,2}(?:\.\d{1,2}){0,3}|[IVX]{1,5}|[A-H])\.?')
# a line that ends on one of these words is carried on by the next
DANGLING = re.compile(r'\b(?:an|the|of|and|or|to|in|on|for|with|by|from|between|which|that|will|is|are|was|were|be|as|than|its|their|'
                      r'AN|THE|OF|AND|OR|TO|IN|ON|FOR|WITH|BY|FROM|BETWEEN)$|[,&]$')
SENTENCE_END = re.compile(r'[.;:!?,][\'"\u2019\u201d)]*$')
SIZE_LABEL = re.compile(r'[\dn]x[\dn]')  # "1x1", "nx1": the labels of a drawn network
MOST_PER_PAGE = 6  # a document with more on average is read wrongly: large type that is not headings


def lines_of(page):
    """[(text, size, bold, y as a share of the page height, block number, italic)] for the upright lines, pieces on one
    baseline joined."""
    pieces = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', ()):
            spans = [s for s in line['spans'] if s['text'].strip()]
            if not spans or line['dir'][0] < .99:
                continue
            letters = sum(len(s['text'].strip()) for s in spans)
            bold = sum(len(s['text'].strip()) for s in spans
                       if s['flags'] & 16 or re.search(BOLD, s['font'], re.IGNORECASE))
            italic = sum(len(s['text'].strip()) for s in spans if s['flags'] & 2)
            # the largest letters, as small capitals set most of a heading smaller than its first letters
            size = max((s['size'] for s in spans if any(c.isalnum() for c in s['text'])), default=spans[0]['size'])
            pieces.append([line['bbox'], ' '.join(''.join(s['text'] for s in line['spans']).split()),
                           size, bold > letters * .8, block['number'], italic > letters * .8])
    joined = []
    for box, text, size, bold, number, italic in pieces:
        last = joined[-1] if joined else None
        # a section number set apart from its title reaches the page as two pieces of one baseline, and so do the
        # words of a justified bold heading
        if last and abs(last[0][3] - box[3]) < 2 and 0 <= box[0] - last[0][2] < (
                4 if NUMBER_ALONE.fullmatch(last[1]) else 3) * size and (
                len(last[1]) <= 12 or bold and last[3] and last[4] == number and NUMBERED.match(last[1])
                and box[0] - last[0][2] < 1.5 * size):
            joined[-1] = [(last[0][0], min(last[0][1], box[1]), box[2], max(last[0][3], box[3])),
                          f'{last[1]} {text}', size, bold, number, italic]
        else:
            joined.append([box, text, size, bold, number, italic])
    height = page.rect.height or 1
    return [(text, round(size * 2) / 2, bold, box[1] / height, number, italic)
            for box, text, size, bold, number, italic in joined]


def _title_like(text, numbered_bold=False):
    """numbered_bold: a bold line that starts with a section number may hold the signs of a formula (H → ZZ, A > 0)."""
    words = text.split()
    letters = sum(c.isalpha() for c in text)
    return (3 <= len(text) <= 90 and len(words) <= 12 and letters >= 3
            and letters >= (.4 if numbered_bold else .6) * len(text.replace(' ', ''))
            and not text.endswith((',', ';', ':', '.', '-')) and not CAPTION.match(text)
            and not re.search(r'[=@|\ufffd]|https?:|\.{4}| {0}\d{4}$' if numbered_bold else
                              r'[=<>@|\ufffd]|https?:|\.{4}| {0}\d{4}$', text))


def _unwrapped(lines):
    """The lines of one page with each numbered bold heading that runs over two or three lines made one line."""
    result, index = [], 0
    while index < len(lines):
        text, size, bold, y, block, *style = lines[index]
        index += 1
        if bold and NUMBERED.match(text):
            for _ in range(2):
                if index >= len(lines) or lines[index][1:3] != (size, bold) or lines[index][4] != block \
                        or NUMBERED.match(lines[index][0]) or len(text) > 90 \
                        or lines[index][0].isdigit():  # the page number of a contents entry
                    break
                more = lines[index][0]
                if text.endswith('-'):  # "Net-" then "works" is one word; "Batch-" then "Normalized" keeps its hyphen
                    text = (text[:-1] if more[:1].islower() else text) + more
                else:
                    text = f'{text} {more}'
                index += 1
                text = text.rstrip('.')  # a full stop closes some wrapped headings
        result.append((text, size, bold, y, block, *style))
    return result


def _plain(title):
    return re.sub(r'\W', '', re.sub(r'(?:\s|\.)+\d+$', '', title)).lower()


def slide_outline(pages, body, repeated):
    """One title a slide, all of one level: the largest text in the top fifth of the slide, or on a slide with nothing
    there (a title slide, a part divider) its plainly larger line. A title no larger than the text still counts."""
    result = []
    for index, lines in enumerate(pages):
        fits = [(text.rstrip(':'), size, y, block) for text, size, _, y, block, *_ in lines
                if .01 < y < .9 and size >= body - .25 and _title_like(text.rstrip(':')) and not repeated(text)]
        top = [f for f in fits if f[2] < .2] or [f for f in fits if f[1] >= body * 1.15]
        if not top:
            continue
        largest = max(f[1] for f in top)
        first = next(i for i, f in enumerate(top) if f[1] == largest)
        title, _, _, block = top[first]
        for text, size, _, other in top[first + 1:]:
            if (size, other) != (largest, block):
                break
            title += ' ' + text  # a title that wraps onto a second line
        if not result or result[-1][1] != title:  # a slide carried on under the same title is one section
            result.append((0, title, index))
    return result


def outline(pages, slides=False):
    """[(level, title, page index)] from [lines_of(page), ...]; [] when nothing reads as a heading.

    slides: the pages are wider than tall, a deck whose slide titles are its headings."""
    weight = Counter()
    for lines in pages:
        for text, size, *_ in lines:
            weight[size] += len(text)
    if not weight:
        return []
    body = weight.most_common(1)[0][0]
    # running heads and feet repeat from page to page; their page numbers differ
    seen = Counter(key for lines in pages for key in {re.sub(r'\d+', '', t).strip().lower() for t, *_ in lines})
    def repeated(text):
        return len(pages) > 3 and seen[re.sub(r'\d+', '', text).strip().lower()] >= max(3, len(pages) // 4)

    if slides:
        return slide_outline(pages, body, repeated)
    found = []  # (page index, block, number, title, size)
    for index, lines in enumerate(pages):
        for text, size, bold, y, block, *style in _unwrapped(lines):
            number = NUMBERED.match(text)
            number = number.group().rstrip('.:') if number else ''
            # an italic line numbered in two or more parts ("4.1. Event selection") is a lower heading
            italic = bool(style and style[0]) and '.' in number
            # a few styles set bold numbered headings a point smaller than the text
            if not .04 < y < .93 or size < body - (1.25 if number and bold else .25) \
                    or not _title_like(text, bool(number and bold)):
                continue
            key = re.sub(r'\d+', '', text).strip().lower()
            # a running head may start with a number too ("40 CFR Ch. I"): in the top or bottom margin it is one
            if repeated(text) and (not NUMBERED.match(text) or not .1 <= y <= .9):
                continue
            large = size >= body * 1.15
            last = found[-1] if found else None
            if last and not number and (large or bold) and last[:2] == (index, block) and last[4] == size:
                found[-1] = (*last[:3], f'{last[3]} {text}', size)  # a heading that wraps onto a second line
                continue
            # capitals mark a heading set at body size: "III. FIELD EQUATIONS", "3.1 VISION TRANSFORMER"
            capitals = text.upper() == text and ('.' in number or number != '' and set(number) <= set('IVX'))
            if not (large or number and (bold or italic or size >= body * 1.05) or capitals or bold and key in NAMED):
                continue
            found.append((index, block, number, text, size))
    # a contents page lists the headings that follow it: the later one is the section
    listed = Counter(f[0] for f in found)
    last_at = {_plain(f[3]): f[0] for f in found}
    contents = {page for page in listed
                if sum(last_at[_plain(f[3])] > page for f in found if f[0] == page) >= 3}
    found = [f for f in found if not (f[0] in contents and last_at[_plain(f[3])] > f[0])]
    # the title and what else stands above the abstract, or is larger than every later heading, is no section
    start = next((i for i, f in enumerate(found) if f[0] == 0 and f[3].lower() == 'abstract'), 0)
    del found[:start]
    while len(found) > 1 and found[0][0] == 0 and not found[0][2] and found[0][4] > max(
            (f[4] for f in found[1:] if f[2] or f[3].lower() in NAMED), default=found[0][4]):
        del found[0]
    if len(found) > MOST_PER_PAGE * max(1, len(pages)):
        return []
    sizes = sorted({f[4] for f in found if not f[2]}, reverse=True)
    numbered = {}  # the sizes that numbered headings of each depth are set in
    for _, _, number, _, size in found:
        if number:
            numbered.setdefault(size, len(re.split(r'\.', number)))
    result = []
    for index, _, number, title, size in found:
        if number:
            level = len(number.split('.')) - 1
        elif title.lower() in NAMED:
            level = 0
        elif size in numbered:
            level = numbered[size] - 1
        else:
            level = min(sizes.index(size), 2)
        result.append((level, title, index))
    return result


def subheadings(lines):
    """Titles of the short bold lines that head a paragraph without a number, such as "Related work" over its text.
    They are marked on the page only: a bold line is too weak a sign to name a section by."""
    weight = Counter()
    for text, size, *_ in lines:
        weight[size] += len(text)
    if not weight:
        return []
    body = weight.most_common(1)[0][0]
    found = []
    for at, (text, size, bold, y, *_) in enumerate(lines[:-1]):
        after = lines[at + 1]
        if (bold and abs(size - body) <= .5 and .06 < y < .92 and text[:1].isupper() and len(text.split()) <= 9
                and _title_like(text) and not NUMBERED.match(text) and not (at and lines[at - 1][2])
                and not after[2] and abs(after[1] - body) <= .5 and len(after[0]) >= 45 and 0 < after[3] - y < .045):
            found.append(text)
    return found


def _key(line):
    return re.sub(r'<[^>]*>|[\W_]', '', line).casefold()


def _whole(lines, start, end, text, free):
    """(start, end, text) of the heading that lines[start:end] belong to, with the rest of a wrapped title taken in;
    None when they are part of a sentence, a caption or the labels of a figure. free: the lines that can be taken."""
    def beside(at, step):
        while 0 <= at < len(lines) and not lines[at].strip():
            at += step
        return (at, lines[at].strip()) if 0 <= at < len(lines) else (None, '')

    words = text.split()
    at, after = beside(end, 1)
    if len(words) > 1 and all(len(w) == 1 for w in words) or SIZE_LABEL.fullmatch(after):
        return None
    above, before = beside(start - 1, -1)
    if CAPTION.match(before) and DANGLING.search(before):
        return None
    # the first lines of the title stand above: it starts in the middle of a word or a phrase
    broken = text[:1].islower()
    while above in free and len(before) <= 60 and not before.startswith('#') and (
            before.endswith('-') and (broken or before.isupper() and text.isupper()) or broken and DANGLING.search(before)):
        text = before[:-1] + text if before.endswith('-') else f'{before} {text}'
        start, broken = above, False
        above, before = beside(start - 1, -1)
    if broken:
        return None
    # small letters right under a long title in small letters carry it on; under one in capitals they need not
    mixed = sum(c.islower() for c in text) > .3 * sum(c.isalpha() for c in text)
    if DANGLING.search(text) or at == end and after[:1].islower() and mixed and len(text) > 40:
        if at not in free or len(after) > 50 or len(text) + len(after) > 110 or SENTENCE_END.search(after) \
                or CAPTION.match(after) or re.search(r'@|\. [A-Z]', after):
            return None
        text, end = f'{text} {after}', at + 1
    return start, end, text


def mark(markdown, titles):
    """The Markdown of one page with the lines that hold its headings written as headings, from the third level down
    (the page itself is the second). titles: [(level, title)]. A title printed over two lines becomes one line.

    Returns (markdown, [(line, new text, lines it now takes the place of)]), the changes by line number from the top,
    each counted in the new text."""
    lines = markdown.split('\n')
    open_block, plain = None, []  # the lines that can hold a heading: not in a table, list, comment or code
    for number, line in enumerate(lines):
        if open_block:
            open_block = None if open_block in line else open_block
        elif line.startswith('```'):
            open_block = '```'
        elif line.startswith('<!--') and '-->' not in line:
            open_block = '-->'
        elif line.strip() and not line.startswith(('#', '|', '- ', '* ', '>', '<', '!', '[', '    ')):
            plain.append(number)
    plain_set, taken, edits = set(plain), set(), {}
    for level, title in titles:
        wanted = {_key(title), _key(NUMBERED.sub('', title, 1))} - {''}
        for number in plain:
            span = next((n for n in (1, 2, 3) if all(i in plain_set and i not in taken for i in range(number, number + n))
                         and _key(''.join(lines[number:number + n])) in wanted), 0)
            if span:
                text = lines[number].strip()
                for more in lines[number + 1:number + span]:
                    text = (text[:-1] if text.endswith('-') and more[:1].islower() else text + ' ') + more.strip()
                start = number
                section = NUMBERED.match(title)
                if section and not NUMBERED.match(text):  # the number stands on a line of its own above the title
                    above = next((i for i in range(number - 1, max(number - 3, -1), -1) if lines[i].strip()), None)
                    if above is not None and above not in taken \
                            and lines[above].strip().rstrip('.') == section.group().rstrip('.'):
                        start, text = above, f'{lines[above].strip()} {text}'
                whole = _whole(lines, start, number + span, text, plain_set - taken)
                if whole:
                    start, end, text = whole
                    edits[start] = (f"{'#' * min(3 + level, 6)} {text}", end - start)
                    taken.update(range(start, end))
                break
    # a title set large over two lines was found as two: one heading
    last = None
    for number in sorted(edits):
        text, span = edits[number]
        if last is not None:
            before, width = edits[last]
            between = lines[last + width:number]
            marks, title = text.split(' ', 1)
            head, first = before.split(' ', 1)
            if marks == head and not any(map(str.strip, between)) and not NUMBERED.match(title) \
                    and (title[:1].islower() or first.isupper() and title.isupper()
                         # "MISSION" over "VISION" are two headings; a wrapped title has a longer first line
                         and (len(first.split()) >= 3 or DANGLING.search(first) or first.endswith('-'))):
                edits[last] = (f'{before} {title}', number + span - last)
                del edits[number]
                continue
        last = number
    changes, removed = [], 0
    for number in sorted(edits):
        text, span = edits[number]
        at = number - removed
        lines[at:at + span] = [text]
        changes.append((at, text, span))
        removed += span - 1
    return '\n'.join(lines), changes
