"""Screenshots of source code and terminals, read by OCR, put back together line by line."""
import re
from statistics import median

import folder_trees

LINES = 5  # the fewest numbered lines that make a listing
MARKS = set('<>{}()[];=#:"\'')
# what a line of code or a terminal shows and a line of prose or a chart label seldom does
SIGNS = re.compile(r'[{}\[\]=<>;]|\w\(|[A-Za-z]_[A-Za-z]|^(\$ |>>> |#!?[ /]|//|(def|class|import|return)\b)|[:{]$|"\s*:|\$["\w{]')
# the signs above that a table's cells do not carry: unlike them, "Bell(USA)" or "9:51" say nothing
CODE_ONLY = re.compile(r'[{}=;]|[A-Za-z]_[A-Za-z]|\w\[|^(\$ |>>> |#!?[ /]|//|(def|class|import|return)\b)|[:{\[]$|"\s*:|\$["\w{]')

CALL = re.compile(r'\w\(["\')]|^</?\w+[^>]*>')  # a call with a string or nothing, or a markup tag


OPCODE = re.compile(r'(?:mov|movl|movq|lea|add|addi|sub|subi|mul|imul|div|inc|dec|cmp|test|jmp|je|jne|jz|jnz|jg|jl|jge|jle'
                    r'|call|ret|push|pop|and|or|xor|not|shl|shr|nop|syscall|loop|lw|sw|li|la|beq|bne|jal|jr|ldr|str|ld|st|bl)\b')


def noise(text, score):
    """A repeated letter read with some doubt ("zz" off a photograph's texture) is not a word."""
    word = text.strip().lower()
    return 2 <= len(word) <= 3 and word.isalpha() and len(set(word)) == 1 and score < .9


def _boxed(ocr_result):
    """(left, top, right, bottom, text) of each box the OCR read."""
    boxes = []
    for points, text, _ in ocr_result or []:
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        boxes.append((min(xs), min(ys), max(xs), max(ys), text.strip()))
    return boxes


def _closed(lines):
    """A lone "{" where the block opened at that depth is still open is a "}" read the wrong way round."""
    opened = []  # indents of the lines that opened a block
    for at, line in enumerate(lines):
        indent, text = len(line) - len(line.lstrip()), line.strip()
        if text == '{' and indent in opened:
            lines[at], text = line.replace('{', '}'), '}'
        if text.startswith('}') and opened:
            opened.pop()
        if text.endswith('{'):
            opened.append(indent)
    return lines


def _columns(rows, width, height):
    """Whether numbered rows are a table: nearly all have a further cell, set well apart, starting in one shared
    column, and few show anything that only code does."""
    starts = []  # of each row, where the cells after its first one begin
    for row in rows:
        row, end, found = sorted(row), None, []
        for box in row:
            if end is not None and box[0] - end > 2 * width:
                found.append(box[0])
            end = box[2]
        starts.append(found)
    need = .8 * len(rows)
    if not any(sum(any(abs(x - at) <= height for x in found) for found in starts) >= need
               for at in (x for found in starts for x in found)):
        return False
    if sum(any(CODE_ONLY.search(AUTHORS.sub('', b[4])) for b in row) for row in rows) >= .4 * len(rows):
        return False
    return sum(bool(OPCODE.match(min(row)[4])) for row in rows) < .6 * len(rows)  # assembly is set in columns too


def _in_step(gutter):
    """The numbers of a gutter less any misread one: those that stand where their value puts them, when that is nearly
    all of them."""
    steps = [((b[1] - a[1]) / (int(b[4]) - int(a[4]))) for a, b in zip(gutter, gutter[1:]) if int(b[4]) > int(a[4])]
    pitch = median(steps) if steps else 0
    if pitch <= 0:
        return gutter
    start = median(int(b[4]) - b[1] / pitch for b in gutter)
    kept = [b for b in gutter if abs(int(b[4]) - b[1] / pitch - start) < .7]
    return kept if len(kept) >= .9 * len(gutter) else gutter


