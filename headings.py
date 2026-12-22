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
MOST_PER_PAGE = 6  # a document with more on average is read wrongly: large type that is not headings


def lines_of(page):
    """[(text, size, bold, y as a share of the page height, block number)] for the upright lines, pieces on one baseline joined."""
    pieces = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', ()):
            spans = [s for s in line['spans'] if s['text'].strip()]
            if not spans or line['dir'][0] < .99:
                continue
            letters = sum(len(s['text'].strip()) for s in spans)
            bold = sum(len(s['text'].strip()) for s in spans
                       if s['flags'] & 16 or re.search(r'bold|medi|black|heavy|CMBX|SFBX', s['font'], re.IGNORECASE))
            # the largest letters, as small capitals set most of a heading smaller than its first letters
            size = max((s['size'] for s in spans if any(c.isalnum() for c in s['text'])), default=spans[0]['size'])
            pieces.append([line['bbox'], ' '.join(''.join(s['text'] for s in line['spans']).split()),
                           size, bold > letters * .8, block['number']])
    joined = []
    for box, text, size, bold, number in pieces:
        last = joined[-1] if joined else None
        # a section number set apart from its title reaches the page as two pieces of one baseline
        if last and abs(last[0][3] - box[3]) < 2 and 0 <= box[0] - last[0][2] < 3 * size and len(last[1]) <= 12:
            joined[-1] = [(last[0][0], min(last[0][1], box[1]), box[2], max(last[0][3], box[3])),
                          f'{last[1]} {text}', size, bold, number]
        else:
            joined.append([box, text, size, bold, number])
    height = page.rect.height or 1
    return [(text, round(size * 2) / 2, bold, box[1] / height, number) for box, text, size, bold, number in joined]


def _title_like(text):
    words = text.split()
    letters = sum(c.isalpha() for c in text)
    return (3 <= len(text) <= 90 and len(words) <= 12 and letters >= 3
            and letters >= .6 * len(text.replace(' ', '')) and not text.endswith((',', ';', ':', '.', '-'))
            and not CAPTION.match(text) and not re.search(r'[=<>@|\ufffd]|https?:|\.{4}| {0}\d{4}$', text))


def _plain(title):
    return re.sub(r'\W', '', re.sub(r'(?:\s|\.)+\d+$', '', title)).lower()


def slide_outline(pages, body, repeated):
    """One title a slide, all of one level: the largest text in the top fifth of the slide, or on a slide with nothing
    there (a title slide, a part divider) its plainly larger line. A title no larger than the text still counts."""
    result = []
    for index, lines in enumerate(pages):
        fits = [(text.rstrip(':'), size, y, block) for text, size, _, y, block in lines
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
        for text, size, bold, y, block in lines:
            number = NUMBERED.match(text)
            number = number.group().rstrip('.:') if number else ''
            # a few styles set bold numbered headings a point smaller than the text
            if not .04 < y < .93 or size < body - (1.25 if number and bold else .25) or not _title_like(text):
                continue
            key = re.sub(r'\d+', '', text).strip().lower()
            if repeated(text) and not NUMBERED.match(text):
                continue
            large = size >= body * 1.15
            last = found[-1] if found else None
            if last and not number and (large or bold) and last[:2] == (index, block) and last[4] == size:
                found[-1] = (*last[:3], f'{last[3]} {text}', size)  # a heading that wraps onto a second line
                continue
            # capitals mark a heading set at body size: "III. FIELD EQUATIONS", "3.1 VISION TRANSFORMER"
            capitals = text.upper() == text and ('.' in number or number != '' and set(number) <= set('IVX'))
            if not (large or number and (bold or size >= body * 1.05) or capitals or bold and key in NAMED):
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