def _rows(boxes):
    """(middle, boxes) of each row of text, top to bottom."""
    rows = []
    for box in sorted(boxes, key=lambda b: b[1] + b[3]):
        middle = (box[1] + box[3]) / 2
        if rows and middle - rows[-1][0] <= .5 * (box[3] - box[1]):
            rows[-1][1].append(box)
        else:
            rows.append((middle, [box]))
    return rows


def _gutters(boxes):
    """The columns of line numbers of a picture, left to right, each top to bottom."""
    left = [b for b in boxes if re.fullmatch(r'\d{1,4}', b[4])]
    found = []
    while len(left) >= LINES:
        height = median(b[3] - b[1] for b in left)
        column = max(([b for b in left if abs(b[2] - a[2]) <= height] for a in left), key=len)
        if len(column) < LINES:
            break
        left = [b for b in left if b not in column]
        column = _in_step(sorted(column, key=lambda b: b[1]))
        values = [int(b[4]) for b in column]
        steps = [b - a for a, b in zip(values, values[1:])]
        if min(steps) >= 1 and sum(s == 1 for s in steps) >= .6 * len(steps):
            found.append(column)
    return sorted(found, key=lambda column: column[0][0])


# what a line of pseudocode shows, which has few of the signs of a programming language
PSEUDO = re.compile(r'^(?:for\b.+\b(?:to|do)\b|for each\b|while\b.+\bdo$|if\b.+\bthen$|else\b|end( ?(if|for|while|function|procedure))?$'
                    r'|repeat$|until\b|(procedure|function|algorithm) \w+ ?\()|\u2190|:=|<-', re.I)
# the semicolons between the authors of a reference ("Smith, J.; Lee, K.", "J. Smith; A. Jones", "Smith J; Jones A.")
# and between its year and volume
AUTHORS = re.compile(r'\.;|;(?= ?[A-Z][\w\'-]+,)|;(?= ?(?:[A-Z]\. ?)+[A-Z][\w\'-]+)|;(?= ?[A-Z][\w\'-]+ [A-Z]{1,3}\b[.,;])'
                     r'|(?<=(?:19|20)\d\d);(?=\d)')


def _coded(pane):
    """Whether numbered lines set beside others show what code does; a ranking or a list of references does not."""
    rows = [sorted(row) for _, row in _rows([b for b in _boxed(pane) if not re.fullmatch(r'\d{1,4}', b[4])])]
    return sum(any(CODE_ONLY.search(AUTHORS.sub('', b[4])) or CALL.search(b[4]) for b in row)
               or bool(OPCODE.match(row[0][4]) or PSEUDO.search(' '.join(b[4] for b in row)))
               for row in rows) >= .3 * len(rows)


def numbered(ocr_result):
    """listing() of a picture, or of each of two or more numbered listings set side by side, one after another, then
    what stands under them all (a terminal); [] when there is no listing."""
    boxes = _boxed(ocr_result)
    columns = _gutters(boxes)
    if len(columns) < 2:
        return listing(ocr_result)
    height = median(b[3] - b[1] for column in columns for b in column)
    bottom = max(column[-1][3] for column in columns) + .25 * height
    tops, ends = [c[0][1] for c in columns], [c[-1][3] for c in columns]
    if min(ends) - max(tops) < .5 * max(end - top for top, end in zip(tops, ends)):
        return listing(ocr_result)  # one above another, not side by side
    edges = [min(b[0] for b in column) - .5 * height for column in columns[1:]]
    panes, below = [[] for _ in columns], []
    for item, box in zip(ocr_result, boxes):
        if (box[1] + box[3]) / 2 > bottom:
            below.append(box)
            continue
        pane = sum(box[0] >= edge for edge in edges)
        if pane < len(edges) and box[2] > edges[pane] + height:
            return listing(ocr_result)  # a line runs across: these are not separate panes
        panes[pane].append(item)
    read = [listing(pane) for pane in panes]
    if not all(read) or not all(_coded(pane) for pane in panes):
        return listing(ocr_result)
    lines = []
    for part in read:
        lines += part + ['']
    for _, row in _rows(below):
        lines.append(' '.join(b[4] for b in sorted(row)))
    while lines and not lines[-1]:
        lines.pop()
    return lines


# what stands before a name in a picture of a tree: branch signs, but not the underscores of "__init__.py"
LEAD = re.compile(r'^(?:[|\u2514\u251c+`\\]_+(?!_*[^\W_]\w*__)|[\s\u2014\u2013\u2500-\u257f|-]|_+(?=\s|$))+')


def tree(ocr_result):
    """The indented lines of a picture of a folder tree; [] for anything else.

    The branch signs are seldom read, so a name's depth comes from where it starts: its box's right end less the room
    its letters take in the fixed-width type."""
    boxes = _boxed(ocr_result)
    widths = [(b[2] - b[0]) / len(b[4]) for b in boxes if len(b[4]) >= 8]
    if len(widths) < 3:
        return []
    cell = median(widths)
    if sum(abs(w - cell) <= .12 * cell for w in widths) < .8 * len(widths):
        return []
    found = []  # (where the name starts, the name and what stands after it)
    for _, row in _rows(boxes):
        row = sorted(row)
        name = LEAD.sub('', row[0][4]).replace('\u2022', '.')
        rest = [b[4] for b in row[1:]]
        if not name:
            continue
        if rest and rest[0] in ('K', '\u2190', '<', '<-'):  # an arrow to a comment
            comment = ' '.join(t for t in rest[1:] if t != 'K')
            name += '  \u2190 ' + comment if comment else ''
        elif rest and rest[0].startswith(('\u2190', '#', '//')):
            name += '  ' + ' '.join(rest)
        elif rest:
            return []
        found.append((row[0][2] - len(LEAD.sub('', row[0][4])) * cell, name))
    if not found:
        return []
    levels = []  # where each depth starts
    for start in sorted(start for start, _ in found):
        if not levels or start - levels[-1] > 2 * cell:
            levels.append(start)
    lines = [' ' * 4 * max(i for i, level in enumerate(levels) if start >= level - cell) + name for start, name in found]
    return lines if folder_trees.is_tree(lines) else []


def listing(ocr_result):
    """The code lines of a picture whose left gutter numbers its lines; [] when it is anything else."""
    boxes = _boxed(ocr_result)
    numbers = [b for b in boxes if re.fullmatch(r'\d{1,4}', b[4])]
    if len(numbers) < LINES:
        return []
    height = median(b[3] - b[1] for b in numbers)
    gutter = max(([b for b in numbers if abs(b[2] - a[2]) <= height] for a in numbers), key=len)
    gutter.sort(key=lambda b: b[1])
    if len(gutter) >= LINES:
        gutter = _in_step(gutter)
    values = [int(b[4]) for b in gutter]
    steps = [b - a for a, b in zip(values, values[1:])]
    if len(gutter) < LINES or min(steps) < 1 or sum(s == 1 for s in steps) < .6 * len(steps):
        return []
    edge = max(b[2] for b in gutter)
    pitch = median((b[1] - a[1]) / s for a, b, s in zip(gutter, gutter[1:], steps))
    if pitch <= 0:
        return []
    top, first = (gutter[0][1] + gutter[0][3]) / 2, values[0]
    rows = {value: [] for value in values}
    code, header = [], []  # everything beside the numbers; of that, what stands above and left of them
    for box in (b for b in boxes if b not in gutter):
        number = first + round(((box[1] + box[3]) / 2 - top) / pitch)
        # a line number read together with its line: the line starts about where its share of the box does
        joined = re.fullmatch(r'(\d{1,4}\s*)(\D.*)', box[4]) if box[0] < edge else None
        if joined and int(joined[1]) == number:
            start = box[0] + (box[2] - box[0]) * len(joined[1]) / len(box[4])
            box = (start, box[1], box[2], box[3], joined[2])
        elif box[4].isdigit() and box[2] <= edge + .3 * height:
            continue  # a line number misread as another
        elif box[0] < edge - height:
            if box[2] <= edge + height and len(box[4]) <= 2:
                continue  # a line number misread as letters
            if box[3] > gutter[0][1]:
                return []  # words left of the numbers: a table or a form, not a listing
            header.append(box)  # the editor's tab and path above the first line
        code.append(box)
        rows.setdefault(number, []).append(box)
    marked = [row for row in rows.values() if row]
    if not marked or sum(any(MARKS & set(b[4]) for b in row) or bool(OPCODE.match(min(row)[4])) for row in marked) < .4 * len(marked):
        return []
    width = median((b[2] - b[0]) / max(len(b[4]), 1) for b in code)
    if _columns(marked, width, height):
        return []  # a numbered table, such as a ranking: brackets and clock times are not code
    left = min(b[0] for b in code if b not in header or len(header) == len(code))
    lines = []
    for number in range(min(rows), max(rows) + 1):
        line = ''
        for box in sorted(rows.get(number, [])):
            line += ' ' * max(round((box[0] - left) / width) - len(line), 1 if line else 0) + box[4]
        lines.append(line)
    return _closed(lines)


def screenshot(ocr_result, ink=None, read=None):
    """The lines of a picture of code or a terminal that numbers no lines, indentation kept; [] for anything else.

    It must be set in a fixed-width type (boxes as wide as their letters are many) and read like code.
    ink(left, top, right, bottom) is the (left, top, right, bottom) of what is drawn in that part of the picture, or
    None; read(box) is (text, score) of one line read without looking for it first. With them a line the OCR passed
    over, mostly a closing bracket on its own, and a list dash in front of a line are read too."""
    boxes = _boxed(ocr_result)
    rows = _rows(boxes)
    widths = [(b[2] - b[0]) / len(b[4]) for b in boxes if len(b[4]) >= 8]
    if len(rows) < 4 or len(widths) < 3:
        return []
    cell = median(widths)
    if sum(abs(w - cell) <= .12 * cell for w in widths) < .8 * len(widths):
        return []
    if sum(any(SIGNS.search(b[4]) for b in row) for _, row in rows) < .4 * len(rows):
        return []
    steps = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
    pitch = median(s for s in steps if s <= 1.5 * min(steps))
    left = min(b[0] for b in boxes)
    right = max(b[2] for b in boxes)

    def band(middle, start, end):
        return ink(start, middle - .45 * pitch, end, middle + .45 * pitch) if ink else None

    # how far inside its box the first letter of a line starts
    edges = [band(m, b[0], b[2]) for m, row in rows for b in row if b[0] - left < .5 * cell]
    inset = median([e[0] - left for e in edges if e] or [0])

    def passed_over(middle):
        drawn = band(middle, left, right)
        if not drawn or drawn[3] - drawn[1] < .3 * pitch or not read:
            return ''
        text, score = read(drawn)
        return ' ' * max(round((drawn[0] - left - inset) / cell), 0) + text.strip() if text.strip() and score >= .8 else ''

    lines, previous = [], None
    for middle, row in rows:
        if previous is not None:
            for slot in range(1, min(round((middle - previous) / pitch), 4)):
                lines.append(passed_over(previous + slot * (middle - previous) / round((middle - previous) / pitch)))
        line, end = '', None
        for box in sorted(row):
            text = box[4].replace('\u2161', '"')  # three quote marks read as Roman numerals
            text = re.sub(r'\b[A-Z]+o[A-Z]+\b', lambda word: word[0].upper(), text)  # "FRoM": a capital O read small
            gap = max(round((box[0] - left) / cell) - len(line), 0 if end is not None and box[0] - end < .5 * cell else 1) \
                if line else max(round((box[0] - left) / cell), 0)
            line, end = line + ' ' * gap + text, box[2]
        first = min(row)
        dash = band(middle, left, first[0] - .2 * cell) if first[0] - left > 1.5 * cell else None
        if dash and .3 * cell <= dash[2] - dash[0] <= 1.3 * cell and dash[3] - dash[1] <= .35 * cell:
            at = max(round((dash[0] - left - inset) / cell), 0)
            line = ' ' * at + '- ' + line.lstrip()
        lines.append(line)
        previous = middle
    for slot in (1, 2, 3):  # closing brackets under the last line read
        below = passed_over(previous + pitch)
        if not below:
            break
        lines.append(below)
        previous += pitch
    return _closed(lines)


def turned_back(engine, result, pixels):
    """Read again, as they stand, the doubtful lines of a screenshot: a long line of colored code is sometimes taken
    for upside down and comes back as nonsense. Keeps whichever reading the engine is surer of."""
    for item in result:
        if float(item[2]) >= .8:  # nonsense from a turned line scores well under this
            continue
        xs, ys = [int(p[0]) for p in item[0]], [int(p[1]) for p in item[0]]
        part = pixels[max(min(ys), 0):max(ys), max(min(xs), 0):max(xs)]
        height, width = part.shape[:2]
        if height < 8 or not height < width <= 60 * height:
            continue
        text, score = engine.upright(part)
        if text.strip() and score > float(item[2]):
            item[1], item[2] = text, score


def code_lines(engine, result, picture):
    """(lines, numbered) of a picture of code: its numbered listing, else its screenshot; ([], False) for neither."""
    lines = numbered(result)
    if not lines and not screenshot(result):  # judged on the words first: most pictures are not code
        return tree(result), False
    import numpy
    from PIL import Image
    with Image.open(picture) as image:
        pixels = numpy.asarray(image.convert('RGB'))
    if hasattr(engine, 'upright'):
        turned_back(engine, result, pixels)
    if lines:
        return numbered(result) or lines, True
    grey = pixels.mean(axis=2)

    def ink(left, top, right, bottom):
        left, top = max(int(left), 0), max(int(top), 0)
        part = grey[top:max(int(bottom), top), left:max(int(right), left)]
        if not part.size:
            return None
        marks = abs(part - numpy.median(part)) > 60
        ys, xs = numpy.nonzero(marks)
        return (left + xs.min(), top + ys.min(), left + xs.max() + 1, top + ys.max() + 1) if len(xs) >= 6 else None

    def read(box):
        pad = 8
        part = pixels[max(box[1] - pad, 0):box[3] + pad, max(box[0] - pad, 0):box[2] + pad]
        return engine.line(part)

    return tree(result) or screenshot(result, ink, read), False


def _within(item, left, top, right, bottom):
    return left <= sum(p[0] for p in item[0]) / len(item[0]) <= right \
        and top <= sum(p[1] for p in item[0]) / len(item[0]) <= bottom


def outside(result, areas):
    """The lines of a whole-page reading that stand in none of the pictures."""
    return [item for item in result or [] if not any(_within(item, *area) for area in areas)]


def pictured_code(result, areas):
    """Whether what a whole-page reading found inside one of the pictures (left, top, right, bottom in the reading's
    pixels) is code, which only reading that picture by itself keeps line by line."""
    for area in areas:
        inside = [item for item in result or [] if _within(item, *area)]
        if numbered(inside) or screenshot(inside) or tree(inside):
            return True
    return False


def stray(result):
    """A picture where all that was read is a lone character or two ("0" off a ring, "O" off a coin) holds no words."""
    return bool(result) and len(result) <= 2 and all(len(item[1].strip()) <= 1 for item in result)
