"""Structured page records (pages.json): page words, checked tables, flag codes, OCR.

Each record: page, text, tables, flags, flag_details, reasons, notes, ocr, markdown.
text is the page body only; flags are the fixed codes of flagcodes.py; reasons are for people to read.
"text" holds only words from the file; anything the converter adds goes in other fields.
"""
import itertools
import math
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from functools import lru_cache
from pathlib import Path
from html import escape, unescape
from statistics import median

import pdfengine
from flagcodes import codes as flag_codes, details as flag_details

JUNK = re.compile(r'[�-\x00-\x08\x0c\x0e-\x1f]')
OCR_MINIMUM = .7
CHART_OCR_MINIMUM = .5  # short axis and value labels score low; used only where the labels form a chart
TABLE_MINIMUM = .5  # a cell inside a recognised grid is kept down to this confidence and counted in 'doubtful'


# TeX's large-symbol font (cmex10) has no Unicode map in most PDFs: a display sum
# extracts as "X", a product as "Y" and big brackets as control codes. Its layout is fixed.
CMEX = {
    **dict(zip(range(0x00, 0x10), '()[]⌊⌋⌈⌉{}⟨⟩|‖/\\')),
    **dict(zip(range(0x10, 0x30), '()()[]⌊⌋⌈⌉{}⟨⟩/\\()[]⌊⌋⌈⌉{}⟨⟩/\\/\\')),
    **dict(zip(range(0x44, 0x62), '⟨⟩⊔⊔∮∮⊙⊙⊕⊕⊗⊗∑∏∫⋃⋂⊎⋀⋁∑∏∫⋃⋂⊎⋀⋁∐∐')),
    **dict(zip(range(0x62, 0x68), 'ˆˆˆ˜˜˜')),  # wide hats and tildes
    **dict(zip(range(0x70, 0x75), '√√√√√')),
}


@lru_cache(maxsize=None)  # asked for every character of every page, about a few font names
def large_symbol_font(font):
    """TeX's large-symbol font, under its usual names (cmex10, CMEX7, a subset prefix such as ABCDEF+CMEX10)."""
    return bool(re.match(r'(?:[A-Z]{6}\+)?(?:CMEX|cmex)\d*$', font or ''))


def large_symbol(font, char):
    """The real sign for a character of TeX's large-symbol font; other characters are returned as they are."""
    # The extractor's own spaces carry the font too, and code 0x20 there is a bracket, so spaces stay spaces.
    return CMEX.get(ord(char), char) if len(char) == 1 and char != ' ' and large_symbol_font(font) else char


def large_operator(font, char):
    """Like large_symbol, but only sums, products, integrals and the like; big brackets keep their codes,
    which tell the fraction reading that a fraction sits inside a tall bracket."""
    sign = large_symbol(font, char)
    return sign if sign in '∑∏∫∮⋃⋂⊎⋀⋁∐⊔⊙⊕⊗' else char


def large_symbol_text(span):
    return ''.join(large_symbol(span['font'], c) for c in span['text'])


def page_words(page):
    """page.get_text('words'), with the real signs for characters drawn in TeX's large-symbol font."""
    found = page.get_text('words', sort=False)
    if not any(large_symbol_font(font[3]) for font in page.get_fonts()):
        return found  # most pages: no character-by-character pass is needed
    signs = {}
    for b, block in enumerate(page.get_text('rawdict')['blocks']):
        for l, line in enumerate(block.get('lines', [])):
            chars = [(c['c'], span['font']) for span in line['spans'] for c in span.get('chars', [])]
            if not any(large_symbol_font(font) for _, font in chars):
                continue
            text = ''.join(large_symbol(font, c) if c.strip() else ' ' for c, font in chars)
            for n, word in enumerate(text.split()):
                signs[(block['number'], l, n)] = word
    if not signs:
        return found
    result = []
    for w in found:
        sign = signs.get(tuple(w[5:8]))
        result.append((*w[:4], sign, *w[5:]) if sign and len(sign) == len(w[4]) else w)
    return result


def indented_source_blocks(page):
    """Conservative horizontal monospaced source excerpts, with measured spacing.

    These are supplemental source text, not inferred syntax or OCR. Split at
    prose, font changes, columns and large vertical gaps; reject non-grid text.
    Literal spaces survive, while positioning supplies missing leading spaces.
    """
    groups, group = [], []
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            spans = [s for s in line['spans'] if s.get('chars')]
            chars = [c for s in spans for c in s['chars']]
            if chars and not ''.join(c['c'] for c in chars).strip():
                continue
            valid = bool(spans and abs(line['dir'][0] - 1) < .001
                         and abs(line['dir'][1]) < .001
                         and all(s['flags'] & 8 for s in spans)
                         and len({s['font'] for s in spans}) == 1
                         and max(s['size'] for s in spans) <= min(s['size'] for s in spans) * 1.02)
            if not valid:
                if group:
                    groups.append(group)
                    group = []
                continue
            advances = [b['origin'][0] - a['origin'][0]
                        for s in spans for a, b in zip(s['chars'], s['chars'][1:])
                        if b['origin'][0] > a['origin'][0]]
            if not advances:
                advances = [c['bbox'][2] - c['bbox'][0] for c in chars if c['bbox'][2] > c['bbox'][0]]
            if not advances:
                continue
            width = median(advances)
            item = (spans[0]['font'], spans[0]['size'], chars[0]['origin'], width, chars)
            if group:
                prev = group[-1]
                dy = item[2][1] - prev[2][1]
                if (item[0] != prev[0] or abs(item[1] - prev[1]) > prev[1] * .02
                        or not .5 * item[1] <= dy <= 1.9 * item[1]
                        or abs(item[2][0] - prev[2][0]) > width * 16):
                    groups.append(group)
                    group = []
            group.append(item)
    if group:
        groups.append(group)
    result = []
    for group in groups:
        if len(group) < 2:
            continue
        width = median(item[3] for item in group)
        base = min(item[2][0] for item in group)
        rendered, valid = [], True
        for _, _, _, line_width, chars in group:
            text = ''
            start = (chars[0]['origin'][0] - base) / width
            leading = round(start)
            if abs(start - leading) > .35:
                valid = False
                break
            for char in chars:
                offset = leading + (char['origin'][0] - chars[0]['origin'][0]) / line_width
                column = round(offset)
                if abs(offset - column) > .2 or column < len(text) or column > 500:
                    valid = False
                    break
                text += ' ' * (column - len(text)) + char['c']
            rendered.append(text.rstrip())
        if valid and any(text.startswith(' ') or '  ' in text for text in rendered):
            result.append('\n'.join(rendered))
    return result


def accent_spans(spans):
    """A bar, hat or tilde TeX drew over the letter after it (its own character, at the end of the span before)
    is joined to that letter."""
    result = []
    for span in spans:
        mark = result[-1] if result else None
        if (mark and mark['text'][-1:] in ACCENTS and span['text'][:1].isalpha()
                and abs(mark['origin'][1] - span['origin'][1]) < .45 * span['size']
                and mark['bbox'][0] - 1 <= (span['bbox'][0] + span['bbox'][2]) / 2 <= mark['bbox'][2] + 1
                and span['bbox'][0] < mark['bbox'][2] - .2 * span['size']):
            accent = mark['text'][-1]
            if mark['text'][:-1].strip():
                result[-1] = {**mark, 'text': mark['text'][:-1]}
                result.append({**span, 'text': unicodedata.normalize('NFC', span['text'][:1] + ACCENTS[accent] + span['text'][1:])})
            else:
                result[-1] = {**span, 'text': unicodedata.normalize('NFC', span['text'][:1] + ACCENTS[accent] + span['text'][1:])}
        else:
            result.append(span)
    return result


def joined_lines(page):
    """Horizontal text lines, with fragments of one printed line put back together.

    A raised or lowered run can start a separate PDF line or block, which leaves an
    exponent with no base. Fragments join only when they touch and share most of
    their height, so columns and table cells stay apart. Returns lists of spans;
    a span that began a later fragment has 'joined' set.
    """
    lines = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            direction = line.get('dir', (1, 0))
            if abs(direction[0] - 1) > .01 or abs(direction[1]) > .01 or not line['spans']:
                continue
            line = {**line, 'spans': accent_spans([{**span, 'text': large_symbol_text(span)} if large_symbol_font(span['font']) else span
                                                   for span in line['spans']])}
            box = pdfengine.Rect(line['bbox'])
            for other in reversed(lines[-12:]):
                size = max(s['size'] for s in other['spans'] + line['spans'])
                shared = min(box.y1, other['box'].y1) - max(box.y0, other['box'].y0)
                if (line['spans'][0]['size'] <= other['spans'][-1]['size'] * .85
                        and -1 <= box.x0 - other['box'].x1 <= size * .3
                        and shared >= .5 * min(box.height, other['box'].height)):
                    first, *rest = line['spans']
                    other['spans'] += [{**first, 'joined': True}, *rest]
                    other['box'] |= box
                    break
                # A subscript under a raised power on the same base (x with 2 above and t-1 below) is a
                # separate line that starts under the power; it goes in front of the power.
                *front, last = other['spans']
                first, *rest = line['spans']
                biggest = max(s['size'] for s in other['spans'])
                lead = [first]
                while rest and rest[0]['size'] <= biggest * .85 and abs(rest[0]['origin'][1] - first['origin'][1]) < .1 * biggest:
                    lead.append(rest.pop(0))
                base = next((s for s in reversed(front) if s['size'] > biggest * .85 and s['text'].strip()), None)
                # The base must be a letter, digit or closing bracket that the small text touches; a stacked
                # inline fraction (1 over m) after a dot, an operator or a space has no bar and no base.
                if base and not (base['text'][-1:].isalnum() or base['text'][-1:] in ")]}|'\u2032" or unicodedata.category(base['text'][-1:] or ' ') == 'Mn'):
                    base = None
                if (base and front and last['size'] <= biggest * .85 and first['size'] <= biggest * .85 and last['text'].strip()
                        and last['origin'][1] < base['origin'][1] - .2 * biggest
                        and .1 * biggest <= first['origin'][1] - base['origin'][1] <= .5 * biggest
                        and abs(first['bbox'][0] - last['bbox'][0]) <= .3 * biggest and len(''.join(l['text'] for l in lead).strip()) <= 8
                        and not other.get('stacked') and shared >= .3 * min(box.height, other['box'].height)):
                    other['spans'] = [*front, {**first, 'joined': True, 'stacked': True}, *lead[1:], {**last, 'after_stacked': True}, *rest]
                    other['box'] |= box
                    other['stacked'] = True
                    break
            else:
                lines.append({'spans': list(line['spans']), 'box': box})
    return [line['spans'] for line in lines]


def mark_in_place(content, marked):
    """Put the raised and lowered marks into the main text where that is certain.

    Only a whole line that appears exactly once, and reads the same apart from
    the marks, is replaced; so is a run of two or more words that stands once, inside a longer line.
    """
    lines = content.split('\n')
    for line in marked:
        plain = unescape(re.sub(r'</?su[pb]>', '', line)).split()
        same = [i for i, existing in enumerate(lines) if existing.split() == plain]
        if len(same) == 1:
            lines[same[0]] = unescape(line)
            continue
        # A lowered or raised run that was read onto a line of its own, just below.
        runs = re.findall(r'<su[pb]>(.*?)</su[pb]>', line)
        if len(runs) == 1:
            without = unescape(re.sub(r'<su[pb]>.*?</su[pb]>', '', line)).split()
            same = [i for i, existing in enumerate(lines) if existing.split() == without]
            if len(same) == 1:
                after = next((i for i in range(same[0] + 1, len(lines)) if lines[i].strip()), None)
                if after is not None and lines[after].strip() == unescape(runs[0]).strip():
                    lines[same[0]] = unescape(line)
                    del lines[after]
                    continue
        # A marked PDF line that is a part of one longer printed line of the text.
        lines = marked_inside_line(lines, plain, unescape(line))
    return '\n'.join(lines)


def marked_inside_line(lines, plain, marked):
    """Replace the words `plain` by `marked` when they stand once, as a run of words, in one line of `lines`.

    A printed line that was read from several PDF lines is one line of the text, so a marked PDF line is a part of
    it. Fewer than two words, or a run that stands twice anywhere, is left alone.
    """
    if len(plain) < 2:
        return lines
    pattern = re.compile(r'(?<!\S)' + r'\s+'.join(re.escape(word) for word in plain) + r'(?!\S)')
    found = [(i, m) for i, existing in enumerate(lines) for m in pattern.finditer(existing)]
    if len(found) != 1:
        return lines
    i, match = found[0]
    return [*lines[:i], lines[i][:match.start()] + marked + lines[i][match.end():], *lines[i + 1:]]


def mark_in_tables(content, marked):
    """Put raised and lowered marks into the table cells whose whole text is a marked line.

    Cells are matched by their exact text, so only a cell that reads the same apart from the marks changes, and a
    text that two different marked lines share is left alone.
    """
    found = {}
    for line in marked:
        if not re.search(r'</?su[pb]>', line):
            continue
        plain = ' '.join(unescape(re.sub(r'</?su[pb]>', '', line)).split())
        found.setdefault(plain, set()).add(unescape(line))
    found = {plain: next(iter(lines)) for plain, lines in found.items() if len(lines) == 1}
    out = []
    for text in content.split('\n'):
        if text.lstrip().startswith('|'):
            cells = re.split(r'(?<!\\)\|', text)
            cells = [(' ' + found[' '.join(c.replace('\\|', '|').split())] + ' ') if ' '.join(c.split()) in found else c for c in cells]
            text = '|'.join(cells)
        out.append(text)
    return '\n'.join(out)


NOTE_HEADINGS = ('[Supplemental source text with superscripts', '[Stacked fractions on this page', '[Sums, products and limits',
                 '[Equations with their numbers', '[Displayed equations read as whole lines', '[Large brace with rows')


def bare_math(text):
    """A formula without the choices of writing it: spacing, braces, and brackets round a single term."""
    text = re.sub(r'<su([pb])>(.*?)</su[pb]>', lambda m: ('^' if m[1] == 'p' else '_') + m[2], unescape(text))
    text = re.sub(r'([_^])\{([^{}]*)\}', r'\1\2', text)
    return ' '.join(re.sub(r'\((\w+)\)', r'\1', text).split())


def said_already(line, body):
    """Whether a formula with a division stands in the text already, however either is spaced."""
    marks = ''.join(bare_math(line).split())
    return len(marks) >= 3 and '/' in marks and bool(re.search(r'(?<![\w.])' + r'\s*'.join(map(re.escape, marks)) + r'(?![\w.]*\w)', body))


def drop_repeated_notes(content):
    """Leave out of the notes under a page each line the text above already holds, written the same way.

    A note is there to add what the running text lost. A line that stands in the text as it is, marks and all,
    adds nothing; a note left with no line goes with its heading.
    """
    lines = content.split('\n')
    notes, at = [], 0
    while at < len(lines):
        if lines[at].startswith(NOTE_HEADINGS):
            end = at + 1
            while end < len(lines) and lines[end].startswith('- '):
                end += 1
            notes.append((at, end))
            at = end
        else:
            at += 1
    if not notes:
        return content
    noted = {i for start, end in notes for i in range(start, end)}
    body = ' ' + ' '.join(' '.join(line for i, line in enumerate(lines) if i not in noted).split()) + ' '
    said = bare_math(body)
    drop = set()
    for start, end in notes:
        repeated, seen = set(), set()
        for i in range(start + 1, end):
            line = ' '.join(lines[i][2:].split())
            if line in seen or ' ' + line + ' ' in body or said_already(line, said):
                repeated.add(i)
            seen.add(line)
        drop |= repeated
        if len(repeated) == end - start - 1:
            drop.add(start)
            if start and not lines[start - 1].strip():
                drop.add(start - 1)  # the blank line that set the note apart
    return '\n'.join(line for i, line in enumerate(lines) if i not in drop)


def join_fractions(content, fractions):
    # Replace a fraction's scattered lines with "(top)/(bottom)" where that is certain.
    for fraction in fractions:
        match = re.fullmatch(r'(?:(.*) )?\((.*)\)/\((.*)\)', unescape(re.sub(r'</?su[pb]>', '', fraction)))
        parts = sorted(part for part in match.groups() if part)
        lines = content.split('\n')
        filled = [i for i, line in enumerate(lines) if line.strip()]
        size = len(parts)
        same = [filled[k:k + size] for k in range(len(filled) - size + 1)
                if sorted(lines[i].strip() for i in filled[k:k + size]) == parts]
        if len(same) == 1:
            lines[same[0][0]:same[0][-1] + 1] = [unescape(fraction)]
            content = '\n'.join(lines)
    return content


EMPTY_SET_TEXT = re.compile(r'(?<![\w/])/0(?!\d)')


def empty_set_fixer(page):
    """A function that writes the empty set as ∅ where the page draws it as a slash over a zero.

    TeX can build the sign from two characters, a slash printed over a zero, which extract as "/0".
    A real slash followed by a zero sits beside the zero, not over it. The text is changed only
    when every "/0" in the page text is such an overstrike, so a page that also holds a genuine
    "/0" is left as it was.
    """
    overstruck = 0
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            for span in line['spans']:
                chars = span.get('chars', [])
                for slash, zero in zip(chars, chars[1:]):
                    if slash['c'] == '/' and zero['c'] == '0':
                        s, z = slash['bbox'], zero['bbox']
                        if z[0] < s[0] - .02 * span['size'] and s[2] <= z[2] + .02 * span['size']:
                            overstruck += 1
    if not overstruck or len(EMPTY_SET_TEXT.findall(page.get_text())) != overstruck:
        return lambda text: text
    return lambda text: EMPTY_SET_TEXT.sub('\u2205', text)


def raised_after_base(before):
    """Whether the text just before a raised number ends in something that can carry a power.

    Works on the unescaped text with tags removed, so an escaped apostrophe (&#x27;) is a prime and a closing
    </sub> is no obstacle. A letter, digit, closing bracket, bar, prime, factorial, accent or period is a base;
    so is a lone variable letter set off by a space (n ²/2). A space after a digit (2 ½), after a whole word
    (odds are ½), after a capital letter (vitamin B ½), after a factorial mark or after a short bracketed
    label ((a) ½, [3] ½) means the raised number is a fraction.
    """
    text = unescape(re.sub(r'<[^>]*>', '', before))
    stripped = text.rstrip()
    if not stripped:
        return False
    last = stripped[-1]
    if stripped != text:
        word = re.search(r'\w+$', stripped)
        if last in ')]}':
            # A short label such as (a), [3] or (iv) numbers a list or a mark; the number after it is a fraction.
            opened = {')': '(', ']': '[', '}': '{'}[last]
            label = re.search(re.escape(opened) + r'(\w{1,3})' + re.escape(last) + '$', stripped)
            return not label
        return bool(unicodedata.category(last).startswith('L') and word and len(word[0]) == 1 and word[0].islower()
                    and word[0] != 'a' or last in "|'\u2032\u2033\u2019" or unicodedata.combining(last))
    return (last.isalnum() or last in ")]}|!.'\u2032\u2033\u2019" or bool(unicodedata.combining(last)))


def drawn_underscores(page):
    """Pairs of words that a drawn underscore joins: TeX sets \\_ as a short rule on the baseline, which has no
    character, so the two words extract with a space between (conv2 x for conv2_x)."""
    words = page.get_text('words')
    rules = []
    for drawing in page.get_drawings():
        for item in drawing['items']:
            # TeX draws the underscore as a thin filled rectangle; other writers stroke a line.
            if item[0] == 'l' and abs(item[1].y - item[2].y) <= .3:
                left, right = sorted((item[1].x, item[2].x))
                rules.append((left, right, item[1].y))
            elif item[0] == 're' and item[1].height <= 1 and drawing.get('fill') is not None:
                rules.append((item[1].x0, item[1].x1, (item[1].y0 + item[1].y1) / 2))
    # A page of drawings holds thousands of rules and words: each rule looks only at those near it.
    level = sorted(rules, key=lambda r: r[2])
    heights = [r[2] for r in level]
    ends = sorted(words, key=lambda w: w[2])
    starts = sorted(words, key=lambda w: w[0])
    end_at, start_at = [w[2] for w in ends], [w[0] for w in starts]

    def beside(found, at, x, side, y):
        near = found[bisect_left(at, x - 2):bisect_right(at, x + 2)]
        return [w for w in near if abs(w[side] - x) <= 1 and w[1] - .5 <= y <= w[3] + 1.5 and y >= w[1] + .6 * (w[3] - w[1])]

    pairs = []
    for left, right, y in rules:
        # A rule that runs on into another is a piece of an underline or of a table's line: an underscore stands alone.
        if any(abs(other - y) <= .5 and start <= right + 1 and end >= left - 1
               and (abs(start - left) > 1 or abs(end - right) > 1)
               for start, end, other in level[bisect_left(heights, y - 1):bisect_right(heights, y + 1)]):
            continue
        before = beside(ends, end_at, left, 2, y)
        after = beside(starts, start_at, right, 0, y)
        if len(before) == 1 and len(after) == 1 and 1 <= right - left <= 1.2 * (before[0][3] - before[0][1]):
            pairs.append((before[0][4], after[0][4]))
    return pairs


def join_underscores(content, pairs):
    """The words in these pairs written with an underscore between them, wherever they stand side by side.

    A name with two underscores arrives as two pairs that share their middle word, so a word already joined on one
    side still counts as a word on that side. The pairs are taken in page order, never in a set's order, which
    changes from run to run."""
    for left, right in dict.fromkeys(pairs):
        content = re.sub(r'(?:(?<!\S)|(?<=\\_))' + re.escape(left) + ' ' + re.escape(right) + r'(?=\s|\\_|$)',
                         lambda m: left + '\\_' + right, content)
    return content


def under_other_text(spans, lines, left, right, y):
    """True when a rule from left to right at height y also runs under another printed line on this baseline:
    a table's rule, which is neither an underline nor a fraction bar.

    The other text must stand well apart, as another cell does: pieces of one fraction top stand close together."""
    mine = {id(span) for span in spans}
    printed = [span for span in spans if span['text'].strip()]
    baseline = max(span['origin'][1] for span in printed)
    apart = 1.5 * max(span['size'] for span in printed)
    start, end = min(s['bbox'][0] for s in printed), max(s['bbox'][2] for s in printed)
    return any(id(other) not in mine and other['text'].strip() and left - 1 <= other['bbox'][0] and other['bbox'][2] <= right + 1
               and abs(other['origin'][1] - baseline) <= 1.5
               and max(other['bbox'][0] - end, start - other['bbox'][2]) >= apart
               for line in lines for other in line)


# A raised run with no digit that still changes the reading: an ion's sign (Ag⁺) or a step in brackets (X⁽ᵗ⁾).
CHARGE_OR_INDEX = re.compile(r'[A-Za-z)\]]<sup>(?:[+\u2212]|\([a-z]{1,2}\)) ?</sup>|[A-Za-z)\]]<sup>-</sup>(?=\()')  # a hyphen as a minus only before a state (Cl⁻(aq))


def superscript_lines(page):
    """Source lines with small raised or lowered runs marked <sup> or <sub>.

    PDF superscript flags alone also mark fraction numerators and punctuation.
    Require a smaller font, a shifted baseline and a nearby preceding base on
    the same horizontal line; only lines with a digit in a shifted run, or a short lowered letter run, are kept.
    Subscripts carry no PDF font flag, so geometry alone decides them. Omit lines above fraction bars: their denominator
    may be a separate PDF line. This preserves placement, not inferred algebra.

    A rule that also runs under other text on the same baseline is a table's rule, not an underline or a fraction
    bar, so it does not exclude the line (a last-row cell such as 1.8×10<sup>9</sup> would otherwise read as 1.8×109).
    """
    result = []
    bars = []
    for drawing in page.get_drawings():
        for item in drawing['items']:
            if item[0] == 'l' and abs(item[1].y - item[2].y) < .5:
                left, right = sorted((item[1].x, item[2].x))
                if right - left >= 2:
                    bars.append((left, right, (item[1].y + item[2].y) / 2))
            elif item[0] == 're' and item[1].width >= 2 and item[1].height <= 1:
                rect = item[1]
                bars.append((rect.x0, rect.x1, (rect.y0 + rect.y1) / 2))
    line_spans = [[s for s in spans if pdfengine.Rect(s['bbox']).intersects(page.rect)] for spans in joined_lines(page)]
    for spans in line_spans:
        if not spans:
            continue
        # Underlined text is conservatively omitted too. A partial source
        # line must not present a fraction numerator as a complete formula.
        if any(left <= span['bbox'][0] + 1 and right >= span['bbox'][2] - 1
               and span['origin'][1] - .1 * span['size'] <= y <= span['origin'][1] + span['size']
               and not under_other_text(spans, line_spans, left, right, y)
               for span in spans if span['text'].strip()
               for left, right, y in bars):
            continue
        pieces, base, previous, shift, has_number, nested = [], None, None, None, False, None
        for span in spans:
            value = span['text']
            if not value.strip():
                # Spacing spans can inherit the raised baseline and body
                # font size; don't let them become the next run's base.
                pieces.append(escape(value))
                continue
            edge = base['bbox'][2] if base and span.get('after_stacked') else previous['bbox'][2] if previous else 0  # a power set over its subscript starts at the base
            small = bool(
                base and previous and span['size'] <= base['size'] * .85
                and -.2 * base['size'] <= span['bbox'][0] - edge <= base['size'] * .5
            )
            # A script of a script (the lowered i of e^{s·u_i}) opens inside the open one instead of replacing it.
            inside = (shift and previous and not span.get('after_stacked') and span['size'] <= previous['size'] * .8
                      and -.2 * previous['size'] <= span['bbox'][0] - previous['bbox'][2] <= previous['size'] * .5
                      and abs(previous['origin'][1] - span['origin'][1]) >= .1 * previous['size'])
            if inside:
                tag = 'sup' if previous['origin'][1] - span['origin'][1] > 0 else 'sub'
                if tag != nested:
                    pieces.append((f'</{nested}>' if nested else '') + f'<{tag}>')
                nested = tag
                pieces.append(escape(value))
                has_number = has_number or bool(tag == 'sub' and re.fullmatch(r'[A-Za-z]{1,5}[,\d]*', value.strip()) or re.search(r'[\d\u2032\u2033]', value))
                previous = span
                continue
            if nested:
                pieces.append(f'</{nested}>')
                nested = None
            rise = (base['origin'][1] - span['origin'][1]) / base['size'] if small else 0
            # A run cut off from its base carries no superscript flag.
            split = bool(span.get('joined') and re.fullmatch(r'[-\u2212+]?\w{1,3}', value.strip())
                         and base and re.search(r'[\w)\]]$', base['text']))
            tag = ('sup' if rise >= .15 and (split or span['flags'] & pdfengine.TEXT_FONT_SUPERSCRIPT)
                   else 'sub' if rise <= -.12 else None)
            if small and base['font'].upper().startswith('CMEX') and base['text'].strip()[-1:] in ('∑', '∏', '∫'):
                # TeX's large operators hang below their own baseline, so a limit beside one is placed by its distance
                # from that baseline: the upper limit stands just under it, the lower one about a whole size under it
                tag = 'sup' if span['origin'][1] - base['origin'][1] < .65 * base['size'] else 'sub'
            if tag != shift:
                pieces.append((f'</{shift}>' if shift else '') + (f'<{tag}>' if tag else ''))
            shift = tag
            pieces.append(escape(value))
            # A lowered letter run (x_i, A_n) counts too, when it is short and sits against its base.
            has_number = has_number or bool(tag == 'sub' and re.fullmatch(r'[A-Za-z]{1,5}[,\d]*', value.strip())
                                            or tag and re.search(r'[\d\u2032\u2033]', value))
            if not tag:
                base = span
            previous = span
        if nested:
            pieces.append(f'</{nested}>')
        if shift:
            pieces.append(f'</{shift}>')
        line = ''.join(pieces).strip()
        # A small raised number that stands alone before a slash is a fraction written inline (1/2), not a power.
        line = re.sub(r'<sup>(\d+)</sup>([/\u2044])(?:<sub>(\d+)</sub>|(\d+))(?!\w)',
                      lambda m: m[0] if raised_after_base(m.string[:m.start()]) else f'{m[1]}/{m[3] or m[4]}', line)
        if (has_number or CHARGE_OR_INDEX.search(line)) and re.search(r'</su[pb]>', line):
            result.append(line)
    return result


def math_chars(page):
    """Every character with its size and baseline; TeX's radical, which extracts as "p", reads as a root sign."""
    chars = []
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            for span in line['spans']:
                radical = span['font'].upper().startswith(('CMSY', 'CMEX'))
                for char in span.get('chars', []):
                    value = '√' if radical and char['c'] == 'p' else large_symbol(span['font'], char['c'])
                    chars.append((pdfengine.Rect(char['bbox']), value, span['size'], char['origin']))
    return joined_accents(chars)


def joined_accents(chars):
    """A hat, tilde or bar that TeX drew over a letter (its own character) is joined to that letter."""
    marks = [c for c in chars if c[1] in ACCENTS]
    if not marks:
        return chars
    gone = set()
    out = list(chars)
    for mark in marks:
        centre = (mark[0].x0 + mark[0].x1) / 2
        # a mark belongs to a letter as big as itself: the subscript beside the letter (the i of t_i) is not the one under a tilde
        below = [(k, c) for k, c in enumerate(out) if c[1].isalpha() and len(c[1]) == 1 and c[2] >= .85 * mark[2] and k not in gone
                 and c[0].x0 - 1 - .25 * c[2] <= centre <= c[0].x1 + 1 + .25 * c[2]
                 and mark[3][1] < c[3][1] - .3 * c[2] and c[3][1] - mark[3][1] < 1.3 * c[2] and mark[0].y1 <= c[0].y0 + .7 * c[2]]
        if below:
            exact = [kc for kc in below if kc[1][0].x0 - 1 <= centre <= kc[1][0].x1 + 1]
            below = exact or below
        if below:
            k, letter = min(below, key=lambda kc: kc[1][3][1] - mark[3][1])
            out[k] = (letter[0], unicodedata.normalize('NFC', letter[1] + ACCENTS[mark[1]]), letter[2], letter[3])
            gone.add(id(mark))
    return [c for c in out if id(c) not in gone]


def marked_words(words, chars):
    """The words as text, keeping raised and lowered characters marked."""
    return ' '.join(marked_word_list(words, chars))


def marked_word_list(words, chars):
    """Each word as text, keeping raised and lowered characters marked."""
    found = [sorted((c for c in chars if word[0] <= (c[0].x0 + c[0].x1) / 2 <= word[2] and word[1] <= (c[0].y0 + c[0].y1) / 2 <= word[3]
                     and not c[1].isspace()),
                    key=lambda c: c[3][0]) for word in words]
    for index, (word, inside) in enumerate(zip(words, found)):
        if len(inside) != len(word[4]):
            middle, reach = (word[1] + word[3]) / 2, (word[3] - word[1]) * .35
            inside = [c for c in inside if abs((c[0].y0 + c[0].y1) / 2 - middle) <= reach]
            found[index] = inside if len(inside) == len(word[4]) else []
    everything = [c for inside in found for c in inside]
    result = []
    if everything:
        everything = [c for c in everything if c[1] not in '.,;'] or everything
        sizes = Counter(round(c[2], 1) for c in everything)
        usual = max(sizes, key=lambda size: (sizes[size], size))
        baselines = sorted(c[3][1] for c in everything if round(c[2], 1) == usual)
        baseline = baselines[len(baselines) // 2]
    for word, inside in zip(words, found):
        if not inside:
            result.append(escape(word[4], quote=False))
            continue
        text, shift = '', None
        for _, value, size, origin in inside:
            rise = (baseline - origin[1]) / usual if size <= usual * .85 else 0
            tag = 'sup' if .15 <= rise <= .6 else 'sub' if -.4 <= rise <= -.1 else None
            if tag != shift:
                text += (f'</{shift}>' if shift else '') + (f'<{tag}>' if tag else '')
                shift = tag
            text += escape(value, quote=False)
        result.append(text + (f'</{shift}>' if shift else ''))
    return result


def loose_fractions(page):
    """Fractions drawn as text over a short bar over text, written as "(top)/(bottom)".

    Deliberately narrow: the bar must not belong to a grid or a set of rules, and
    both parts must sit close to it, inside its ends and near its middle.
    """
    bars, uprights = [], []
    for drawing in page.get_drawings():
        curved = any(item[0] == 'c' for item in drawing['items'])
        for item in drawing['items']:
            if curved and item[0] == 'l':
                continue
            if item[0] == 'l':
                a, b = item[1], item[2]
                if abs(a.y - b.y) < .5:
                    bars.append((min(a.x, b.x), max(a.x, b.x), (a.y + b.y) / 2))
                elif abs(a.x - b.x) < .5:
                    uprights.append((a.x, min(a.y, b.y), max(a.y, b.y)))
            elif item[0] == 're':
                r = item[1]
                if r.height <= 1.5 and r.width > r.height:
                    bars.append((r.x0, r.x1, (r.y0 + r.y1) / 2))
                elif r.width <= 1.5:
                    uprights.append((r.x0, r.y0, r.y1))
                else:
                    uprights += [(r.x0, r.y0, r.y1), (r.x1, r.y0, r.y1)]
    chained = []
    for left, right, y in sorted(bars, key=lambda bar: (round(bar[2]), bar[0])):
        if chained and abs(chained[-1][2] - y) < .5 and left - chained[-1][1] <= 1:
            chained[-1] = (chained[-1][0], max(chained[-1][1], right), y)
        else:
            chained.append((left, right, y))
    bars = chained
    if len(bars) > 200 or len(uprights) > 2000:
        return []
    found = page.get_text('words', sort=False)
    chars = math_chars(page) if bars else []
    result = []
    for left, right, y in sorted(bars, key=lambda bar: (bar[2], bar[0])):
        width = right - left
        if not 3 <= width <= page.rect.width * .5:
            continue
        if any(left - 2 <= x <= right + 2 and top - 2 <= y <= bottom + 2 for x, top, bottom in uprights):
            continue  # a table or box border
        same = [other for l, r, other in bars if abs(l - left) < 2 and abs(r - right) < 2 and abs(other - y) > 1]
        if len(same) >= 3 or any(abs(other - y) < 100 and width > 40 for other in same):
            continue  # ruled rows of a table
        if any(value == '√' and abs(box.x1 - left) < 1.5 and box.y0 - 3 <= y <= box.y1 for box, value, *_ in chars):
            continue  # the bar over a square root
        parts = []
        for above in (True, False):
            near = []
            for w in found:
                height = w[3] - w[1]
                distance = y - (w[1] + w[3]) / 2 if above else (w[1] + w[3]) / 2 - y
                # Text beside the bar and level with it ("=", a comma) is not part of the fraction.
                inside = w[2] > left + 1 and w[0] < right - 1
                if inside and 0 <= distance <= height * 1.1:
                    near.append(w)
            if near:
                gap = lambda w: abs((w[1] + w[3]) / 2 - y)
                closest = min(near, key=gap)
                tallest = max(w[3] - w[1] for w in near)  # a root sign is short and sits closer than what it covers
                near = [w for w in near if gap(w) - gap(closest) <= tallest * .5]
            if not near or len(near) > 10 or any(
                    w[0] < left - 2 or w[2] > right + (5 if w[4][-1] in '.,;' else 2) for w in near):
                break
            # A line of text that runs on past the bar is an underlined phrase, not a numerator or denominator.
            beside = [w for w in found if w not in near and w[4] not in ('.', ',', ';')
                      and (w[3] - w[1]) * .3 <= (y - (w[1] + w[3]) / 2 if above else (w[1] + w[3]) / 2 - y) <= (w[3] - w[1]) * 1.1]
            if any(max(w[0] - n[2], n[0] - w[2]) < (n[3] - n[1]) * .5
                   and abs((w[1] + w[3]) - (n[1] + n[3])) / 2 <= (n[3] - n[1]) * .3 for w in beside for n in near):
                break
            end = max(w[2] - (w[2] - w[0]) / len(w[4]) * (len(w[4]) - len(w[4].rstrip('.,;'))) for w in near)
            middle = (min(w[0] for w in near) + end) / 2
            if abs(middle - (left + right) / 2) > max(width * .2, 1.6):
                break
            parts.append(sorted(near, key=lambda w: w[0]))
        if len(parts) != 2 or max(part[-1][2] - part[0][0] for part in parts) < width * .25:
            continue
        height = parts[0][0][3] - parts[0][0][1]
        before = sorted((w for w in found if w[2] <= left and abs((w[1] + w[3]) / 2 - y) <= (w[3] - w[1]) * .35), key=lambda w: w[0])
        label, edge = [], left
        for w in reversed(before):  # the text the fraction belongs to, such as "P(A) ="
            if edge - w[2] > 30:
                break
            if label and w[4].endswith(',') and any('=' in other[4] for other in before if other[2] <= w[2]):
                break
            label.insert(0, w)
            edge = w[0]
        top, bottom = (marked_words(part, chars).rstrip('.,;') for part in parts)
        result.append(f'{marked_words(label, chars) if label else ""} ({top})/({bottom})'.strip())
    return result


LATEX = {'∩': r'\cap ', '∪': r'\cup ', '∣': '|', '−': '-', '×': r'\times ', '·': r'\cdot ', '÷': r'\div ', '%': r'\%'}
SIDE = re.compile(r'[0-9A-Za-zα-ωΑ-Ωµ∩∪∣+\-−×·÷*=().,%!|\'′ √\u0300-\u036f\u1f00-\u1fff\u00c0-\u024f]+')
ACCENTS = {'¯': '\u0304', 'ˉ': '\u0304', '‾': '\u0304', 'ˆ': '\u0302', '^': '\u0302', '˜': '\u0303', '~': '\u0303', '˙': '\u0307', '¨': '\u0308', 'ˇ': '\u030c'}


def drawn_bars(page):
    """Visible horizontal strokes and thin rectangles, touching pieces joined: (left, right, y)."""
    found = []
    for drawing in page.get_drawings():
        colours = [c for c in (drawing.get('color'), drawing.get('fill')) if c is not None]
        if not any(min(c) < .9 for c in colours):
            continue
        for item in drawing['items']:
            if item[0] == 'l' and abs(item[1].y - item[2].y) < .5:
                left, right = sorted((item[1].x, item[2].x))
                found.append((left, right, (item[1].y + item[2].y) / 2))
            elif item[0] == 're' and item[1].height <= 1.5 and item[1].width > item[1].height:
                found.append((item[1].x0, item[1].x1, (item[1].y0 + item[1].y1) / 2))
    bars = []
    for left, right, y in sorted(found, key=lambda b: (round(b[2], 1), b[0])):
        # sorted by height first, so a rule at a nearly equal height further left follows one further right
        if bars and abs(bars[-1][2] - y) < .5 and left - bars[-1][1] <= 1 and bars[-1][0] - right <= 1:
            bars[-1] = (min(bars[-1][0], left), max(bars[-1][1], right), bars[-1][2])
        else:
            bars.append((left, right, y))
    return bars


class Piece(str):
    """A fraction already read, standing in for its characters as one character of a larger fraction."""
    def __new__(cls, latex, marked):
        piece = super().__new__(cls, marked)
        piece.latex = latex
        return piece


def fraction_side(chars, bar, above, words=False, bars=()):
    """The one line of text just above or below a bar, as LaTeX, or None when unsure.

    words: allow ordinary words and a longer line ("number of outcomes in B"); the caller must then
    have other proof that the bar is a fraction.

    chars: (x0, x1, baseline, size, character, box top, box bottom). Returns (latex, x0, x1, baseline, size, text with <sup> and <sub> marks).
    """
    left, right, y = bar
    near = []
    for c in chars:
        rise = (y - c[2] if above else c[2] - y) / c[3]
        if left - 2 <= (c[0] + c[1]) / 2 <= right + 2 and (.17 <= rise <= .9 if above else .55 <= rise <= 1.5):
            near.append(c)
    if not near:
        return None
    # Only the nearest line counts: raised and lowered runs sit within half a line of it.
    near.sort(key=lambda c: abs(y - c[2]))
    cluster = [near[0]]
    largest = max(c[3] for c in near)  # a raised run is nearest the bar when it sits below it, so it cannot set the step
    for c in near[1:]:
        if abs(c[2] - cluster[-1][2]) > .5 * largest:
            break
        cluster.append(c)
    near = cluster
    size = max(c[3] for c in near)
    main = [c for c in near if c[3] > size * .85]
    base = (max if above else min)(c[2] for c in main)
    # Raised and lowered runs belong to the line although their baselines differ.
    line = [c for c in chars if left - 2 <= (c[0] + c[1]) / 2 <= right + 2
            and -.6 * size <= c[2] - base <= .35 * size and c[3] <= size * 1.15]
    # A root sign is taller than the line and its baseline is off it; it belongs to this side when
    # the radicand it covers starts right at its edge.
    roots = {}
    for c in chars:
        if (c[4] == '√' and c not in line and left - 2 <= (c[0] + c[1]) / 2 <= right + 2 and c[3] <= size * 1.15
                and c[5] - .3 * size <= base <= c[6] + 1.2 * size and (c[5] < y < c[6] + .3 * size + 3 if not above else c[5] < y and 0 < y - base <= 1.2 * size) and (c[2] > y) != above
                and any(abs(d[0] - c[1]) <= 2.5 and -.6 * size <= d[2] - base <= .35 * size for d in line)):
            line.append(c)
            vinculum = [b for b in bars if abs(b[0] - c[1]) <= 3 and c[5] - 3 <= b[2] <= c[6]]
            roots[c] = vinculum[0][1] if vinculum else None
    line.sort()
    # The small number before a root sign (the 3 of a cube root) is its index, not a script of what follows.
    indexes, spent = {}, []
    for sign in roots:
        mine = [d for d in line if d not in roots and d[3] <= size * .7 and sign[0] - 2 <= d[0] <= sign[0] + .6 * (sign[1] - sign[0])
                and base - d[2] > .2 * size and d[2] - sign[5] > -.2 * size]
        if mine:
            indexes[sign] = ''.join(d[4] for d in sorted(mine))
            line = [d for d in line if d not in mine]
            spent += mine
    # A glyph in this space that is not part of the line (a large bracket, integral or
    # second row) would be silently lost, so the whole fraction is left alone.
    low, high = (base - .9 * size, y) if above else (y, base + .3 * size)
    if any(c not in line and c not in spent and left - 1 <= (c[0] + c[1]) / 2 <= right + 1
           and not (c[4] == '√' and c[5] < y < c[6])  # the root sign of the other side, drawn across the bar
           and (low < (c[5] + c[6]) / 2 < high or c[2] - .6 * c[3] < high and c[2] > low + .1 * c[3])
           for c in chars):
        return None
    if any(not isinstance(c[4], Piece) and not SIDE.fullmatch(c[4]) for c in line):
        return None
    text, marked, checks, shift, previous = '', '', '', None, None
    covered = None  # right edge of the radicand while a root sign's bracket is open
    inner, outer_base = None, None  # a script inside the open script (the i of e^{s u_i}), and the open script's baseline
    for glyph in line:
        x0, x1, baseline, small, value, _, _ = glyph
        deeper = bool(shift and outer_base is not None and small <= size * .7 and previous is not None
                      and abs(outer_base - baseline) / size >= .07 and glyph not in roots)
        if inner and not deeper:
            text += '}'
            checks += '}'
            marked += '</sup>' if inner == '^' else '</sub>'
            inner = None
        if covered is not None and x0 > covered - .5:
            if shift:
                text += '}'
                checks += '}'
                marked += '</sup>' if shift == '^' else '</sub>'
                shift = None
            text += '}'
            checks += ')'
            marked += ')'
            covered = None
        rise = (base - baseline) / size
        if glyph in roots:
            if shift:
                return None
            rest = [d for d in line if d[0] >= x1 - 2.5 and d is not glyph]
            ends = roots[glyph]
            grouped = ends is not None and sum(1 for d in rest if d[1] <= ends + 1 and d[3] > size * .85) > 1
            gap = 0 if previous is None else x0 - previous
            if gap > size * .15:
                text += ' '
                checks += ' '
                marked += ' '
            index = indexes.get(glyph)
            text += ('\\sqrt[' + index + ']{') if index and grouped else ('\\sqrt[' + index + '] ') if index else '\\sqrt{' if grouped else '\\sqrt '
            checks += '√(' if grouped else '√'
            marked += (f'<sup>{index}</sup>' if index else '') + ('√(' if grouped else '√')
            covered = ends if grouped else None
            previous = x1
            continue
        if deeper:
            tag2 = '^' if outer_base - baseline > 0 else '_'
            if inner != tag2:
                if inner:
                    text += '}'
                    checks += '}'
                    marked += '</sup>' if inner == '^' else '</sub>'
                text += tag2 + '{'
                checks += tag2 + '{'
                marked += '<sup>' if tag2 == '^' else '<sub>'
                inner = tag2
            if isinstance(value, Piece) or x0 - previous > size:
                return None
            text += value
            checks += value
            marked += value
            previous = x1
            continue
        if small > size * .85 and abs(rise) < .1:
            tag = None
        elif small <= size * .85 and previous is not None and abs(rise) >= .12:
            tag = '^' if rise > 0 else '_'
            outer_base = baseline
        else:
            return None
        gap = 0 if previous is None else x0 - previous
        if gap > size:
            return None
        if shift and tag != shift:
            text += '}'
            checks += '}'
            marked += '</sup>' if shift == '^' else '</sub>'
        if tag and tag != shift:
            text += tag + '{'
            checks += tag + '{'
            marked += '<sup>' if tag == '^' else '<sub>'
        elif gap > size * .15:
            text += ' '
            checks += ' '
            marked += ' '
        if isinstance(value, Piece):
            if tag:
                return None
            text += value.latex
            checks += '1'  # the checks below see a read fraction as one plain character
        else:
            text += value
            checks += value
        marked += value
        shift, previous = tag, x1
    if inner:
        text += '}'
        checks += '}'
        marked += '</sup>' if inner == '^' else '</sub>'
    if shift:
        text += '}'
        checks += '}'
        marked += '</sup>' if shift == '^' else '</sub>'
    if covered is not None:
        text += '}'
        checks += ')'
        marked += ')'
    text_for_checks = checks
    plain = re.sub(r'[\^_{}]', '', text_for_checks)
    scripts_out = text_for_checks
    while True:  # innermost groups first, so a script inside a script goes too
        shorter = re.sub(r'[\^_]\{[^{}]*\}', ' ', scripts_out)
        if shorter == scripts_out:
            break
        scripts_out = shorter
    words_in = re.findall(r'[A-Za-z]{2,}', scripts_out)  # a raised letter is not part of a word
    if (len(plain) > (60 if words else 20) or plain.strip()[:1] in '+×÷*·=,' or plain.strip()[-1:] in '+-−×÷*·=(' or not SIDE.fullmatch(plain) or not any(c.isalnum() for c in plain)
            or not words and any(not re.fullmatch(r'd[rtxyz]', w) for w in words_in)):
        return None
    x0, x1 = min(c[0] for c in line), max(c[1] for c in line)
    if x0 < left - 2 or x1 > right + 2:
        return None
    return ''.join(LATEX.get(c, c) for c in text), x0, x1, base, size, marked


def fraction_chars(page):
    """Horizontal characters as (x0, x1, baseline, size, character, top, bottom), for the fraction readings."""
    chars = []
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            if abs(line['dir'][0] - 1) > .01 or abs(line['dir'][1]) > .01:
                continue
            chars += [(c['bbox'][0], c['bbox'][2], c['origin'][1], s['size'], large_operator(s['font'], c['c']), c['bbox'][1], c['bbox'][3])
                      for s in line['spans'] for c in s['chars'] if c['c'].strip()]
    return folded_operators(accented(chars))


def folded_operators(chars):
    """A sum or product sign with the limits printed under and over it, as one character of the line it stands in.

    It takes the baseline and size of the character just after it, and is left as it was when there is none,
    when a limit sits on two baselines, or when the limits are not centred on the sign.
    """
    result, gone = list(chars), set()
    for op in chars:
        if op[4] not in ('∑', '∏') or isinstance(op[4], Piece):
            continue
        size = op[3]
        def limit_run(rows):
            """The touching run of small characters over the sign's centre (a limit may be wider than the sign)."""
            rows = sorted(rows, key=lambda c: c[0])
            runs = []
            for c in rows:
                if runs and c[0] - runs[-1][-1][1] <= .6 * size:
                    runs[-1].append(c)
                else:
                    runs.append([c])
            middle = (op[0] + op[1]) / 2
            for run in runs:
                width = run[-1][1] - run[0][0]
                if run[0][0] < op[1] + .3 * size and run[-1][1] > op[0] - .3 * size and abs((run[0][0] + run[-1][1]) / 2 - middle) <= max(size, .15 * width):
                    return run
            return []
        wide = lambda c: op[0] - 1.5 * size <= (c[0] + c[1]) / 2 <= op[1] + 1.5 * size
        above = limit_run([c for c in chars if c is not op and c[3] <= .85 * size and wide(c) and c[2] <= op[5] + .3 * size and op[5] - c[2] < 1.5 * size])
        below = limit_run([c for c in chars if c is not op and c not in above and c[3] <= .85 * size and wide(c) and .15 * size <= c[2] - op[2] <= 2.4 * size])
        neighbours = [c for c in chars if c is not op and c not in below and c not in above and c[3] > .85 * size
                      and -2 <= c[0] - op[1] <= 2.5 * size and abs((c[5] + c[6]) / 2 - (op[5] + op[6]) / 2) <= .8 * size]
        if not neighbours or any(max(c[2] for c in group) - min(c[2] for c in group) > .35 * size for group in (below, above) if group):
            continue
        near = min(neighbours, key=lambda c: c[0])
        def written(group):
            text = ''
            for index, c in enumerate(group):
                if index and c[0] - group[index - 1][1] > .3 * c[3]:
                    text += ' '
                text += c[4]
            return text
        low, high = written(below), written(above)
        if (below or above) and not all(SIDE.fullmatch(c[4]) for c in below + above):
            continue
        marked = op[4] + (f'<sub>{low}</sub>' if low else '') + (f'<sup>{high}</sup>' if high else '')
        latex = ('\\sum' if op[4] == '∑' else '\\prod') + (f'_{{{low}}}' if low else '') + (f'^{{{high}}}' if high else '') + ' '
        group = [op, *below, *above]
        gone.update(id(c) for c in group)
        result.append((min(c[0] for c in group), max(c[1] for c in group), near[2], near[3], Piece(latex, marked), near[5], near[6]))
    return [c for c in result if id(c) not in gone]


def accented(chars):
    """Accent marks (a bar, hat or tilde TeX draws as a separate character over a letter) joined to the letter."""
    marks = [c for c in chars if c[4] in ACCENTS]
    if not marks:
        return chars
    gone, result = set(), []
    for mark in marks:
        bases = [c for c in chars if c[4].isalpha() and c[4] not in gone and abs(c[2] - mark[2]) < .2 * c[3]
                 and c[0] - 1 <= (mark[0] + mark[1]) / 2 <= c[1] + 1 and c is not mark]
        if len(bases) == 1 and mark[3] >= bases[0][3] * .85:
            gone.add(id(bases[0]))
            result.append((bases[0], mark))
    pairs = {id(b): m for b, m in result}
    marked = {id(m) for _, m in result}
    merged = []
    for c in chars:
        if id(c) in marked:
            continue
        if id(c) in pairs:
            m = pairs[id(c)]
            c = (min(c[0], m[0]), max(c[1], m[1]), c[2], c[3], unicodedata.normalize('NFC', c[4] + ACCENTS[m[4]]), min(c[5], m[5]), c[6])
        merged.append(c)
    return merged


def cell_fraction(chars, bars, box):
    """A table cell that holds one stacked fraction and nothing else, as "(top)/(bottom)"; otherwise None.

    The bar must lie wholly inside the cell, clear of its borders, and every character
    in the cell must belong to the line just above it or the line just below it.
    """
    inside = [b for b in bars if b[0] >= box.x0 + 1 and b[1] <= box.x1 - 1 and box.y0 + 1 < b[2] < box.y1 - 1
              and b[1] - b[0] >= 3]
    if len(inside) != 1:
        return None
    bar = inside[0]
    cell = [c for c in chars if box.contains(pdfengine.Point((c[0] + c[1]) / 2, (c[5] + c[6]) / 2))]
    top, bottom = fraction_side(cell, bar, True, bars=bars), fraction_side(cell, bar, False, bars=bars)
    if not top or not bottom:
        return None
    size, width, middle = max(top[4], bottom[4]), bar[1] - bar[0], (bar[0] + bar[1]) / 2
    if (min(top[4], bottom[4]) < size * .85
            or any(abs((side[1] + side[2]) / 2 - middle) > max(1.5, width * .15) for side in (top, bottom))
            or width - max(top[2] - top[1], bottom[2] - bottom[1]) > size * 2.1):
        return None
    plain = lambda text: sorted(re.sub(r'<[^>]*>|\s', '', unescape(text)))
    if plain(''.join(c[4] for c in cell)) != plain(top[5] + bottom[5]):
        return None
    return f'({top[5]})/({bottom[5]})'


RELATIONS = '=≈≤≥<>≠∝≡'


def related(chars, bar, size):
    """True when the nearest character level with the bar, on its left or its right, is a relation sign."""
    left, right, y = bar
    level = [c for c in chars if abs((c[5] + c[6]) / 2 - y) <= .5 * size]
    before = [c for c in level if c[1] <= left + .5 and left - c[1] <= 1.5 * size]
    after = [c for c in level if c[0] >= right - .5 and c[0] - right <= 1.5 * size]
    return (bool(before) and max(before, key=lambda c: c[1])[4] in RELATIONS
            or bool(after) and min(after, key=lambda c: c[0])[4] in RELATIONS)


def strict_fractions(page, checked=None, bars_too=False):
    """The (top, bottom) texts of stacked fractions that are beyond doubt, one per drawn bar.

    checked: the page's checked_tables, when the caller already has them.
    bars_too: return (bar, top, bottom) instead, the bar as (left, right, y).

    A wrong fraction is worse than a missing one, so anything that could be an
    underline, a table or column rule, a strikethrough, an overbar, a root sign,
    a sum line or part of a drawing is left alone.
    """
    bars = drawn_bars(page)
    candidates = [b for b in bars if 3 <= b[1] - b[0] <= min(200, page.rect.width * .4)
                  and page.rect.height * .06 < b[2] < page.rect.height * .94]
    if not candidates or len(bars) > 600:  # thousands of strokes are a drawing, and slow to search
        return []
    chars = fraction_chars(page)
    drawings = page.get_drawings()
    tables, result = None, []
    roots = [c for c in chars if c[4] == '√']
    vincula = {b for b in bars if any(abs(b[0] - c[1]) <= 3 and c[5] - 3 <= b[2] <= c[6] for c in roots)}  # the line over a radicand

    def judge(bar, chars, ignore=()):
        """(top, bottom) sides for a bar that passes every check, else None; bars in ignore are a known nested fraction."""
        nonlocal tables, checked
        bars_here = [o for o in bars if o not in ignore and o not in vincula]
        left, right, y = bar
        top, bottom = fraction_side(chars, bar, True, bars=bars), fraction_side(chars, bar, False, bars=bars)
        if not top or not bottom:
            # Words over words ("distance" over "time") are a fraction only when an equals or
            # other relation sign sits level with the bar right beside it.
            top, bottom = fraction_side(chars, bar, True, words=True, bars=bars), fraction_side(chars, bar, False, words=True, bars=bars)
            if not top or not bottom or not related(chars, bar, max(top[4], bottom[4])):
                return None
        size = max(top[4], bottom[4])
        width, middle = right - left, (left + right) / 2
        if (min(top[4], bottom[4]) < size * .85
                or any(abs((s[1] + s[2]) / 2 - middle) > max(1.5, width * .15) for s in (top, bottom))
                or width - max(top[2] - top[1], bottom[2] - bottom[1]) > size * 2.1):
            return None
        # Strikethrough or any glyph the bar runs through.
        if any(c[1] > left and c[0] < right and c[4] != '√' and c[2] - .55 * c[3] < y < c[2] - .1 * c[3] for c in chars):
            return None
        # A root sign beside the bar.
        # (a bar that starts under the sign's left edge, past the sign, is a fraction with a root in a side)
        if any(c[4] == '√' and -2.5 <= left - c[1] <= size * .5 and abs(c[2] - y) < size * 1.5 for c in chars):
            return None
        # Rules of the same extent nearby are ruled lines, not fraction bars.
        if any(o != bar and abs(o[0] - left) < 3 and abs(o[1] - right) < 3 and abs(o[2] - y) < size * 3
               for o in bars_here):
            return None
        # Anything else drawn close by: a nested fraction, grid, axis or diagram.
        area = pdfengine.Rect(left - 3, top[3] - size * .8, right + 3, bottom[3] + size * .3)
        others = [o for o in bars_here if o != bar and o[1] >= area.x0 and o[0] <= area.x1 and area.y0 <= o[2] <= area.y1]
        if others or any(i[0] != 'l' or abs(i[1].y - i[2].y) >= .5
                         for d in drawings
                         if d['rect'].x0 <= area.x1 and d['rect'].x1 >= area.x0
                         and d['rect'].y0 <= area.y1 and d['rect'].y1 >= area.y0
                         and not (d['rect'] + (-1, -1, 1, 1)).contains(area)
                         for i in d['items']
                         if not (i[0] == 're' and i[1].height <= 1.5)):
            return None
        # Text carrying on along either row means prose, a table row or a column. Bare
        # numbers are often accounts or tables, so their whole row is checked.
        numbers = not any(c.isalpha() for c in top[0] + bottom[0])
        reach = page.rect.width if numbers and max(len(top[0]), len(bottom[0])) > 2 else size * 2.5
        def beside(c):
            if left - 2 <= (c[0] + c[1]) / 2 <= right + 2:
                return False
            if max(left - c[1], c[0] - right) > reach:
                return False
            if not any(abs(c[2] - s[3]) < size * .2 for s in (top, bottom)):
                return False
            # A row of prose or a table is set in the fraction's own size; a base or exponent next to
            # a fraction in an exponent, or an exponent after a fraction, is a different size.
            # A label of another size set apart from the bar, as in a small summary box, is still beside it.
            if c[3] > 1.18 * size:
                return False
            if c[3] < .85 * size:
                if max(left - c[1], c[0] - right) <= size * .5:
                    return False
                # Small text beyond a full-size character (the base of a power) belongs to that expression.
                lo, hi = (c[1], left) if c[1] <= left else (right, c[0])
                if any(d[3] >= .85 * size and lo - 1 <= d[0] and d[1] <= hi + 1 and (d[1] <= left or d[0] >= right)
                       and abs(d[2] - c[2]) < size * 1.2 for d in chars):
                    return False
            # Text inside a tall bracket next to the fraction, such as a binomial, is part of that stack.
            if any(d[4] < ' ' and (c[1] - 1 <= d[0] and d[1] <= left + 2 or c[0] + 1 >= d[1] and d[0] >= right - 2)
                   for d in chars):
                return False
            return not any(o != bar and o[0] - 2 <= (c[0] + c[1]) / 2 <= o[1] + 2 and abs(o[2] - y) < size
                           for o in bars_here)
        if any(beside(c) for c in chars):
            return None
        # A further number stacked above or below is a column sum, not a fraction.
        stacked = False
        for side, sign in ((top, -1), (bottom, 1)):
            row = [c for c in chars if c[1] > left - size and c[0] < right + size
                   and size * .6 < (c[2] - side[3]) * sign <= size * 1.7 and c[3] >= size * .85]  # a raised power of the next formula is no column sum
            if row and any(c[4].isdigit() for c in row) and min(c[0] for c in row) >= left - size \
                    and max(c[1] for c in row) <= right + size:
                stacked = True
        if stacked:
            return None
        # Table detection is slow, so it runs only for a bar that passed everything else.
        if tables is None:
            try:
                tables = [pdfengine.Rect(t.bbox) for t in page.find_tables().tables]
            except Exception:
                raise LookupError
            if checked is None:
                checked = checked_tables(page)[0]
            tables += [pdfengine.Rect(t['bbox']) for t in checked]
        if any(t.contains(pdfengine.Point((left + right) / 2, y)) for t in tables):
            return None
        return top, bottom

    try:
        found = {}
        for bar in sorted(candidates, key=lambda b: (b[2], b[0])):
            sides = judge(bar, chars)
            if sides:
                found[bar] = sides
        # One level of nesting: a small fraction inside the top or bottom of a larger one. Each
        # is read with the other's bar set aside, then the small one stands in for its characters.
        inside_of = {}
        for outer in sorted(candidates, key=lambda b: (b[2], b[0])):
            if outer in found:
                continue
            nested = [b for b in candidates if b != outer and b not in found and b[1] - b[0] < outer[1] - outer[0]
                      and b[0] >= outer[0] - 2 and b[1] <= outer[1] + 2 and 0 < abs(b[2] - outer[2]) < 25]
            if not nested or len(nested) > 2:
                continue
            replaced, pieces = list(chars), []
            for small in nested:
                sides = judge(small, chars, {outer})
                if not sides:
                    break
                top, bottom = sides
                size = max(top[4], bottom[4])
                own = [c for c in replaced if small[0] - 1 <= (c[0] + c[1]) / 2 <= small[1] + 1
                       and top[3] - 1.2 * size <= c[2] <= bottom[3] + .5 * size]
                level = [c for c in replaced if c not in own and abs((c[5] + c[6]) / 2 - small[2]) < 1.2 * size
                         and max(c[0] - small[1], small[0] - c[1]) < 3 * size and c[3] >= size]
                # The small fraction sits on the line of its nearest neighbour ("+ 1").
                nearest = min(level, key=lambda c: max(c[0] - small[1], small[0] - c[1]), default=None)
                base = nearest[2] if nearest else small[2] + .3 * size
                height = nearest[3] if nearest else size
                piece = (small[0], small[1], base, height, Piece(f'\\frac{{{top[0]}}}{{{bottom[0]}}}', f'({top[5]})/({bottom[5]})'),
                         base - .7 * height, base + .2 * height)
                replaced = [c for c in replaced if c not in own] + [piece]
                pieces.append(small)
            else:
                sides = judge(outer, replaced, set(pieces))
                if sides:
                    found[outer] = sides
                    inside_of.update((small, outer) for small in pieces)
    except LookupError:
        return []
    for bar in sorted(found, key=lambda b: (b[2], b[0])):
        if bar in inside_of:
            continue
        top, bottom = found[bar]
        result.append((bar, top[5], bottom[5]) if bars_too else (top[5], bottom[5]))
    return result


def agreed_fractions(page, found, checked=None):
    """The fractions the strict reading finds, written as "(top)/(bottom)".

    found is the generous reading ("label (top)/(bottom)"). A wrong fraction is worse
    than a missing one, so only the strict reading, which rejects underlines, sums,
    rules, strikethrough, lost symbols and nested fractions, decides what is listed.
    The generous reading's text before the fraction is kept only when it is plain: no marks,
    and not ending in an operator, which would show that it belongs to something else.
    """
    squash = lambda text: re.sub(r'\W', '', unescape(re.sub(r'</?su[pb]>', '', text)))
    result, pool = [], list(found)
    for top, bottom in strict_fractions(page, checked):
        tail = squash(top) + squash(bottom)
        label = ''
        # the label comes from the same fraction: both parts, not just the last characters, must agree
        whole = lambda text: re.sub(r'\s|</?su[pb]>', '', unescape(text))
        for fraction in pool:
            if squash(fraction).endswith(tail) and whole(fraction).endswith(whole(f'({top})/({bottom})')):
                pool.remove(fraction)  # each generous fraction labels one strict fraction
                match = re.fullmatch(r'(?:(.*) )?\(.*\)/\(.*\)', fraction)
                head = (match.group(1) or '') if match else ''
                if re.search(r'\w', head) and not re.search(r'[<>]|= =|[+\-\u2212\u00b1\u00b7\u2264\u2265\u222a\u2229*/,]\s*$', head):
                    label = head + ' '
                break
        result.append(f'{label}({top})/({bottom})')
    return result


def stacked_fractions(page, checked=None):
    """Stacked fractions written as (top)/(bottom), the ones the strict reading finds."""
    return agreed_fractions(page, loose_fractions(page), checked)


OPERATORS = '∑∏∐∫∮⋃⋂⊎⋀⋁⊔⊙⊕⊗'
LIMIT_WORDS = ('lim', 'max', 'min', 'sup', 'inf', 'argmax', 'argmin')


def limit_rows(chars, used, op, size, below):
    """The one short line of small text centred just below (or above) a sign: its characters, or None."""
    box = op[0]
    # Character boxes of the large-symbol font are only roughly the glyph's size, so allow some slack.
    if below:
        near = [c for c in chars if c not in used and -.3 * size <= c[0].y0 - box.y1 <= 1.3 * size]
    else:
        near = [c for c in chars if c not in used and -.3 * size <= box.y0 - c[0].y1 <= .8 * size]
    near = [c for c in near if box.x0 - 1 <= (c[0].x0 + c[0].x1) / 2 <= box.x1 + 1 and c[2] <= size * .85]
    if not near:
        return None
    # The nearest baseline only, then the whole run of touching characters on it.
    near.sort(key=lambda c: abs(c[3] - (box.y1 if below else box.y0)))
    baseline = near[0][3]
    row = sorted((c for c in chars if c not in used and abs(c[3] - baseline) < .3 * near[0][2]), key=lambda c: c[0].x0)
    start = next(i for i, c in enumerate(row) if c in near)
    first = last = start
    while first > 0 and row[first][0].x0 - row[first - 1][0].x1 < .5 * size:
        first -= 1
    while last + 1 < len(row) and row[last + 1][0].x0 - row[last][0].x1 < .5 * size:
        last += 1
    run = row[first:last + 1]
    width = run[-1][0].x1 - run[0][0].x0
    if any(c[2] > size * .85 for c in run) or width > max(3 * box.width, box.width + 4 * size):
        return None
    if abs((run[0][0].x0 + run[-1][0].x1) / 2 - (box.x0 + box.x1) / 2) > max(2, .25 * max(width, box.width)):
        return None
    return run


def written(run, baseline=None, size=None):
    """Characters of one line as text, raised and lowered small runs marked; an overbar is a combining mark."""
    text, shift = '', None
    run = sorted(run, key=lambda c: c[0].x0)
    bars = [c for c in run if c[1] == '¯']
    for index, c in enumerate(run):
        if c[1] == '¯' and any(o is not c and o[1].isalnum() and o[0].x0 - 1 <= (c[0].x0 + c[0].x1) / 2 <= o[0].x1 + 1 for o in run):
            continue
        tag = None
        if baseline is not None and c[2] <= size * .85:
            rise = (baseline - c[3]) / size
            tag = 'sup' if rise >= .15 else 'sub' if rise <= -.1 else None
        if tag != shift:
            text += (f'</{shift}>' if shift else '') + (f'<{tag}>' if tag else '')
            shift = tag
        if index and run[index - 1][1] != '¯' and c[0].x0 - run[index - 1][0].x1 > (size or c[2]) * .2:
            text += ' '
        text += escape(c[1], quote=False)
        if c[1].isalnum() and any(b[0].x0 - 1 <= (c[0].x0 + c[0].x1) / 2 <= b[0].x1 + 1 for b in bars):
            text += '\u0304'
    return text + (f'</{shift}>' if shift else '')


def operator_limits(page, checked=None):
    """Sums, products, integrals and limits whose limits are printed below and above the sign.

    Returns lines such as "∑<sub>i=1</sub><sup>n</sup> x<sub>i</sub> = n x̄": the sign, its limits and
    the rest of its line, which stops at anything it cannot read (a fraction the strict reading does
    not list, a gap or another stacked sign). A limit must be one short line of smaller text centred
    on the sign; anything else leaves the sign as it was.
    """
    chars = []
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            if abs(line['dir'][0] - 1) > .01 or abs(line['dir'][1]) > .01:
                continue
            for span in line['spans']:
                for c in span.get('chars', []):
                    if c['c'].strip():
                        chars.append((pdfengine.Rect(c['bbox']), large_symbol(span['font'], c['c']), span['size'], c['origin'][1],
                                      large_symbol_font(span['font'])))
    signs = [c for c in chars if c[1] in OPERATORS]
    for w in page.get_text('words', sort=False):
        if w[4] in LIMIT_WORDS:
            inside = [c for c in chars if pdfengine.Rect(w[:4]).contains(centre(c[0]))]
            if inside and len(inside) == len(w[4]):
                signs.append((pdfengine.Rect(w[:4]), w[4], max(c[2] for c in inside), inside[0][3], False))
    if not signs:
        return []
    fractions = strict_fractions(page, checked, bars_too=True) if drawn_bars(page) else []
    bars = drawn_bars(page)
    result = []
    for op in sorted(signs, key=lambda o: (o[0].y0, o[0].x0)):
        size = op[2]
        own = [c for c in chars if op[0].contains(centre(c[0]))]
        lower = limit_rows(chars, own, op, size, below=True)
        if not lower:
            continue
        upper = limit_rows(chars, own + lower, op, size, below=False)
        used = own + lower + (upper or [])
        text = op[1] + f'<sub>{written(lower)}</sub>' + (f'<sup>{written(upper)}</sup>' if upper else '')
        # The rest of the line: characters level with the sign, to its right.
        # Small raised or lowered characters may reach further, as an exponent on a tall bracket does.
        top, bottom = op[0].y0 - .2 * size, op[0].y1 + .5 * size
        row = sorted((c for c in chars if c not in used and c[0].x0 >= op[0].x1 - 1
                      and (top - (.7 * size if c[2] <= size * .85 else 0) <= (c[0].y0 + c[0].y1) / 2 <= bottom
                           or c[4] and c[0].y1 >= top and c[0].y0 <= bottom)),  # a tall bracket
                     key=lambda c: c[0].x0)
        main = [c for c in row if c[2] > size * .85 and not c[4]]
        baseline = Counter(round(c[3], 1) for c in main).most_common(1)[0][0] if main else None
        body, previous, done = [], op[0].x1, set()
        for c in row:
            if c[0].x0 - previous > 1.2 * size:
                break
            middle = (c[0].x0 + c[0].x1) / 2
            bar = next((b for b in bars if b[0] - 1 <= middle <= b[1] + 1 and abs(b[2] - (c[0].y0 + c[0].y1) / 2) < 1.6 * size), None)
            if bar:
                fraction = next((f for f in fractions if f[0] == bar), None)
                if not fraction:
                    break
                if bar not in done:
                    done.add(bar)
                    body.append((pdfengine.Rect(bar[0], c[0].y0, bar[1], c[0].y1), f'({fraction[1]})/({fraction[2]})', size, baseline, False))
                previous = max(previous, bar[1])
                continue
            if c[1] in OPERATORS or any(c[0].intersects(o[0]) for o in signs if o is not op):
                break
            body.append(c)
            previous = c[0].x1
        if baseline is not None and body:
            # A fraction's text is already marked; keep it whole.
            pieces, plain = [], []
            for c in body:
                if c[1].startswith('(') and c[1].endswith(')') and '/(' in c[1]:
                    if plain:
                        pieces.append(written(plain, baseline, size))
                        plain = []
                    pieces.append(c[1])
                else:
                    plain.append(c)
            if plain:
                pieces.append(written(plain, baseline, size))
            text += ' ' + ''.join(pieces)
        result.append(text.strip())
    return result


BRACE_CODES = {0x08, 0x1a, 0x28, 0x38, 0x3a, 0x3c, 0x3e, 0x6e, 0x6f, 0xf8f1, 0xf8f2, 0xf8f3, 0xf8f4}  # a left curly brace of TeX's large-symbol font, whole or in pieces


CASE_TEXT = re.compile(SIDE.pattern[:-2] + r'<>≤≥≠≈∈∉⊂⊆±∞→,;:\[\]{}/]+')


def marked_run(chars, size, base):
    """Characters of one line as text, with raised and lowered small runs marked <sup> and <sub>; None when unsure."""
    text, shift, previous, after_piece = '', None, None, False
    for c in sorted(chars):
        value = c[4]
        if not isinstance(value, Piece) and not CASE_TEXT.fullmatch(value):
            return None
        rise = (base - c[2]) / size
        if c[3] > size * .85 and abs(rise) < .15:
            tag = None
        elif c[3] <= size * .85 and previous is not None and abs(rise) >= .12:
            tag = '^' if rise > 0 else '_'
        else:
            return None
        if shift and tag != shift:
            text += '</sup>' if shift == '^' else '</sub>'
        if tag and tag != shift:
            text += '<sup>' if tag == '^' else '<sub>'
        elif previous is not None and (c[0] - previous > .2 * size or after_piece):
            text += ' '
        text += value
        shift, previous, after_piece = tag, c[1], isinstance(value, Piece)
    if shift:
        text += '</sup>' if shift == '^' else '</sub>'
    return text


def case_layouts(page):
    """Piecewise definitions ("cases"): a large left brace with two or more rows to its right, as "lead { row ; row }".

    Columns inside a row (a value, then its condition) are separated by " | ". Anything that is not
    plainly rows of simple text beside one brace is left alone.
    """
    braces = []
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            if abs(line['dir'][0] - 1) > .01 or abs(line['dir'][1]) > .01:
                continue
            for span in line['spans']:
                if large_symbol_font(span['font']):
                    braces += [(c['bbox'][0], c['bbox'][2], c['origin'][1], span['size']) for c in span['chars'] if ord(c['c']) in BRACE_CODES]
    if not braces:
        return []
    # Pieces of one tall brace share a left edge and follow each other down the page.
    braces.sort(key=lambda b: (round(b[0]), b[2]))
    groups = []
    for b in braces:
        if groups and abs(groups[-1][-1][0] - b[0]) < 2 and 0 < b[2] - groups[-1][-1][2] < 2.5 * b[3]:
            groups[-1].append(b)
        else:
            groups.append([b])
    chars = [c for c in fraction_chars(page) if not (isinstance(c[4], str) and c[4] < ' ')]
    result = []
    for group in sorted(groups, key=lambda g: g[0][2]):
        size = group[0][3]
        x0, x1 = min(b[0] for b in group), max(b[1] for b in group)
        top = group[0][2] - .5 * size
        bottom = group[-1][2] + (3 if len(group) == 1 else 1.6) * size
        near = [c for c in chars if c[0] >= x1 - 1 and top <= c[2] <= bottom]
        if not near:
            continue
        first = min(c[0] for c in near)
        if first - x1 > 2.5 * size:
            continue
        body = near
        mains = sorted({round(c[2], 1) for c in body if c[3] > .85 * max(d[3] for d in body)})
        rows = []
        for y in mains:
            if rows and y - rows[-1][-1] < .6 * size:
                rows[-1].append(y)
            else:
                rows.append([y])
        bases = [sum(r) / len(r) for r in rows]
        if len(bases) < 2 or len(bases) > 8 or bases[0] - top < -.5 * size:
            continue
        if any(b2 - b1 > 2.6 * size for b1, b2 in zip(bases, bases[1:])):
            continue
        assigned = [[] for _ in bases]
        for c in body:
            k = min(range(len(bases)), key=lambda i: abs(bases[i] - c[2]))
            if abs(bases[k] - c[2]) > .7 * size:
                break
            assigned[k].append(c)
        else:
            lines = []
            for k, row in enumerate(assigned):
                row.sort()
                cells, current = [], [row[0]]
                for c in row[1:]:
                    if c[0] - current[-1][1] > .9 * size:
                        cells.append(current)
                        current = [c]
                    else:
                        current.append(c)
                cells.append(current)
                texts = [marked_run(cell, max(d[3] for d in cell), bases[k]) for cell in cells]
                if any(t is None for t in texts):
                    lines = None
                    break
                lines.append(' | '.join(texts))
            if not lines:
                continue
            middle = (bases[0] + bases[-1]) / 2
            lead = sorted((c for c in chars if c[1] <= x0 + 1 and abs(c[2] - middle) <= .8 * size and x0 - c[1] < 12 * size), key=lambda c: c[0])
            kept = []
            for c in reversed(lead):  # the run of characters touching the brace, read right to left
                if (kept and kept[-1][0] - c[1] > 1.8 * size) or (not kept and x0 - c[1] > 2.5 * size):
                    break
                kept.append(c)
            kept.reverse()
            head = marked_run(kept, size, middle) if kept else ''
            if head is None:
                head = ''
            result.append((head + ' ' if head else '') + '{ ' + ' ; '.join(lines) + ' }')
    return result


NUMBER_TAG = re.compile(r'\(\d{1,3}(?:\.\d{1,3})?[a-z]?\)')


def column_gutter(rows, width, size):
    """The x between two columns of running text, or None when the page does not plainly have two.

    rows: the page's characters grouped by height. A gutter is crossed by few rows, has wide text on both sides,
    and most rows to its right start at one left edge.
    """
    for x in range(int(.4 * width), int(.6 * width) + 1, 2):
        left = crossing = 0
        starts, widths = [], []
        for row in rows:
            if crosses_gutter(row, x, size):
                crossing += 1
                continue
            left += any(c[1] <= x for c in row)
            right = [c for c in row if c[0] >= x]
            if right:
                starts.append(min(c[0] for c in right))
                widths.append(max(c[1] for c in right) - starts[-1])
        if (left >= 5 and len(starts) >= 5 and crossing <= .15 * len(rows) and median(widths) > .2 * width
                and sum(abs(s - median(starts)) < 2 for s in starts) >= max(5, .5 * len(starts))):
            return x
    return None


def crosses_gutter(row, x, size):
    """True when a row of characters is printed across x, with no column-sized gap there."""
    left = [c[1] for c in row if c[1] <= x]
    right = [c[0] for c in row if c[0] >= x]
    return any(c[0] < x < c[1] for c in row) or bool(left and right and min(right) - max(left) < size)


def equation_lines(page, fractions=None):
    """Displayed equations read as whole lines: a number set at the right margin is put back at the end of its
    equation, and a line that starts with a relation sign ("= ...") is joined to the line above it.

    fractions: the strict reading's (bar, top, bottom) for the page, when the caller has it. A line is
    written only when all of it is simple text, a stacked fraction or a folded sum; otherwise it is left out.
    """
    chars = [c for c in fraction_chars(page) if not (isinstance(c[4], str) and c[4] < ' ')]
    if not chars:
        return []
    # Cheap look first: only a page with a lone number such as (3) or a line opening with a relation sign can change.
    text_lines = [line.strip() for line in page.get_text().split('\n')]
    if not any(NUMBER_TAG.fullmatch(line) or line[:1] in tuple(RELATIONS) for line in text_lines) \
            and not any(NUMBER_TAG.search(line) and any(r in line for r in RELATIONS) for line in text_lines):
        return []
    if fractions is None:
        fractions = strict_fractions(page, bars_too=True)
    size = median(c[3] for c in chars)
    # The characters of a fraction's two sides are replaced by the fraction itself.
    spans = [bar for bar, _, _ in fractions]
    kept = [c for c in chars if not any(b[0] - 1 <= (c[0] + c[1]) / 2 <= b[1] + 1 and abs(c[2] - b[2]) < 2.2 * size for b in spans)]
    for bar, top, bottom in fractions:
        kept.append((bar[0], bar[1], bar[2] + .25 * size, size, Piece('', f'({top})/({bottom})'), bar[2] - .75 * size, bar[2] + size))
    rows = []
    for c in sorted((c for c in kept if c[3] > .85 * size), key=lambda c: c[2]):
        if rows and abs(c[2] - rows[-1][-1][2]) < .35 * size:
            rows[-1].append(c)
        else:
            rows.append([c])
    # On a two-column page each column is read by itself, so that prose beside an equation is not glued to it.
    width = page.rect.width
    gutter = column_gutter(rows, width, size)
    columns = {None: (0, width)} if gutter is None else {0: (0, gutter), 1: (gutter, width), None: (0, width)}
    lines = {column: [] for column in columns}
    for row in rows:
        if gutter is None or crosses_gutter(row, gutter, size):
            parts = [(None, row)]
        else:
            parts = [(0, [c for c in row if c[1] <= gutter]), (1, [c for c in row if c[0] >= gutter])]
        for column, part in parts:
            if not part:
                continue
            base = sum(c[2] for c in part) / len(part)
            near = sorted((c for c in kept if c[3] <= .85 * size and abs(c[2] - base) <= .75 * size), key=lambda c: c[0])
            small = [c for c in near if any(-.5 * size <= c[0] - m[1] <= .3 * size for m in part if abs(m[2] - base) <= .35 * size)]
            rest = []  # the rest of a script, such as the 1 of "t+1", follows the script's own characters
            for c in near:
                if c not in small and any(-.3 * size <= c[0] - s[1] <= .3 * size and abs(c[2] - s[2]) < .2 * size
                                          for s in small + rest):
                    rest.append(c)
            # a long superscript over a long subscript cannot be told apart by place along the line: leave those
            if not any(a[0] < b[1] - .5 and b[0] < a[1] - .5 and abs(a[2] - b[2]) >= .2 * size for a in rest for b in small + rest):
                small += rest
            lines[column].append((base, sorted(part + small)))
    # a bar on a line's axis that was not read as a fraction: the line written without it would have lost a part
    unread = [b for b in drawn_bars(page) if b[1] - b[0] <= width * .5
              and not any(abs(b[2] - s[2]) < 1 and s[0] - 1 <= b[0] and b[1] <= s[1] + 1 for s in spans)]
    result = []
    for column, (left, right) in columns.items():
        whole = [(base, members) for base, members in lines[column]
                 if not any(left <= b[0] and b[1] <= right and b[1] > members[0][0] and abs(b[2] - (base - .25 * size)) < .4 * size
                            for b in unread)]
        joined_equations(whole, left, right, size, result)
    return result


def joined_equations(lines, left, right, size, result):
    """Add to result the numbered and split equations of one column's (baseline, characters) lines."""
    read = []
    for base, members in lines:
        number = []
        for c in reversed(members):
            number.insert(0, c)
            if c[4] == '(':
                break
            if len(number) > 7 or isinstance(c[4], Piece) or not re.fullmatch(r'[\d.a-z)]', c[4]):
                number = []
                break
        else:
            number = []
        word = ''.join(c[4] for c in number)
        body = members
        tag = None
        if number and NUMBER_TAG.fullmatch(word) and number[0][0] >= left + .55 * (right - left) and len(members) > len(number) \
                and number[0][0] - members[-len(number) - 1][1] >= 2.5 * size:
            body, tag = members[:-len(number)], word
        if not body:
            read.append((base, None, None, False))
            continue
        first = body[0][4]
        relation_first = first in tuple(RELATIONS) and not isinstance(first, Piece)
        has_relation = any(c[4] in tuple(RELATIONS) for c in body if not isinstance(c[4], Piece))
        text = marked_run(body, size, base) if (tag or relation_first) and has_relation else None
        read.append((base, text, tag, relation_first))
    for index, (base, text, tag, relation_first) in enumerate(read):
        if text is None:
            continue
        # A line that opens with a relation sign goes after the line above it (and that line's own join).
        k, joined = index, text
        while relation_first and k > 0 and lines[k][0] - lines[k - 1][0] <= 2.8 * size:
            above = read[k - 1]
            if above[1] is not None:
                joined = above[1] + ' ' + joined
                relation_first = above[3]
                k -= 1
                continue
            previous = marked_run(lines[k - 1][1], size, lines[k - 1][0])
            if previous is not None and not re.search(r'\d{1,3}\)$', previous):
                joined = previous + ' ' + joined
                k -= 1
            break
        if tag:
            joined += '  ' + tag
        if joined not in result and (tag or k != index):
            result.append(joined)


def join_operators(content, operators):
    """Put a sign written with its limits in place of its scattered lines, where that is certain.

    The sign, each limit and (if present) the rest of its line must each be a whole line of
    their own, all within four neighbouring lines, found in one place only.
    """
    for line in operators:
        plain = unescape(re.sub(r'</?su[pb]>', '', line)).replace('\u0304', '')
        match = re.fullmatch(r'(\S+?)<sub>(.*?)</sub>(?:<sup>(.*?)</sup>)?(?: (.*))?', line)
        if not match:
            continue
        sign, below, above, rest = match.groups()
        squash = lambda text: re.sub(r'\s|\u0304|¯', '', unescape(re.sub(r'</?su[pb]>', '', text or '')))
        wanted = sorted(squash(part) for part in (sign, below, above) if part)
        lines = content.split('\n')
        filled = [i for i, text in enumerate(lines) if text.strip()]
        windows = []
        for k in range(len(filled)):
            for size in (len(wanted), len(wanted) + 1):
                window = filled[k:k + size]
                if len(window) < size or window[-1] - window[0] > 6:
                    continue
                parts = [squash(lines[i]) for i in window]
                extra = list(parts)
                if any(part not in extra or extra.remove(part) for part in wanted):
                    continue
                if not extra or (rest and extra == [squash(rest)]):
                    windows.append((window, bool(extra)))
        whole = [w for w, has_rest in windows if has_rest] or [w for w, _ in windows]
        if len(whole) == 1:
            window = whole[0]
            head = sign + f'<sub>{below}</sub>' + (f'<sup>{above}</sup>' if above else '')
            with_rest = rest and any(squash(lines[i]) == squash(rest) for i in window)
            lines[window[0]:window[-1] + 1] = [unescape(line if with_rest else head)]
            content = '\n'.join(lines)
    return content


def prose_columns(page):
    """Runs of lines holding two separate pieces of prose side by side: [(left lines, right lines)].

    Both sides need several words and fixed left edges for at least three lines,
    with nothing drawn around them, so short table cells do not qualify.
    """
    found = page.get_text('words')
    drawn = [d['rect'] for d in page.get_drawings() if max(d['rect'].width, d['rect'].height) > 20
             and abs(d['rect']) < .9 * abs(page.rect)]
    runs, run = [], []

    def close():
        if len(run) >= 3 and all(sum(len(row[side]) for row in run) >= 4 * len(run) for side in (0, 1)):
            box = pdfengine.Rect(min(w[0] for row in run for w in row[0]), min(w[1] for row in run for w in row[0]),
                               max(w[2] for row in run for w in row[1]), max(w[3] for row in run for w in row[1]))
            if not any(box.intersects(rect + (-1, -1, 1, 1)) for rect in drawn):
                runs.append(tuple([' '.join(w[4] for w in row[side]) for row in run] for side in (0, 1)))
        run.clear()

    for row in visual_rows(found):
        parts = [[row[0]]]
        for word in row[1:]:
            previous = parts[-1][-1]
            if word[0] - previous[2] > 1.8 * (word[3] - word[1]):
                parts.append([])
            parts[-1].append(word)
        if len(parts) != 2:
            close()
            continue
        if run and (abs(parts[0][0][0] - run[-1][0][0][0]) > 3 or abs(parts[1][0][0] - run[-1][1][0][0]) > 3
                    or parts[0][0][1] - run[-1][0][0][3] > 1.5 * (parts[0][0][3] - parts[0][0][1])):
            close()
        run.append(parts)
    close()
    return runs


def wrapped_item_labels(content, page):
    """A row label that wraps (a long item name, then its last word indented on the next printed line) is written by the
    first extractor as a loose line under its table row. Put it back in the row's label cell. Only a line that starts
    a little right of the label above, has no figures, and sits under a row that has them is taken."""
    words = [w for w in page_words(page) if w[4].strip()]
    rows = visual_rows(words)
    figure = lambda w: bool(re.fullmatch(r'[\[(–-]?\d[\d,.]*\]?', w[4]))
    moves = []
    for above, row in zip(rows, rows[1:]):
        if len(above) < 4 or sum(map(figure, above[1:])) < 2 or not re.fullmatch(r'\d{1,4}', above[0][4]):
            continue
        label = above[1]
        height = above[0][3] - above[0][1]
        if any(figure(w) for w in row) or row[0][1] - above[0][3] > .9 * height or not 3 <= row[0][0] - label[0] <= 14:
            continue
        if any(abs(w[0] - label[0]) < 3 and w[1] < row[0][3] and w[3] > row[0][1] and w not in above and w not in row for w in words):
            continue
        used = [w for w in above[1:] if not figure(w)]
        if not used:
            continue
        moves.append((above[0][4], used[-1][4], ' '.join(w[4] for w in row)))
    lines = content.split('\n')
    for number, last, tail in moves:
        at = next((i for i, line in enumerate(lines) if re.match(r'\|\s*' + re.escape(number) + r'\s*\|', line) and last in line), None)
        loose = next((i for i in range(at + 1, min(at + 4, len(lines))) if lines[i].strip() == tail), None) if at is not None else None
        if loose is None:
            continue
        joined = last[:-1] + tail if last.endswith('-') and last[-2:-1].isalpha() and ' ' not in tail else last + ' ' + tail
        lines[at] = lines[at].replace(last, joined, 1)
        del lines[loose]
    return '\n'.join(lines)


FUNCTION_WORDS = frozenset('a an and are as at be been by for from in is it its of on or shall such that the this to was were which with'.split())


def justified_prose(rows):
    """True when the filled cells of a table's rows read as running text: many cells to a row, each a word or two,
    hardly a bare figure among them, and the small words of English sentences all through."""
    cells = [c for row in rows for c in row]
    if len(rows) < 2 or len(cells) < 4 * len(rows):
        return False
    words = [w for c in cells for w in c.split()]
    bare = sum(bool(re.fullmatch(r'[$(]?[-+\u2013\u2212]?[\d,.]+[%)]?', c)) for c in cells)
    small = sum(w.strip('.,;:()\u2018\u2019\u201c\u201d').lower() in FUNCTION_WORDS for w in words)
    return (sorted(len(c.split()) for c in cells)[len(cells) // 2] <= 2 and bare <= .15 * len(cells)
            and small >= .18 * len(words))


def tidy_tables(content, page, tables):
    """Repair three table mistakes in the first extractor's Markdown, moving words but never changing them.

    A lone sentence boxed as a table; prose columns set side by side as a table;
    and other rows run on under a table that the grid check ended earlier.
    """
    squash = lambda text: ' '.join(text.replace('\\|', '|').split())
    columns = prose_columns(page)
    ends = [[squash(c) for c in (t['rows'] or [t['header']])[-1] if squash(c)] for t in tables]
    out, block = [], []

    def cells(line):
        return [squash(c) for c in re.split(r'(?<!\\)\|', line.strip().strip('|'))]

    def rule(line):
        return bool(re.fullmatch(r'\|(\s*:?-+:?\s*\|)+', line.strip()))

    def flush():
        if not block:
            return
        rows = [(line, [c for c in cells(line) if c]) for line in block if not rule(line)]
        separator = next((line for line in block if rule(line)), None)
        filled = [c for _, found in rows for c in found]
        if separator and len(filled) == 1 and filled[0].endswith(('.', '?', '!')):
            out.append(filled[0])
            block.clear()
            return
        moved = []
        for left, right in columns:
            pairs = [[squash(a), squash(b)] for a, b in zip(left, right)]
            for start in range(len(rows) - len(pairs) + 1):
                if [found for _, found in rows[start:start + len(pairs)]] == pairs:
                    del rows[start:start + len(pairs)]
                    moved.append((left, right))
                    break
        pieces = [[]]
        for index, (line, found) in enumerate(rows):
            pieces[-1].append(line)
            if found in ends and index + 1 < len(rows):
                pieces.append([])
        if separator and (moved or len(pieces) > 1):
            for number, piece in enumerate(p for p in pieces if p):
                out.extend(([''] if number else []) + [piece[0], separator, *piece[1:]])
        else:
            out.extend(block)
        for left, right in moved:
            out.extend(['', '[Side-by-side text, read one column at a time; if this was a table, check the page]',
                        *left, '', *right])
        block.clear()

    for line in content.split('\n'):
        if line.strip().startswith('|'):
            block.append(line)
        else:
            flush()
            out.append(line)
    flush()
    return '\n'.join(out)


def tolerant_columns(group, gutter=10):
    """Two columns of prose that a few boxes cross: (left, right, crossing boxes), or None.

    The usual cut needs a gutter that nothing crosses, which one page number, figure label or wide caption spoils.
    Here a few crossing boxes are allowed when many boxes lie entirely on each side, the boxes on each side are
    wide (running text, not table cells) and the gutter between them is at least `gutter` wide.
    """
    if len(group) < 12:
        return None
    low, high = min(b[0] for b in group), max(b[2] for b in group)
    span = high - low
    if span < 200:
        return None
    best, half = None, gutter / 2
    step = 2 if gutter >= 10 else 1  # a narrow gutter may leave room for only one of the places tried
    starts, ends = sorted(b[0] for b in group), sorted(b[2] for b in group)
    for x in range(int(low + .3 * span), int(low + .7 * span) + 1, step):
        # counted from the sorted edges first: most places are crossed too often to be worth listing the boxes
        count = len(group) - bisect_right(ends, x - half) - (len(group) - bisect_left(starts, x + half))
        if count > max(2, .1 * len(group)) or (best and count > best[0]):
            continue
        crossing = [b for b in group if b[0] < x + half and b[2] > x - half]
        if len(crossing) > max(2, .1 * len(group)):
            continue
        left = [b for b in group if b[2] <= x - half]
        right = [b for b in group if b[0] >= x + half]
        if len(left) < 5 or len(right) < 5:
            continue
        if any(sorted(b[2] - b[0] for b in side)[len(side) // 2] < .2 * span for side in (left, right)):
            continue
        # the boxes not crossing must leave a gap at this x in both directions (no box edge within the gutter)
        if best is None or len(crossing) < best[0]:
            best = (len(crossing), [x], left, right, crossing)
        elif len(crossing) == best[0] and x - best[1][-1] <= step:
            best[1].append(x)
    if best is None:
        return None
    _, xs, left, right, crossing = best
    # a box that only pokes into the gutter (a justified line a point longer than the rest) belongs to its column,
    # not to the lines that span both: as a spanning line it would cut both columns into strips
    x = xs[len(xs) // 2]
    spanning = []
    for b in crossing:
        (left if b[2] <= x + 2 else right if b[0] >= x - 2 else spanning).append(b)
    return left, right, spanning


def line_boxes(lines):
    """One box, with its key, for each of {key: words}."""
    return [(min(w[0] for w in line), min(w[1] for w in line), max(w[2] for w in line), max(w[3] for w in line), key)
            for key, line in lines.items()]


def set_in_three_columns(page):
    lines = {}
    for w in page_words(page):
        lines.setdefault(w[5:7], []).append(w)
    return bool(three_columns(line_boxes(lines)))


def column_pairs(words):
    """Pairs of lines that follow one another on a page of three columns: down each column, and from the foot of
    one to the head of the next. Empty for any other page."""
    lines = {}
    for w in words:
        lines.setdefault(w[5:7], []).append(w)
    lines = at_column_gutters(lines)
    thirds = three_columns(line_boxes(lines))
    if not thirds:
        return []
    pairs, ends = [], []
    for part in thirds[0]:
        wide = sorted(b[2] - b[0] for b in part)[len(part) // 2] * .6
        part = sorted(part, key=lambda b: b[1])
        text = [' '.join(w[4] for w in sorted(lines[b[4]], key=lambda w: w[0])) for b in part]
        full = [i for i, b in enumerate(part) if b[2] - b[0] >= wide]
        pairs += [(text[i], text[i + 1]) for i in full
                  if i + 1 in full and part[i + 1][1] - part[i][3] < part[i][3] - part[i][1]]
        ends.append((text[full[0]], text[full[-1]]))
    return pairs + [(foot, head) for (_, foot), (head, _) in zip(ends, ends[1:])]


def at_column_gutters(lines):
    """{key: words} for a page of three columns, with each line cut where it runs on over a gutter.

    A narrow gutter lets the PDF put the words of two columns in one line, which would then pass for a full-width
    line and end all three columns there. It is cut where a word starts at a left edge of the next column that
    several other lines share; a heading set across the columns has no word there.
    """
    thirds = three_columns(line_boxes(lines))
    if not thirds:
        return lines
    edges = []  # the left edges of the second and of the third column
    for part in thirds[0][1:]:
        starts = Counter(round(b[0]) for b in part)
        edges.append([x for x, n in starts.items() if n >= 5])
    out = {}
    for key, line in lines.items():
        piece, last = 0, None
        for w in sorted(line, key=lambda w: w[0]):
            if last and w[0] - last[2] >= 2 and any(last[2] < min(column) <= w[0] + 1 and any(abs(w[0] - x) <= 1 for x in column)
                                                   for column in edges if column):
                piece += 1
            out.setdefault(key if not piece else (key, piece), []).append(w)
            last = w
    return out


def three_columns(group):
    """Three columns of running text parted by narrow gutters: (the columns, the boxes across them), or None.

    A gazette sets its gutters under the 10 points the usual cut asks for. Three wide columns with many lines each,
    and hardly a line across them, are read one after the other. A page with lists of names or only part filled has
    too few long lines for that, and is known by its grid instead (see grid_cuts).
    """
    if len(group) < 30:
        return None
    low, high = min(b[0] for b in group), max(b[2] for b in group)
    span = high - low
    if span < 300:
        return None
    cuts = []
    for share in (1 / 3, 2 / 3):
        crossed, x = min((sum(b[0] < x - 1 and b[2] > x + 1 for b in group), x)
                         for x in range(int(low + (share - .07) * span), int(low + (share + .07) * span) + 1))
        if crossed > max(3, .06 * len(group)):
            break
        cuts.append(x)
    if len(cuts) == 2 and len(group) >= 45:
        parts, spanning = split_at(group, cuts)
        # each column holds running text: a list of names may make most lines of one column short, but not all of them
        if all(sum(b[2] - b[0] >= .2 * span for b in part) >= 15 for part in parts):
            return parts, spanning
    cuts = grid_cuts(group)
    return split_at(group, cuts) if cuts else None


def split_at(group, cuts):
    """(the boxes of each column between the cuts, the boxes across a cut)."""
    parts, spanning = [[] for _ in range(len(cuts) + 1)], []
    for b in group:
        if any(b[0] < x - 1 and b[2] > x + 1 for x in cuts):
            spanning.append(b)
        else:
            parts[sum((b[0] + b[2]) / 2 > x for x in cuts)].append(b)
    return parts, spanning


def grid_cuts(group):
    """The two gutters of a page set on a grid of three equal columns, or None.

    Each column starts at a left edge that several lines share, the three edges are evenly spaced, and some lines
    fill a column from edge to edge, as justified prose does and the cells of a table seldom do. A masthead or a
    table across the page may cross the gutters, but only so many lines.
    """
    upright = [b for b in group if not (b[3] - b[1] > 50 and b[3] - b[1] > 3 * (b[2] - b[0]))]  # no sideways stamp
    if len(upright) < 30:
        return None
    starts = Counter(round(b[0]) for b in upright)
    low, high = min(x for x, n in starts.items() if n >= 4) if max(starts.values()) >= 4 else 0, max(b[2] for b in upright)
    width = (high - low) / 3
    if not low or width < 100:
        return None
    edges = [low]
    for i in (1, 2):
        near = [x for x, n in starts.items() if n >= 4 and abs(x - low - i * width) <= .06 * width]
        if not near:
            return None
        edges.append(min(near))  # the margin, not the indent that more lines may start at
    if abs(edges[2] - 2 * edges[1] + edges[0]) > 2:
        return None
    cuts = [x - 2.5 for x in edges[1:]]
    parts, spanning = split_at(upright, cuts)
    measure = edges[1] - edges[0]
    full = sum(.75 * measure <= b[2] - b[0] <= measure for part in parts for b in part)
    # a page that is all lists of names has next to no full lines, but very many that start exactly on the grid
    listed = all(sum(abs(b[0] - x) <= 1 for b in part) >= 40 for x, part in zip(edges, parts))
    if full < (1 if listed else 6) or len(spanning) > .2 * len(upright) or any(len(part) < 6 for part in parts):
        return None
    return cuts


def reading_order(boxes, gutter=10):
    """boxes: [(x0, y0, x1, y1, item)]. Return (items in reading order, whether columns were found).

    `gutter` is the least width that parts two columns."""
    columns = False

    def gaps(group, low, high, minimum):
        spans = sorted((b[low], b[high]) for b in group)
        end, found = spans[0][1], []
        for start, stop in spans[1:]:
            if start - end >= minimum:
                found.append((end + start) / 2)
            end = max(end, stop)
        return found

    def shared_rows(group, cuts):
        """Whether anything stands beside anything across the gutters: columns share heights, while lines that
        merely alternate between the left and the middle (text and centred equations) are one column."""
        parts = [[] for _ in range(len(cuts) + 1)]
        for box in group:
            parts[sum(box[0] > c for c in cuts)].append(box)
        return any(min(a[3], b[3]) > max(a[1], b[1]) for i, part in enumerate(parts) for other in parts[i + 1:]
                   for a in part for b in other)

    def order(group):
        nonlocal columns
        if len(group) < 2:
            return group
        cuts = gaps(group, 0, 2, gutter)
        if cuts and shared_rows(group, cuts):  # a clear gutter: finish one column before the next
            parts = [[] for _ in range(len(cuts) + 1)]
            for box in group:
                parts[sum(box[0] > c for c in cuts)].append(box)
            # Single short lines side by side are a row, not columns.
            if any(len(p) > 1 or p[0][3] - p[0][1] > 30 for p in parts):
                columns = True
            return [b for part in parts for b in order(part)]
        thirds = three_columns(group)
        if thirds:
            columns = True
            parts, spanning = thirds
            ordered, midpoints = [], sorted((b[1] + b[3]) / 2 for b in spanning)
            for i in range(len(spanning) + 1):
                for part in parts:
                    ordered += order([b for b in part if sum((b[1] + b[3]) / 2 > m for m in midpoints) == i])
                if i < len(spanning):
                    ordered.append(sorted(spanning, key=lambda b: (b[1] + b[3]) / 2)[i])
            return ordered
        split = tolerant_columns(group, gutter)
        if split:  # a gutter that a page number, a figure label or a caption crosses
            columns = True
            left, right, spanning = split
            ordered, midpoints = [], sorted((b[1] + b[3]) / 2 for b in spanning)
            for i in range(len(spanning) + 1):
                for side in (left, right):
                    ordered += order([b for b in side if sum((b[1] + b[3]) / 2 > m for m in midpoints) == i])
                if i < len(spanning):
                    ordered.append(sorted(spanning, key=lambda b: (b[1] + b[3]) / 2)[i])
            return ordered
        cuts = gaps(group, 1, 3, 1)
        if cuts:  # peel off the top band (such as a title), then look for columns again
            bands = [[b for b in group if (cuts[i - 1] if i else -1e9) <= b[1] < (cuts[i] if i < len(cuts) else 1e9)]
                     for i in range(len(cuts) + 1)]
            bands = [band for band in bands if band]
            top, used = bands[0], 1
            if gaps(top, 0, 2, 10):
                # Lines of one column section are separate bands; keep the whole section together so its
                # columns are read one after the other and not line by line across.
                while used < len(bands) and gaps([b for band in bands[:used + 1] for b in band], 0, 2, 10):
                    used += 1
                top = [b for band in bands[:used] for b in band]
                if not shared_rows(top, gaps(top, 0, 2, 10)):
                    top, used = bands[0], 1
            rest = [b for band in bands[used:] for b in band]
            return (order(top) if gaps(top, 0, 2, 10) else order_band(top)) + order(rest)
        return order_band(group)

    def order_band(group):
        return sorted(group, key=lambda b: (round(b[1] / 6), b[0]))

    return [b[4] for b in order(list(boxes))], columns


KEEP_HYPHEN = {'self', 'non', 'semi', 'anti', 'multi', 'co', 'ex', 'pre', 'post', 'well', 'half', 'cross', 'all', 'high', 'low',
               'long', 'short', 'large', 'small', 'real', 'time', 'data', 'single', 'double', 'open', 'closed', 'first', 'second',
               'third', 'least', 'two', 'three', 'four', 'five', 'one'}
# Second halves that nearly always close a compound ("decision-" / "making"), so its hyphen is kept too.
KEEP_AFTER_HYPHEN = {'based', 'making', 'driven', 'specific', 'dependent', 'independent', 'oriented', 'aware', 'free', 'related'}


# Prefixes that make one word with the second half, so "in-" / "dependent" is "independent", not a compound.
PLAIN_PREFIXES = {'cor', 'ac', 'ap', 'in', 'un', 'im', 'il', 'ir', 'dis', 'mis', 're', 'de', 'over', 'under', 'inter', 'sub', 'super', 'trans'}


def join_hyphenated(text):
    """Join a word the page broke at the end of a line ("consoli-" / "dation") back into one word.

    Only a lowercase continuation after letters and a hyphen is joined. A hyphen that belongs to a compound
    ("self-" / "contained", "state-" / "of-the-art") is kept, and table rows, headings and list items are left alone.
    """
    out = []
    for line in text.split('\n'):
        at = len(out) - 2 if len(out) > 1 and not out[-1].strip() else len(out) - 1  # a blank line may separate them
        gap = at != len(out) - 1
        same_column = not gap or len(out[at]) - len(out[at].lstrip()) == len(line) - len(line.lstrip())
        if at >= 0 and same_column and line[:1].islower() and out[at][-1:] == '-' and not out[at].lstrip().startswith(('|', '#', '-', '*', '>', '<')):
            tail = re.search(r'([A-Za-z]{2,})-$', out[at])
            word = line.split(' ', 1)[0]
            core = re.match(r'[a-z]+', word)  # a lowercase first letter may be a Greek or accented one: no core, no join
            core = core.group() if core else None
            if core and tail and tail.group(1).casefold() not in KEEP_HYPHEN and '-' not in word and re.fullmatch(r'[a-z][A-Za-z0-9]*(?:=\S*|[.,;:)!?]*)', word) \
                    and (tail.group(1).casefold() in PLAIN_PREFIXES or core not in KEEP_AFTER_HYPHEN):
                out[at] = out[at][:-1] + line
                del out[at + 1:]
                continue
        out.append(line)
    return '\n'.join(out)


def clean(text):
    return '\n'.join(' '.join(line.split()) for line in JUNK.sub('', text).split('\n') if line.strip())


def words(text):
    return Counter(re.findall(r'\w+', JUNK.sub('', text).casefold()))


def centre(box):
    return pdfengine.Point((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def placed_words(page):
    """Each word with its place in the drawing order, to tell which shapes lie above or below it."""
    spans = sorted(((pdfengine.Rect(s['bbox']), s['seqno']) for s in page.get_texttrace()), key=lambda span: span[0].y0)
    tops = [rect.y0 for rect, _ in spans]
    tallest = max((rect.y1 - rect.y0 for rect, _ in spans), default=0)
    placed = []
    for w in page.get_text('words', sort=False):
        point = centre(w)
        # only a span that starts at most the tallest span's height above the point can hold it
        near = spans[bisect_left(tops, point.y - tallest - 1):bisect_right(tops, point.y + 1)]
        placed.append((w, max((n for rect, n in near if rect.contains(point)), default=None)))
    return placed


def opaque(drawing):
    """A fill that hides what is under it; faint highlights behind text do not."""
    opacity = drawing.get('fill_opacity')
    return drawing.get('fill') is not None and (opacity is None or opacity > .9)


def number_stack(words):
    """A cell that is mostly lines of bare numbers is several rows run together."""
    lines = {}
    for w in words:
        lines.setdefault((w[5], w[6]), []).append(w[4])
    numbers = sum(all(re.fullmatch(r'[-+(]?[\d.,%]+\)?', t) for t in line) for line in lines.values())
    return numbers >= 3 and numbers * 2 >= len(lines)  # step numbers beside sentences do not count


def cell_grids(page, drawings, placed):
    """Tables drawn as a grid of cell boxes: rows of touching boxes that share column edges."""
    area = abs(page.rect)
    bands, fills = {}, {}
    for d in drawings:
        r = d['rect']
        if r.width > 25 and r.height > 12 and abs(r & page.rect) < .5 * area and [i[0] for i in d['items']] == ['re']:
            key = (round(r.x0), round(r.y0), round(r.x1), round(r.y1))
            bands.setdefault((key[1], key[3]), {}).setdefault((key[0], key[2]), d.get('seqno', 0))
            if opaque(d):
                fills.setdefault(key, d.get('seqno', 0))
    grids = []
    for (top, bottom), found in sorted(bands.items()):
        cells = sorted(found)
        touching = len(cells) >= 2 and all(abs(a[1] - b[0]) <= 3 for a, b in zip(cells, cells[1:]))
        if not touching:
            continue
        edges = [c[0] for c in cells] + [cells[-1][1]]
        # Any earlier grid may continue here; a table nested inside a row does not end the outer one.
        for grid in grids:
            if abs(grid['bottom'] - top) <= 3 and len(edges) == len(grid['edges']) and all(
                    abs(a - b) <= 3 for a, b in zip(edges, grid['edges'])):
                grid['rows'].append((top, bottom))
                grid['bottom'] = bottom
                grid['first'] = min(grid['first'], *found.values())
                break
        else:
            grids.append({'edges': edges, 'rows': [(top, bottom)], 'bottom': bottom, 'first': min(found.values())})
    tables, fractions_here = [], None
    for grid in grids:
        if len(grid['rows']) < 2:
            continue
        bbox = pdfengine.Rect(grid['edges'][0], grid['rows'][0][0], grid['edges'][-1], grid['bottom'])
        boxes = [[pdfengine.Rect(left, top, right, bottom) for left, right in zip(grid['edges'], grid['edges'][1:])]
                 for top, bottom in grid['rows']]
        # A filled shape lying over the table and across its cells is a pop-up, not part of it.
        overlays = [(d['rect'], d.get('seqno', 0)) for d in drawings
                    if opaque(d) and d.get('seqno', 0) > grid['first']
                    and d['rect'].width > 40 and d['rect'].height > 20 and abs(d['rect'] & page.rect) < .5 * area
                    and d['rect'].intersects(bbox)
                    and not any((box + (-3, -3, 3, 3)).contains(d['rect']) for row in boxes for box in row)]
        lines = {}
        for w, _ in placed:
            left, right = lines.get(w[5:7], (w[0], w[2]))
            lines[w[5:7]] = (min(left, w[0]), max(right, w[2]))
        # A line running past the table's sides, such as a slide footer, is not cell text.
        outside = {key for key, (left, right) in lines.items() if left < bbox.x0 - 3 or right > bbox.x1 + 3}
        rows, used, covered, stacked, fractions = [], set(), False, False, 0
        if fractions_here is None:
            bars = drawn_bars(page)
            fractions_here = (fraction_chars(page), bars) if bars else ()
        for (top, bottom), row_boxes in zip(grid['rows'], boxes):
            row = []
            for box in row_boxes:
                below = fills.get((round(box.x0), round(box.y0), round(box.x1), round(box.y1)))
                inside = []
                for w, order in placed:
                    point = centre(w)
                    if not box.contains(point) or w[5:7] in outside:
                        continue
                    if any(rect.contains(point) and (order is None or order > n) for rect, n in overlays):
                        covered = True  # the pop-up's own words
                    elif below is not None and order is not None and order < below:
                        continue  # hidden under the cell, such as a slide footer
                    else:
                        inside.append(w)
                        used.add(w[5:8])
                stacked = stacked or number_stack(inside)
                written_cell = fractions_here and cell_fraction(*fractions_here, box)
                fractions += bool(written_cell)
                row.append(written_cell or clean(' '.join(w[4] for w in inside)).replace('\n', ' '))
            rows.append(row)
        if any(any(row) for row in rows) and not stacked:
            tables.append({'header': rows[0], 'rows': rows[1:], 'bbox': list(bbox), 'words': used, 'covered': covered,
                           'fractions': fractions})
    return tables


def line_groups(found, tolerance):
    """Words (or anything with a vertical centre) grouped into lines: lists of items whose centres lie within tolerance."""
    lines = []
    for item in sorted(found, key=lambda w: (w[1] + w[3]) / 2):
        middle = (item[1] + item[3]) / 2
        if lines and middle - lines[-1]['y'] <= tolerance:
            lines[-1]['items'].append(item)
            lines[-1]['y'] = sum((i[1] + i[3]) / 2 for i in lines[-1]['items']) / len(lines[-1]['items'])
        else:
            lines.append({'y': middle, 'items': [item]})
    return lines


def runs_of(words_here, height):
    """Items on a line that follow each other with no more than a word space between them, as one run:
    (x0, y0, x1, y1, text, line centre)."""
    runs = []
    for line in line_groups(words_here, height * .45):
        for w in sorted(line['items'], key=lambda w: w[0]):
            if runs and runs[-1][5] == line['y'] and w[0] - runs[-1][2] <= height * 1.1:
                last = runs[-1]
                runs[-1] = (last[0], min(last[1], w[1]), w[2], max(last[3], w[3]), last[4] + ' ' + w[4], line['y'])
            else:
                runs.append((w[0], w[1], w[2], w[3], w[4], line['y']))
    return runs


def cell_text(cell, height):
    out = []
    for line in line_groups(cell, height * .45):
        out.append(clean(' '.join(r[4] for r in sorted(line['items'], key=lambda r: r[0]))))
    return '\n'.join(t for t in out if t)


def column_grid(runs, left, right, height):
    """Columns and rows of runs that make a table with cells over several lines, or None.

    Columns are stretches of the width that only a few lines cross (a cell that spans columns bridges a gap
    once). Rows come from the columns whose cells are one line each and spaced well apart, such as row
    labels: every other line belongs to the nearest of those. Returns (column spans, which column a run is
    in, rows of cells each a list of runs).
    """
    lines_here = line_groups(runs, height * .45)
    crossing = max(1, int(len(lines_here) * .1))
    steps = range(int(left), int(right) + 1)
    covered = [sum(any(r[0] <= x + .5 and r[2] >= x - .5 for r in runs if abs(r[5] - line['y']) <= height * .3) for line in lines_here)
               for x in steps]
    spans, start = [], None
    for x, count in zip(steps, covered):
        if count > crossing and start is None:
            start = x
        elif count <= crossing and start is not None:
            spans.append([start, x - 1])
            start = None
    if start is not None:
        spans.append([start, steps[-1]])
    merged = []
    for span in spans:  # joined again when no wider than a word space
        if merged and span[0] - merged[-1][1] <= height * 1.1:
            merged[-1][1] = span[1]
        else:
            merged.append(span)
    spans = merged
    if not 2 <= len(spans) <= 12:
        return None
    which = lambda r: min(range(len(spans)), key=lambda i: 0 if spans[i][0] - 1 <= r[0] + 1 <= spans[i][1] + 1
                          else min(abs(spans[i][0] - r[0]), abs(spans[i][1] - r[0])))
    columns = [[r for r in runs if which(r) == i] for i in range(len(spans))]
    pitches = []
    for column in columns:
        ys = [line['y'] for line in line_groups(column, height * .45)]
        pitches.append((len(ys), min((b - a for a, b in zip(ys, ys[1:])), default=None), ys))
    anchored = [i for i, (count, pitch, _) in enumerate(pitches) if count >= 2 and pitch >= height * 1.5]
    running = [i for i, (count, pitch, _) in enumerate(pitches) if count >= 2 and pitch < height * 1.4]
    if not anchored or not running:
        return None
    # One row per anchor line; anchors from different columns within a line of each other are one.
    anchors = []
    for y in sorted(y for i in anchored for y in pitches[i][2]):
        if anchors and y - anchors[-1][-1] <= height * .8:
            anchors[-1].append(y)
        else:
            anchors.append([y])
    if any(len(group) > len(anchored) for group in anchors) or len(anchors) < 2:
        return None
    centres = [sum(group) / len(group) for group in anchors]
    edges = [(a + b) / 2 for a, b in zip(centres, centres[1:])]
    grid = [[[] for _ in spans] for _ in centres]
    for r in runs:
        grid[sum((r[1] + r[3]) / 2 > edge + height * .15 for edge in edges)][which(r)].append(r)  # exactly on the edge: top-aligned, so the row above
    thin = sum(sum(bool(cell) for cell in row) < 2 for row in grid)
    if thin and thin * 2 > len(grid):
        return None
    return spans, which, grid


def group_rows(row, height):
    """One grid row as table rows: a row whose cells are one printed line each in its label column but several lines,
    in step with each other, in the others is a group (a row label over several rows), written as one row per line with
    the label repeated. Any other row, such as one with a wrapped cell beside one-line cells, is a single row."""
    lines = [line_groups(cell, height * .45) for cell in row]
    counts = [len(l) for l in lines]
    many = [c for c in counts if c > 1]
    if not many or len(many) < 2 or len(set(many)) != 1 or counts[0] != 1 or counts.count(1) != 1 or 0 in counts:
        return [[cell_text(cell, height) for cell in row]]
    k = many[0]
    ys = [[l['y'] for l in group] for group, c in zip(lines, counts) if c == k]
    if any(abs(a - b) > height * .5 for column in ys[1:] for a, b in zip(ys[0], column)):
        return [[cell_text(cell, height) for cell in row]]
    rows = []
    for i in range(k):
        rows.append([cell_text(row[j], height) if counts[j] == 1 else cell_text(lines[j][i]['items'], height)
                     for j in range(len(row))])
    return rows


def open_ends(uprights, left, right, first, last):
    """(top, bottom) that rules between columns reach beyond the outer horizontal rules; None for an end they do not.

    A table may leave out the rule above its heading or under its last rows. Two or more upright rules must cross
    the outer rule and end level with each other."""
    from banded_tables import joined_uprights
    lines = [u for u in joined_uprights(uprights) if left + 3 < u[0] < right - 3]
    def level(ends, furthest):
        near = [end for end in ends if abs(end - furthest(ends)) <= 3] if ends else []
        return furthest(near) if len(near) >= 2 else None
    return (level([y0 for _, y0, y1 in lines if y0 < first - 6 and y1 > first + 4], min),
            level([y1 for _, y0, y1 in lines if y0 < last - 4 and y1 > last + 6], max))


def rule_tables(page, placed=None):
    """Tables set between horizontal rules with no vertical lines, whose cells run over several lines.

    Examples are a network architecture table whose row labels sit halfway down cells of two or three
    lines. Reading it line by line puts a row's label on one line and its values on others. Here the
    columns come from the gaps between words, and the rows from the columns whose cells are one line
    each (the labels), which every other line is assigned to by nearness. Nothing is returned unless a
    column has cells of one line spaced well apart and another has cells that run over lines; a plain
    table, prose between two rules and a column of text are left to the other readers.
    """
    bars = [b for b in drawn_bars(page) if b[1] - b[0] > 100]
    if len(bars) < 2:
        return []
    placed = placed if placed is not None else placed_words(page)
    found = [w for w, _ in placed]
    drawings = page.get_drawings()
    uprights = []
    for d in drawings:
        for item in d['items']:
            if item[0] == 'l' and abs(item[1].x - item[2].x) < .5 and abs(item[1].y - item[2].y) > 3:
                uprights.append((item[1].x, min(item[1].y, item[2].y), max(item[1].y, item[2].y)))
            elif item[0] == 're' and (item[1].width <= 1.5 and item[1].height > 3):
                uprights.append((item[1].x0, item[1].y0, item[1].y1))
    runs = []
    for bar in sorted(bars, key=lambda b: b[2]):
        for run in runs:
            last = run[-1]
            # A table that fills the page may run further under its heading rule, if no column rule crosses the stretch:
            # booktabs have none, and a page with column rules is left to the readers of those.
            reach = .8 if len(run) > 1 and not any(bar[0] - 3 <= x <= bar[1] + 3 and y0 < bar[2] and y1 > last[2]
                                                   for x, y0, y1 in uprights) else .6
            if abs(last[0] - bar[0]) <= 3 and abs(last[1] - bar[1]) <= 3 and bar[2] - last[2] <= page.rect.height * reach:
                run.append(bar)
                break
        else:
            runs.append([bar])
    stacks = stacked_cells(page, found)
    result = []
    # A table with a printed line to a row, group names among them, is read first: its rows are whole lines.
    chars = None
    for run in runs:
        left, right = min(r[0] for r in run), max(r[1] for r in run)
        # A table with rules between its columns may have none above its heading or under its last rows.
        above, below = open_ends(uprights, left, right, run[0][2], run[-1][2])
        # Only a heading or the last rows may stand outside: a longer reach is a table that the horizontal rules
        # merely head, whose rows the other readers follow.
        reach = max(run[-1][2] - run[0][2], 60)  # a few rows, where the ruled part is only a double line
        above = above if above and run[0][2] - above <= reach else None
        below = below if below and below - run[-1][2] <= reach else None
        ruled, opened = run, run
        if above:
            opened = [(left, right, above), *opened]
        if below:
            opened = [*opened, (left, right, below)]
        # The open ends count only when one table then runs from end to end; otherwise the rules are read as
        # printed, and a part of a table is left to the reader of column rules.
        for run in [opened, ruled] if opened != ruled else [ruled]:
            region = pdfengine.Rect(left - 3, run[0][2], right + 3, run[-1][2])
            inside = [w for w in found if region.contains(centre(w)) and w[3] - w[1] > 2]
            if len(run) == 2:
                # booktabs whose middle rule runs under the value columns only (the label column has no sub-heading)
                part = [b for b in drawn_bars(page) if run[0][2] + 3 < b[2] < run[1][2] - 3 and left - 3 <= b[0] and b[1] <= right + 3
                        and b[1] - b[0] >= .4 * (right - left) and abs(b[1] - right) <= 12]
                if len(part) == 1:
                    run = [run[0], part[0], run[1]]
            if len(run) < 3 or len(inside) < 8:
                continue
            chars = math_chars(page) if chars is None else chars
            try:
                tables = plain_rule_tables(run, found, median(w[3] - w[1] for w in inside), chars, drawings, stacks)
            except Exception:  # an optional reader never costs the page
                continue
            if run is opened and opened != ruled and not (len(tables) == 1 and tables[0]['bbox'][1] <= run[0][2]
                                                          and tables[0]['bbox'][3] >= run[-1][2]):
                continue
            result += [{**t, 'opened': True} for t in tables] if run is opened and opened != ruled else tables
            break
    for run in runs:
        if len(run) < 2:
            continue
        left, right = min(b[0] for b in run), max(b[1] for b in run)
        top, bottom = run[0][2], run[-1][2]
        if any(pdfengine.Rect(t['bbox']).intersects(pdfengine.Rect(left - 3, top, right + 3, bottom)) for t in result):
            continue
        header_rule = run[1][2] if len(run) >= 3 else None
        region = pdfengine.Rect(left - 3, top, right + 3, bottom)
        if any(left - 3 <= x <= right + 3 and y0 < bottom and y1 > top for x, y0, y1 in uprights):
            continue  # ruled on the sides: a grid, which the other readers handle
        inside = [w for w in found if region.contains(centre(w)) and w[3] - w[1] > 2]
        # This reader would put the top and bottom of a stacked fraction on separate lines. That spoils a table made
        # of fractions; a long table with a few in its cells is still read.
        parts = {w for bar, both, _ in stacks if region.contains(pdfengine.Point((bar[0] + bar[1]) / 2, bar[2]))
                 for w in both}
        if parts and len(parts) * 3 >= len(inside):
            continue
        if len(inside) < 8:
            continue
        height = median(w[3] - w[1] for w in inside)
        body = [w for w in inside if header_rule is None or centre(w).y > header_rule]
        head = [w for w in inside if header_rule is not None and centre(w).y < header_rule]
        if len({w[5:8] for w in inside}) != len(inside) or not body:
            continue
        body_runs = runs_of(body, height)
        found_grid = column_grid(body_runs, left, right, height)
        if not found_grid:
            continue
        spans, which, grid = found_grid
        header = [[] for _ in spans]
        for r in runs_of(head, height * .4):
            # by overlap with the column, since a heading is wider than right-aligned figures under it
            over = [max(0, min(r[2], b) - max(r[0], a)) for a, b in spans]
            header[over.index(max(over)) if max(over) > 0 else which(r)].append(r)
        rows = [part for row in grid for part in group_rows(row, height)]
        # A column of nothing but list markers ("1.", "2)", a bullet) makes a list, not a table.
        if len(rows) >= 2 and all(re.fullmatch(r'(\d{1,3}|[a-zA-Z])[.)]|[\u2022\u25cf\u25aa\u2013-]', row[0]) for row in rows):
            continue
        first = [cell_text(cell, height) for cell in header] if head else rows.pop(0)
        if not any(first):
            continue
        used = {w[5:8] for w in inside}
        result.append({'header': first, 'rows': rows, 'bbox': list(region), 'words': used, 'covered': False,
                       'fractions': 0, 'rule': True})
    return result


def has_power(chars, region):
    """True when a smaller character stands raised just after a figure, as in a power of ten."""
    inside = [c for c in chars if region.contains(centre(c[0])) and c[1].strip()]
    figures = [c for c in inside if c[1].isdigit()]
    return any(c[2] < f[2] * .8 and abs(c[0].x0 - f[0].x1) < f[2] * .2 and f[2] * .15 < f[3][1] - c[3][1] < f[2]
               for c in inside if c[1].isdigit() or c[1] in '-+\u2212' for f in figures)


def word_rows(rows, columns):
    """True when rows of words make a table: three rows or more, every cell short, and almost every cell filled.

    Prose under a rule has lines that fill one wide column; a list of labels has one column. Here each row must
    fill every column (the first may be a row label), no cell is longer than 40 characters or a sentence, and
    the cells hold no sentence-ending full stop.
    """
    cells = [cell for row in rows for cell in row]
    if len(rows) < 3 or any(len(cell) > 40 for cell in cells):
        return False
    filled = sum(bool(cell) for cell in cells)
    if filled < .95 * len(cells):
        return False
    # Cells of a word table start like names and labels; broken lines of prose run on in lower case.
    if sum(cell[:1].isupper() or cell[:1].isdigit() for cell in cells if cell) < .7 * filled:
        return False
    return not any(re.search(r'[a-z]{3,}[.!?]$', cell) and len(cell.split()) > 3 for cell in cells)


CAPTION_START = re.compile(r'(table|figure|fig\.?|notes?|source|sources)\b[\s.:\d]*', re.I)


def caption_band(items, height):
    """True for a stretch of words that is a caption or a note (a sentence), not a table heading.

    A table heading is column names set apart on a line or two; a caption starts "Table 6." or
    "Notes:", and a note runs on as prose, so neither heads the table that follows it.
    """
    lines = line_groups(items, height * .45)
    if not lines:
        return False
    first = ' '.join(w[4] for w in sorted(lines[0]['items'], key=lambda w: w[0]))
    if CAPTION_START.match(first) and len(first.split()) >= 3:
        return True
    return all(len(runs_of(line['items'], height)) == 1 and len(line['items']) >= 8 for line in lines)


def filled_down(rows):
    """A row label printed once over several rows (a dataset over its three metrics) is written on each of them.

    Only the leading columns of words are filled, and only on rows that hold figures, so a row's cells
    can be read alone. A column with a blank before its first label is left as it is.
    """
    number = re.compile(r'^[-+\u2212\u2013]?\(?[\d.,]+(?:\u00b1[\d.,]+)?%?\)?$')
    width = len(rows[0]) if rows else 0
    first = next((c for c in range(width) if sum(bool(number.match(r[c])) for r in rows) * 2 > len(rows)), 0)
    rows = [list(r) for r in rows]
    for c in range(first):
        texts = [r[c] for r in rows if r[c]]
        if not texts or any(number.match(t) for t in texts) or not rows[0][c]:
            continue
        # labels on most rows (Male, Female, then a row with none) are not one label carried over several rows: a blank is a blank
        if len(texts) * 2 > sum(sum(bool(number.match(x)) for x in r[first:]) * 2 >= width - first for r in rows):
            continue
        last = ''
        for r in rows:
            if r[c]:
                last = r[c]
            elif sum(bool(number.match(x)) for x in r[first:]) * 2 >= width - first:
                r[c] = last
    return rows


def faint_rules(drawings, left, right, top, bottom):
    """The heights of thin light-grey rules across a table, which part its groups of rows; too pale for drawn_bars."""
    found = set()
    for d in drawings:
        colour = d.get('color') or d.get('fill')
        if colour is None or not .75 <= min(colour) < .97:
            continue
        r = d['rect']
        if r.height <= 1.5 and r.x0 <= left + 6 and r.x1 >= right - 6 and top + 3 < r.y0 < bottom - 3:
            found.add(round((r.y0 + r.y1) / 2, 1))
    return sorted(found)


def grouped_labels(lines, rows, separators):
    """rows with the label of each ruled group of rows written on every row of the group, or None.

    A table may set the name of a group once, halfway down the rows it names, and part the groups by rules.
    lines: the printed lines the rows were made from, in the same order. Every group that leaves a row unnamed
    must hold exactly one name, on a line of its own or on one of its rows.
    """
    groups = {}
    for line, row in zip(lines, rows):
        groups.setdefault(sum(line['y'] > y for y in separators), []).append(row)
    out = []
    for key in sorted(groups):
        names = [row[0] for row in groups[key] if row[0]]
        data = [row for row in groups[key] if any(row[1:])]
        if len(data) == len(groups[key]) and all(row[0] for row in data):
            out += data
        elif len(names) == 1 and data:
            out += [[names[0], *row[1:]] for row in data]
        else:
            return None
    return out


def stacked_cells(page, found):
    """Stacked fractions that may stand in table cells: (bar, their words, "(top)/(bottom)" or None if unsure).

    A bar counts when words stand close above and below it, inside its width, other text is level with it and
    it is hardly wider than they are: a rule under a column heading or above a total reaches further or stands further off.
    """
    result, chars, bars = [], None, drawn_bars(page)
    for bar in bars:
        left, right, y = bar
        within = [w for w in found if w[0] >= left - 1 and w[2] <= right + 1]
        # by the middle of each word, since word boxes are tight round the figures in some files and not in others
        sides = [[w for w in within if 0 < y - (w[1] + w[3]) / 2 <= .95 * (w[3] - w[1])],
                 [w for w in within if 0 < (w[1] + w[3]) / 2 - y <= .95 * (w[3] - w[1])]]
        if not all(sides):
            continue
        both = sides[0] + sides[1]
        size = max(w[3] - w[1] for w in both)
        if right - left - max(max(w[2] for w in side) - min(w[0] for w in side) for side in sides) > .6 * size:
            continue
        # A side of a fraction is one short expression, not the cells of a row under a table's rule.
        if right - left > 15 * size or any(c[0] - a[2] > .9 * size
                                           for side in sides for a, c in itertools.pairwise(sorted(side, key=lambda w: w[0]))):
            continue
        # The rest of its row stands level with the bar; between two rows of a table nothing does.
        # Text much taller than the parts (a note set up the margin) is no part of the row.
        beside = [w for w in found if (w[2] < left or w[0] > right) and w[3] - w[1] <= 1.5 * size]
        if not any(abs((w[1] + w[3]) / 2 - y) <= .25 * (w[3] - w[1]) for w in beside):
            continue
        # Underlined figures: the rows of the words above and below the rule both run on beside it, as table rows do.
        ordinary = [w for w in beside if not any(b[0] - 1 <= w[0] and w[2] <= b[1] + 1 and abs(b[2] - y) <= 1 for b in bars)]
        if all(any(abs((w[1] + w[3]) / 2 - (side[0][1] + side[0][3]) / 2) <= .15 * (w[3] - w[1]) for w in ordinary)
               for side in sides):
            continue
        chars = fraction_chars(page) if chars is None else chars
        box = pdfengine.Rect(left - 1.5, min(w[1] for w in both) - .5, right + 1.5, max(w[3] for w in both) + .5)
        result.append((bar, both, cell_fraction(chars, bars, box)))
    return result


def label_value_spans(lines, height):
    """The two column spans of lines that are each a short label and a value, both from a fixed left edge, or None."""
    pairs = []
    for line in lines:
        runs = sorted(runs_of(line['items'], height), key=lambda r: r[0])
        if len(runs) != 2:
            return None
        pairs.append(runs)
    lefts = [[pair[i][0] for pair in pairs] for i in (0, 1)]
    if any(max(own) - min(own) > 2 for own in lefts) or max(p[0][2] for p in pairs) + height > min(lefts[1]) \
            or median(len(p[0][4]) for p in pairs) > 30 or sum(p[0][4][:1].islower() for p in pairs) * 4 > len(pairs):
        return None  # lines of prose in two columns are longer than labels and carry on mid-sentence
    starts = [{round(w[0] / 3) for w in line['items'] if w[0] > min(lefts[1]) + height} for line in lines]
    if any(sum(x in own for own in starts) * 5 >= len(lines) * 4 for x in set().union(*starts)):
        return None  # words that start at one place on nearly every line: the values are columns of their own
    return [[min(lefts[i]), max(p[i][2] for p in pairs)] for i in (0, 1)]


def plain_rule_tables(rules, found, height, chars, drawings=(), stacks=()):
    """Tables of figures set between horizontal rules, one printed line to a row.

    Rules of one width are taken in turn: a stretch between two of them belongs to a table when nearly
    every line in it has words standing well apart, so prose under a page rule is left out. Stretches that
    follow each other make one table, with the first as its header. It is kept only with three columns or
    more and two body rows or more that are mostly figures, so prose, lists and word tables are left to
    the other readers.
    """
    left, right = min(b[0] for b in rules), max(b[1] for b in rules)
    # A stacked fraction is one word on the line of its bar, so its row stays one printed line.
    within = [s for s in stacks if left - 3 <= s[0][0] and s[0][1] <= right + 3 and rules[0][2] < s[0][2] < rules[-1][2]]
    if any(text is None for _, _, text in within):
        return []  # no table is better than one with a fraction's parts in separate rows
    other_parts, fraction_texts = {}, set()
    for (x0, x1, y), parts, text in within:
        key = parts[0][5:8]
        found = [w for w in found if w not in parts] + [(x0, y - height / 2, x1, y + height / 2, text, *parts[0][5:])]
        other_parts[key] = {w[5:8] for w in parts}
        fraction_texts.add(text)
    bands = []
    for upper, lower in zip(rules, rules[1:]):
        inside = [w for w in found if left - 3 <= centre(w).x <= right + 3 and upper[2] < centre(w).y < lower[2]
                  and w[3] - w[1] > 2]
        if not inside:
            continue
        runs = runs_of(inside, height)
        lines = line_groups(runs, height * .45)
        apart = sum(len(line['items']) > 1 for line in lines)
        # a group name set alone on a line (one run) may stand among the rows
        bands.append((upper[2], lower[2], inside, apart * 5 >= len(lines) * 4 or (apart >= 2 and apart * 5 >= len(lines) * 3),
                      len(lines)))
    groups, current, before = [], [], None
    for band in bands + [(0, 0, [], False, 0)]:
        if band[3]:
            # A heading of a few lines may have its words close together; it still heads the table below it.
            if not current and before and before[4] <= 6 and not caption_band(before[2], height):
                current.append(before)
            current.append(band)
        else:
            if len(current) >= 2:
                groups.append(current)
            current, before = [], band
    result = []
    for group in groups:
        inside = [w for band in group for w in band[2]]
        head = group[0][2]
        body = [w for band in group[1:] for w in band[2]]
        # A raised figure after a figure (a power) would be flattened into its cell.
        if len({w[5:8] for w in inside}) != len(inside) \
                or has_power(chars, pdfengine.Rect(left - 3, group[0][1], right + 3, group[-1][1])):
            continue  # a raised figure in the heading (a length of 2^10) loses nothing the plain line would keep
        lines = line_groups(body, height * .45)
        # a line of one run is a group name, not a row of cells: it takes no part in finding the columns
        def is_section(line):
            runs = runs_of(line['items'], height)
            # a title set across the table (three words or more, no figure in it) with a unit word off to its left is one too
            return len(runs) == 1 or (len(runs) == 2 and not any(c.isdigit() for w in line['items'] for c in w[4])
                                      and max(len(r[4].split()) for r in runs) >= 3)
        sections = [l for l in lines if is_section(l)]
        lines = [l for l in lines if l not in sections]
        steps = range(int(left), int(right) + 2)
        crossing = len(lines) // 10
        # In a small font a word space is only a point or two, which the whole-point steps can step over; in a
        # larger one the same slack would close the gap between two columns.
        tol = .5 if height < 7 else 0
        spans = []
        for x in steps:
            if sum(any(w[0] <= x + tol and w[2] >= x - tol for w in line['items']) for line in lines) > crossing:
                if spans and x - spans[-1][1] <= max(1, height * .4):  # a word space does not part columns
                    spans[-1][1] = x
                else:
                    spans.append([x, x])
        # Short labels and long values, each set from one left edge under a ruled heading: the values' own word
        # gaps, lining up by chance, would part them into more columns than there are.
        paired = len(group) == 2 and len(lines) + len(sections) >= 4 and label_value_spans(lines + sections, height)
        if paired:
            spans, lines, sections = paired, sorted(lines + sections, key=lambda l: l['y']), []
        if not 2 <= len(spans) <= 14:
            continue
        def which(w):
            middle = (w[0] + w[2]) / 2
            return min(range(len(spans)), key=lambda i: max(spans[i][0] - middle, middle - spans[i][1], 0))

        def joined(cell):  # pieces that touch, such as a raised figure and its letter, are one word
            text, end = '', None
            for w in cell:
                text += ('' if end is None or w[0] - end < height * .1 else ' ') + w[4]
                end = w[2]
            return text

        def cells(line):
            row = [[] for _ in spans]
            for w in sorted(line['items'], key=lambda w: w[0]):
                row[which(w)].append(w)
            return [clean(joined(cell)) for cell in row]

        everything = sorted(lines + sections, key=lambda l: l['y'])
        rows = [cells(line) if line not in sections else [clean(joined(sorted(line['items'], key=lambda w: w[0])))] + [''] * (len(spans) - 1)
                for line in everything]
        def head_cells(line):  # a heading wider than one column (a spanning heading) is repeated over the columns it covers
            row = [[] for _ in spans]
            for r in runs_of(sorted(line['items'], key=lambda w: w[0]), height * .4):
                covered = [i for i, (a, b) in enumerate(spans) if min(r[2], b) - max(r[0], a) > .5 * (b - a) and (b - a) > 0]
                for i in (covered if len(covered) > 1 else [which(r)]):
                    row[i].append(r[4])
            return [clean(' '.join(cell)) for cell in row]

        heads = [head_cells(line) for line in line_groups(head, height * .45)]
        # A column of nothing but bracketed figures, such as an error, belongs to the column before it.
        for i in range(len(spans) - 1, 1, -1):
            own = [row[i] for row in rows if row[i]]
            if own and all(cell.startswith('(') and cell not in fraction_texts for cell in own):
                for row in rows + heads:
                    row[i - 1:i + 1] = [clean(' '.join(c for c in row[i - 1:i + 1] if c))]
        columns = len(rows[0]) if rows else 0
        data = [row for row in rows if any(row[1:])]
        figures = [cell for row in data for cell in row[1:] if cell]
        written = sum(cell in fraction_texts for row in data for cell in row[1:])
        # one row is enough when it is a full row under the heading and holds stacked fractions
        single = len(rows) == 1 and written and all(rows[0])
        if columns == 2:
            # Two columns are also how prose and lists are set, so the rules must say more: one under every row and
            # figures on the right, or a ruled heading over short labels and their values.
            every_row = len(group) >= 4 and all(band[4] == 1 for band in group) and len(data) == len(rows) \
                and all(re.fullmatch(r'[-+(\u2212$\u00a3\u20ac]*\d[\d,. %)]*', row[1]) for row in data)
            if not (every_row or (paired and len(heads) == 1 and all(heads[0]))):
                continue
        elif (len(data) < 2 and not single) or len(figures) < .7 * len(data) * (columns - 1):
            continue
        # groups of rows parted by faint rules, each named once: the name is written on each of its rows
        separators = faint_rules(drawings, left, right, group[0][1], group[-1][1])
        if len(separators) >= 3 and any(not row[0] for row in data):
            separators = sorted(separators + [band[0] for band in group[1:]])
            named = grouped_labels(everything, rows, separators)
            if named:
                rows = data = named
                sections = []
        # a label set halfway down the rows it names leaves their first cells empty: not a group name, not read here
        if sections and sum(bool(row[0]) for row in data) < .8 * len(data):
            continue
        if columns > 2 and sum(any(c.isdigit() for c in cell) for cell in figures) < .7 * len(figures) and not word_rows(rows, columns):
            continue
        header = [clean(' '.join(row[i] for row in heads if row[i])) for i in range(columns)]
        rows = filled_down(rows)
        result.append({'header': header, 'rows': rows,
                       'bbox': [left - 3, group[0][0], right + 3, group[-1][1]],
                       'words': {key for w in inside for key in other_parts.get(w[5:8], {w[5:8]})},
                       'covered': False, 'fractions': written, 'rule': True, 'plain': True})
    return result


def ruling_across(rect, drawings):
    """(horizontal, vertical) rules that run across at least 80% of a grid, with collinear pieces joined.

    Some pages draw a vertical rule as one short segment per text line, and a horizontal rule in pieces per
    column; pieces on one line that touch or lie within a few points of each other make one rule.
    """
    flat, upright = [], []
    for d in drawings:
        pieces = [i[1] for i in d['items'] if i[0] == 're'] + [pdfengine.Rect(*i[1], *i[2]).normalize() for i in d['items'] if i[0] == 'l']
        for piece in pieces or [d['rect']]:
            piece = pdfengine.Rect(piece)
            if not (rect + (-3, -3, 3, 3)).contains(piece):
                continue
            if piece.height <= 2 and piece.width > 0:
                flat.append((piece.y0 + piece.y1) / 2)
                flat.append((piece.x0, piece.x1))
            elif piece.width <= 2 and piece.height > 0:
                upright.append((piece.x0 + piece.x1) / 2)
                upright.append((piece.y0, piece.y1))

    def joined(found, length):
        lines = []
        for at, span in zip(found[::2], found[1::2]):
            for line in lines:
                if abs(line[0] - at) <= 1.5:
                    line[1].append(span)
                    break
            else:
                lines.append([at, [span]])
        count = 0
        for _, spans in lines:
            spans.sort()
            start, end, longest = spans[0][0], spans[0][1], 0
            for a, b in spans[1:]:
                if a - end > 8:
                    longest, start = max(longest, end - start), a
                end = max(end, b)
            if max(longest, end - start) >= .8 * length:
                count += 1
        return count

    return joined(flat, rect.width), joined(upright, rect.height)


def refilled_rows(table, rows, used, inside, drawings, chars=None):
    """A ruled grid kept when its cell text and the page's words differ a little: each cell is filled from the words
    whose centres lie inside its box, so a word cut by a rule or a raised power read apart is whole again.

    Returns the new rows, or None unless every word lands in exactly one cell, the two readings differ by at most
    max(4, 10% of the words), the grid has at least three rows, is mostly filled, and is ruled on at least three
    horizontal and two vertical lines across it. That keeps loose columns and formula blocks out.
    """
    rect = pdfengine.Rect(table.bbox)
    before, after = words(' '.join(c for row in rows for c in row)), words(' '.join(w[4] for w in inside))
    if sum(((before - after) + (after - before)).values()) > max(4, .1 * sum(after.values())):
        return None
    flat, upright = ruling_across(rect, drawings)
    if len(rows) < 3 or flat < 3 or upright < 2:
        return None
    # Words that touch (a raised power against its base) were one word in the cell text and two on the page, so
    # the two readings are compared by their letters and digits (a written "&lt;" is the sign it stands for).
    squash = lambda text: Counter(re.sub(r'\W', '', unescape(re.sub(r'</?su[pb]>', '', text))).casefold())
    marks = {}
    for visual in (visual_rows(inside) if chars else []):  # a baseline is judged within one row of text
        marks.update(zip(map(id, visual), marked_word_list(visual, chars)))
    filled = []
    for r, row in enumerate(table.rows[:len(rows)]):
        line = []
        for index in used:
            box = row.cells[index] if index < len(row.cells) else None
            ws = [w for w in inside if box and pdfengine.Rect(box).contains(centre(w))]
            text = []
            for visual in visual_rows(ws):
                part, tall = '', 0
                for w in sorted(visual, key=lambda w: w[0]):
                    part += ('' if part and w[0] - last < .15 * max(w[3] - w[1], tall) else ' ' if part else '') + marks.get(id(w), w[4])
                    last, tall = w[2], w[3] - w[1]
                text.append(part)
            line.append(clean(' '.join(text)))
        filled.append(line)
    cells = [c for row in filled for c in row]
    if squash(' '.join(cells)) != squash(' '.join(w[4] for w in inside)) or sum(bool(c) for c in cells) < .6 * len(cells):
        return None
    return filled


def unstacked_rows(table, rows, used, inside):
    """A ruled grid whose body is one tall cell per column, each cell holding the lines of many rows (the rules
    between the rows are not drawn): the rows come back by cutting the cells on the baselines they share.

    Returns the new rows (the heading row as it was), or None unless every body line of every column lands on a
    baseline shared with a cell of another column, so that no cell is left to guess at.
    """
    result = [rows[0]]
    for r, row in enumerate(table.rows[:len(rows)]):
        if r == 0:
            continue
        columns = []
        for index in used:
            box = row.cells[index] if index < len(row.cells) else None
            ws = [w for w in inside if box and pdfengine.Rect(box).contains(centre(w))]
            columns.append([(centre(line[0]).y, max(w[3] - w[1] for w in line),
                             clean(' '.join(w[4] for w in sorted(line, key=lambda w: w[0]))))
                            for line in visual_rows(ws)])
        marks = sorted((y, h) for column in columns for y, h, _ in column)
        if not marks:
            result.append([''] * len(used))
            continue
        bands = [[marks[0]]]
        for y, h in marks[1:]:
            if y - bands[-1][-1][0] <= .5 * h:
                bands[-1].append((y, h))
            else:
                bands.append([(y, h)])
        centres = [sum(y for y, _ in band) / len(band) for band in bands]
        grid = [[[] for _ in used] for _ in bands]
        for c, column in enumerate(columns):
            for y, h, text in column:
                grid[min(range(len(bands)), key=lambda b: abs(centres[b] - y))][c].append(text)
        filled = [[' '.join(cell) for cell in line] for line in grid]
        if len(bands) > 1 and any(sum(bool(c) for c in line) < 2 for line in filled):
            if r < len(rows) - 1 and sum(bool(c) for c in rows[r]) >= 3:  # a heading row whose cell wraps off the line of the others stays as it was read
                result.append(rows[r])
                continue
            return None
        result += filled
    return result if len(result) > len(rows) else None


def table_body_scrambled(content, tables):
    """True when none of a page's table rows were written as a row in the first reading: their cells stand as loose lines.

    A table is written as a row when its first body row appears as pipe-separated cells or on one line; here the
    first reading has the table's words but not any row of it, so the page is rebuilt from the page's own words.
    """
    squashed = ' '.join(content.split())
    for table in tables:
        for row in table['rows'][:3]:
            cells = [' '.join(c.split()) for c in row if c.strip()]
            if len(cells) >= 2 and (' | '.join(cells) in squashed or ' '.join(cells) in squashed):
                return False
    return True


def merged_header(rows):
    """Rows with a two-line heading in which cells span rows or columns, joined into one heading row.

    Ruled grids give the first line "Method | Score | (empty)" and the second "(empty) | Dev | Test": a cell that spans
    two columns leaves an empty cell beside it, one that spans two rows an empty cell under it. When the second row
    has no digits and the first has an empty cell, the two make one heading: a spanning cell is repeated over the
    columns it covers, and the heading of the lower row follows it ("Score Dev", "Score Test").
    """
    if len(rows) < 3 or len(rows[0]) < 2 or any(c.isdigit() for c in ''.join(rows[1])) or not any(rows[1]):
        return rows
    first, second = rows[0], rows[1]
    if not any(c == '' for c in first) or len(first) != len(second):
        return rows
    if first[0] == '' and second[0]:
        return rows  # a blank top-left corner above row labels: the second row is data, not heading
    heading, parent = [], ''
    for top, low in zip(first, second):
        if top and low:
            parent = top
        elif top:
            parent = ''  # spans the two rows: nothing hangs below it
            heading.append(top)
            continue
        elif not low:
            heading.append('')
            continue
        heading.append(' '.join(p for p in ((top or parent), low) if p))
    return [heading] + rows[2:] if all(heading) else rows


def first_data_row(rows):
    """Index of the first row that is data: most cells filled, most of those numbers; None when there is none."""
    for index, row in enumerate(rows):
        filled = [c for c in row if c]
        if len(row) >= 3 and len(filled) * 10 >= len(row) * 6 \
                and sum(bool(re.fullmatch(r'[-+(]?\d[\d,.]*[%)]?', c)) for c in filled) * 10 >= len(filled) * 6:
            return index
    return None


def rebuilt_heading(table, rows, used, inside):
    """A heading of three or more lines, read from its words: one row, each cell holding its column's whole heading.

    Cells cut from a grid split words at column edges ("sex and a" | "ge") and leave a stack of nearly empty rows,
    one per printed line. Here the heading words are grouped into the phrases a reader sees (a gap wider than a space
    ends one), and a phrase that spans several columns is written in each: "By sex and age" over "Men 20 years and
    over". Returns the new rows, or None when the table is not of this kind.
    """
    first = first_data_row(rows)
    if first is None or first < 3 or not rows[first][0]:
        return None
    labels = sorted((w for w in inside if w[4] == rows[first][0]), key=lambda w: w[1])
    body = max(table.rows, key=lambda r: r.bbox[3] - r.bbox[1], default=None)
    if not labels or body is None or any(index >= len(body.cells) or not body.cells[index] for index in used):
        return None
    limit = labels[0][1] - 1
    columns = [(body.cells[index][0], body.cells[index][2]) for index in used]
    heading = [w for w in inside if w[3] <= limit + 1 and w[1] < limit and any(
        columns[0][0] - 3 <= w[0] and w[2] <= columns[-1][1] + 3 for _ in [0])]
    phrases = []
    for line in visual_rows(heading):
        height = max(w[3] - w[1] for w in line)
        group = [line[0]]
        for w in line[1:]:
            if w[0] - group[-1][2] > max(2.5, .7 * height):
                phrases.append(group)
                group = []
            group.append(w)
        phrases.append(group)
    result = [''] * len(used)
    for group in phrases:
        left, right = min(w[0] for w in group), max(w[2] for w in group)
        text = clean(' '.join(w[4] for w in group))
        covered = [c for c, (x0, x1) in enumerate(columns)
                   if min(right, x1) - max(left, x0) >= .2 * min(right - left, x1 - x0) > 0]
        if not covered:
            covered = [min(range(len(columns)), key=lambda c: abs((columns[c][0] + columns[c][1]) / 2 - (left + right) / 2))]
        for c in covered:
            result[c] = (result[c] + ' ' + text).strip()
    if words(' '.join(w[4] for w in heading)) - words(' '.join(result)):
        return None  # every heading word must be written (a phrase spread over several columns repeats its words)
    return [result] + rows[first:]


def _letters(texts):
    return Counter(''.join(unicodedata.normalize('NFKD', ''.join(texts)).split()).replace('\u0304', ''))


def _cell_formulas(page, table, used, count):
    """{(row, column): text} of the formula cells of a found table."""
    import equation_layout  # it reads this module
    where, boxes = [], []
    for r, row in enumerate(table.rows[:count]):
        for k, index in enumerate(used):
            box = row.cells[index] if index < len(row.cells) else None
            if box:
                where.append((r, k))
                boxes.append(box)
    if not drawn_bars(page):
        return {}
    try:
        found = equation_layout.cell_formulas(page, boxes)
        # one cell alone is as likely an underlined entry over another line as a formula table
        return {where[i]: text for i, text in found.items()} if len(found) > 1 else {}
    except Exception:  # the cells keep their plain reading
        return {}


def checked_tables(page):
    """Tables whose cells hold exactly the words found inside them; returns (tables, rejected)."""
    drawings = page.get_drawings()
    placed = placed_words(page)
    good, rejected = cell_grids(page, drawings, placed), 0
    try:
        found = page.find_tables().tables
    except Exception:
        return good, 1
    for table in found:
        rows = [[clean(cell or '').replace('\n', ' ') for cell in row] for row in table.extract()]
        rect = pdfengine.Rect(table.bbox)
        overlapping = [t for t in good if rect.intersects(pdfengine.Rect(t['bbox']))]
        # A partial grid (say, only the shaded rows) is replaced by a detected table that contains it whole.
        if any(not (rect + (-2, -2, 2, 2)).contains(pdfengine.Rect(t['bbox'])) for t in overlapping):
            continue
        # Without drawn borders or cell fills, aligned text is more likely columns than a table.
        if not any(rect.intersects(d['rect'] + (-1, -1, 1, 1)) and max(d['rect'].width, d['rect'].height) > 20
                   for d in drawings):
            continue
        used = [i for i in range(len(rows[0]) if rows else 0) if any(row[i] for row in rows)]
        rows = [[row[i] for i in used] for row in rows]
        inside = [w for w, _ in placed if rect.contains(centre(w))]
        cells = words(' '.join(c for row in rows for c in row))
        popup = any(opaque(d) and any(i[0] == 'c' for i in d['items']) and d['rect'].width > 40
                    and d['rect'].height > 20 and d['rect'].intersects(rect) for d in drawings)
        stacked = any(number_stack([w for w in inside if pdfengine.Rect(cell).contains(centre(w))])
                      for cell in table.cells if cell)
        refilled, unstacked = False, False
        if len(rows) >= 2 and len(rows[0]) >= 2 and cells and not popup and not stacked \
                and cells != words(' '.join(w[4] for w in inside)):
            again = refilled_rows(table, rows, used, inside, drawings, math_chars(page))
            if again:
                rows, refilled = again, True
                cells = words(' '.join(w[4] for w in inside))  # refilled_rows has compared the words and cells
        if stacked and not popup and len(rows) >= 2 and len(rows[0]) >= 2:
            again = unstacked_rows(table, rows, used, inside)
            if again:
                rows, stacked, unstacked = again, False, True
                cells = words(' '.join(w[4] for w in inside))  # the cells were filled from these very words
        # A cell of formulas holds its letters in another order and grouping than the page's words do.
        formulas = _cell_formulas(page, table, used, len(rows))
        same = cells == words(' '.join(w[4] for w in inside)) or len(formulas) > 1 \
            and _letters(c for row in rows for c in row) == _letters(w[4] for w in inside)
        if len(rows) < 2 or len(rows[0]) < 2 or not cells or not same or popup or stacked:
            rejected += 1
            continue
        # A cell holding one stacked fraction reads "1 4"; write it as (1)/(4).
        fractions = 0
        if drawn_bars(page):
            chars, bars = fraction_chars(page), drawn_bars(page)
            for r, row in enumerate(table.rows[:len(rows)]):
                for k, index in enumerate(used):
                    box = row.cells[index] if index < len(row.cells) else None
                    written_cell = box and cell_fraction(chars, bars, pdfengine.Rect(box))
                    if written_cell:
                        rows[r][k] = written_cell
                        fractions += 1
        for (r, k), written in formulas.items():
            if not re.fullmatch(r'\([^()]*\)/\([^()]*\)', rows[r][k]):  # a lone fraction is written already
                rows[r][k] = written
        good = [t for t in good if t not in overlapping]
        rows = rebuilt_heading(table, rows, used, inside) or merged_header(rows)
        good.append({'header': rows[0], 'rows': rows[1:], 'bbox': list(table.bbox),
                     'words': {w[5:8] for w in inside}, 'covered': False, 'fractions': fractions, 'refilled': refilled,
                     **({'rule': True, 'unstacked': True} if unstacked else {})})
    # Rule-bounded tables whose cells run over several lines: the other readers split each such row.
    for table in rule_tables(page, placed):
        rect = pdfengine.Rect(table['bbox'])
        overlapping = [t for t in good if rect.intersects(pdfengine.Rect(t['bbox']))]
        if table.get('plain') and overlapping and all(t.get('unstacked') for t in overlapping):
            good = [t for t in good if t not in overlapping]  # the columns of a plain table come from the words
            good.append(table)
            continue
        if table.get('plain') and overlapping:
            # Same body, richer heading (a spanning heading repeated over its columns): keep the table found first, with that heading.
            if len(overlapping) == 1 and overlapping[0]['rows'] == table['rows'] and len(overlapping[0]['header']) == len(table['header']) \
                    and words(' '.join(overlapping[0]['header'])) - words(' '.join(table['header'])) == Counter():
                overlapping[0]['header'] = table['header']
            continue
        # It replaces tables it contains, never a larger table that already passed the checks and holds it.
        # (a table rebuilt from stacked cells gives way to a rule-bounded one, whose columns come from the words)
        if all((rect + (-3, -3, 3, 3)).contains(pdfengine.Rect(t['bbox'])) or t.get('unstacked') for t in overlapping):
            good = [t for t in good if t not in overlapping]
            good.append(table)
    # A frame that runs from one table to the next swallows the prose between them into one cell: that is no table.
    good = [t for t in good if not any(len(row[0]) > 800 and not any(row[1:]) for row in t['rows'] if row)]
    for table in good:
        table_notes_out(table, placed)
    # Tables marked only by vertical rules with one horizontal rule, or by shaded alternate rows.
    from banded_tables import banded_tables
    for table in banded_tables(page, placed, drawings):
        rect = pdfengine.Rect(table['bbox'])
        # tables that only touch (a rule's width of the other's edge) are two tables
        overlapping = [t for t in good if rect.intersects(pdfengine.Rect(t['bbox']))
                       and (rect & pdfengine.Rect(t['bbox'])).height > 3]
        # A table the rules marked only in part (sub-headings, the heading and the last rows lie outside the
        # rules) gives way to one that holds it whole: its letters and digits contain all of the old table's.
        def letters(*tables):
            # a heading written over each column it spans holds no more of the page than one written once
            return Counter(re.sub(r'\W', '', ''.join(c for t in tables for row in [t.get('unspread', t['header']), *t['rows']] for c in row)))
        if overlapping and all((rect + (-3, -3, 3, 3)).contains(pdfengine.Rect(t['bbox'])) for t in overlapping) \
                and not letters(*overlapping) - letters(table) and letters(table) - letters(*overlapping):
            good = [t for t in good if t not in overlapping]
            overlapping = []
        # Where the open ends of the rules were needed to see a table, the reader of column rules has it first.
        if overlapping and all(t.get('opened') for t in overlapping) and letters(*overlapping) == letters(table):
            good = [t for t in good if t not in overlapping]
            overlapping = []
        if not overlapping:
            good.append(table)
    # Tables between horizontal rules whose rows the readers above broke up or ran together.
    from banded_tables import pieces, rows_between_rules
    try:
        upright, flat, _ = pieces(page, drawings)
        between = rows_between_rules(page, placed, upright, flat)
    except Exception:  # an optional reader never costs the page
        between = []
    for table in between:
        rect = pdfengine.Rect(table['bbox'])
        overlapping = [t for t in good if rect.intersects(pdfengine.Rect(t['bbox']))
                       and (rect & pdfengine.Rect(t['bbox'])).height > 3]
        # It takes the place of tables inside it that part fewer columns (their columns ran together) or that are
        # pieces of it, and of one larger table whose text ran into a single cell.
        inner = all((rect + (-3, -3, 3, 3)).contains(pdfengine.Rect(t['bbox'])) for t in overlapping)
        jammed = all(len(t['header']) < len(table['header'])
                     and max(len(c) for row in [t['header'], *t['rows']] for c in row) > 150 for t in overlapping)
        width = len(table['header'])
        # (a column written on almost no row is not one of its own: a word of the labels fell into it)
        filled = [sum(sum(bool(row[i]) for row in t['rows']) * 2 > len(t['rows']) for i in range(len(t['header'])))
                  for t in overlapping]
        fewer = all(n < width or n == width < len(t['header']) for n, t in zip(filled, overlapping))
        shattered = len(overlapping) >= 3 and all(len(t['header']) == width for t in overlapping)
        # or where rules part its rows and a table found first ran the lines of one row into several
        split = table['parted'] and len(overlapping) == 1 and len(overlapping[0]['header']) == width \
            and len(overlapping[0]['rows']) > len(table['rows']) \
            and any('\n' in c for row in overlapping[0]['rows'] for c in row)
        if jammed or inner and (fewer or shattered or split):
            good = [t for t in good if t not in overlapping] + [table]
    # Statements on shaded rows: taken only where they hold everything the tables found there before held.
    from banded_tables import shaded_tables
    try:
        statements = shaded_tables(page, placed, pieces(page, drawings)[2])
    except Exception:  # an optional reader never costs the page
        statements = []
    for table in statements:
        rect = pdfengine.Rect(table['bbox'])
        overlapping = [t for t in good if rect.intersects(pdfengine.Rect(t['bbox']))
                       and (rect & pdfengine.Rect(t['bbox'])).height > 3]
        def amounts(*tables):
            return Counter(re.sub(r'\D', '', ''.join(c for t in tables for row in [t.get('unspread', t['header']), *t['rows']] for c in row)))

        def said(*tables):
            return Counter(w for t in tables for row in [t.get('unspread', t['header']), *t['rows']] for c in row
                           for w in re.findall(r'[^\W\d_]{2,}', c))
        if all(rect.y0 - 8 <= t['bbox'][1] and t['bbox'][3] <= rect.y1 + 8 for t in overlapping) \
                and not amounts(*overlapping) - amounts(table) and not said(*overlapping) - said(table):
            good = [t for t in good if t not in overlapping] + [table]
    from banded_tables import acronym_lists
    try:
        listed = acronym_lists(page, placed)
    except Exception:  # an optional reader never costs the page
        listed = []
    good += [t for t in listed
             if not any(pdfengine.Rect(t['bbox']).intersects(pdfengine.Rect(old['bbox'])) for old in good)]
    good += [grid for grid in value_grids(page, placed)
             if not any(pdfengine.Rect(grid['bbox']).intersects(pdfengine.Rect(t['bbox'])) for t in good)]
    return good, rejected


GRID_VALUE = re.compile(r'[-+−]?\d{1,4}(?:\.\d{1,3})?%?')


def value_grids(page, placed):
    """Grids of figures with no rules set beside a slide's text, such as a block of pixel values next to bullets.

    Read row by row with the page, their rows are joined to the lines of the text that happen to stand level with
    them. A grid is three or more evenly spaced rows of the same three or more figures, column under column.
    """
    if page.rect.width <= page.rect.height:
        return []
    found = [w for w, _ in placed]
    runs, beside, labelled = [], {}, set()
    for row in visual_rows(found):
        row = sorted(row, key=lambda w: w[0])
        groups = [[]]
        for w in row:  # figures with no word between them, near enough to one another to be one row of a grid
            if not GRID_VALUE.fullmatch(w[4]) or groups[-1] and w[0] - groups[-1][-1][2] > 6 * (w[3] - w[1]):
                groups.append([])
            if GRID_VALUE.fullmatch(w[4]):
                groups[-1].append(w)
        for group in groups:
            if len(group) >= 3:
                runs.append(group)
                beside[id(group)] = len(row) > len(group)
                # a few words set like the figures, on their baseline and before them: the row's own label
                height = group[0][3] - group[0][1]
                left = [w for w in row if w[2] <= group[0][0]]
                if 0 < len(left) <= 8 and all(abs(w[3] - w[1] - height) < .2 * height
                                              and abs(w[3] - group[0][3]) < .15 * height for w in left):
                    labelled.add(id(group))
    grids = []
    for run in sorted(runs, key=lambda r: (r[0][1], r[0][0])):
        height = run[0][3] - run[0][1]
        for grid in grids:
            last = grid[-1]
            step = run[0][1] - last[0][1]
            if len(last) == len(run) and 0 < step < 3 * height \
                    and all(abs((a[0] + a[2]) - (b[0] + b[2])) < 2 * height for a, b in zip(last, run)) \
                    and (len(grid) < 2 or abs(step - (last[0][1] - grid[-2][0][1])) < .3 * height):
                grid.append(run)
                break
        else:
            grids.append([run])
    tables = []
    for grid in grids:
        if len(grid) < 3 or not any(beside[id(run)] for run in grid):
            continue  # nothing beside it: the page's own reading keeps its rows
        if all(id(run) in labelled for run in grid[1:]):  # (the first row may be the column headings)
            continue  # a plain table: taking the figures out would part them from their labels
        rows = [[w[4] for w in run] for run in grid]
        inside = [w for run in grid for w in run]
        tables.append({'header': rows[0], 'rows': rows[1:], 'words': {w[5:8] for w in inside}, 'covered': False,
                       'fractions': 0, 'rule': True,
                       'bbox': [min(w[0] for w in inside), min(w[1] for w in inside),
                                max(w[2] for w in inside), max(w[3] for w in inside)]})
    return tables


def table_notes_out(table, placed):
    """A last row holding only a sentence in its first cell is a note under the table, not a row: it goes back to the page text."""
    rows = table['rows']
    while len(rows) >= 3 and rows[-1] and rows[-1][0] and not any(rows[-1][1:]) \
            and sum(bool(c) for c in rows[-2]) >= 2 and len(rows[-1][0].split()) >= 4:
        note = words(rows[-1][0])
        box = pdfengine.Rect(table['bbox'])
        lines = {}
        for w, _ in placed:
            if box.contains(centre(w)):
                lines.setdefault(w[5:7], []).append(w)
        gone = [line for line in lines.values() if line and not words(' '.join(w[4] for w in line)) - note
                and words(' '.join(w[4] for w in line))]
        if not gone or sum(sum(words(' '.join(w[4] for w in line)).values()) for line in gone) != sum(note.values()):
            break
        rows.pop()
        table['words'] = set(table['words']) - {w[5:8] for line in gone for w in line}
        table['bbox'] = [*table['bbox'][:3], min(w[1] for line in gone for w in line) - 1]


def highlighted_prose(page):
    """Filled inline boxes with neighbouring prose are not table cells.

    Require text on both sides of a box on the same visual line. Ordinary
    table cells abut their neighbours; highlighted words leave a text gap.
    """
    found = page.get_text('words')
    drawings = page.get_drawings()
    rows = visual_rows(found)
    for drawing in drawings:
        box = drawing['rect']
        if drawing.get('fill') is None or box.height < 8 or box.width < 15:
            continue
        inside = [w for w in found if box.contains(centre(w))]
        if not inside or max(w[3] for w in inside) - min(w[1] for w in inside) > box.height * 1.5:
            continue
        for row in rows:
            if not any(w in inside for w in row):
                continue
            left = [w for w in row if w[2] <= box.x0 and box.x0 - w[2] < box.height * 2]
            right = [w for w in row if w[0] >= box.x1 and w[0] - box.x1 < box.height * 2]
            if left and right:
                # Filled neighbours that touch this box indicate an actual grid.
                neighbours = [d['rect'] for d in drawings if d is not drawing
                              and abs(d['rect'].y0 - box.y0) < 3 and abs(d['rect'].y1 - box.y1) < 3]
                if not any(abs(b.x1 - box.x0) < 3 or abs(b.x0 - box.x1) < 3 for b in neighbours):
                    return True
    return False


def visual_rows(found):
    """Words grouped into the lines a reader sees, top to bottom, left to right."""
    rows = []
    for w in sorted(found, key=lambda w: (w[1] + w[3]) / 2):
        middle = (w[1] + w[3]) / 2
        if rows and middle - rows[-1][0] <= (w[3] - w[1]) * .45:
            rows[-1][1].append(w)
        else:
            rows.append((middle, [w]))
    return [sorted(row, key=lambda w: w[0]) for _, row in rows]


def run_in_words(row):
    """The words of a row with those that are set a word space apart joined: one cell's words (Inception V3, Street (1 km))
    stay together instead of falling into columns of their own. Two figures side by side stay two cells."""
    out = []
    for w in row:
        if out and w[0] - out[-1][2] <= .35 * max(w[3] - w[1], out[-1][3] - out[-1][1]) \
                and not (NUMBER.fullmatch(w[4]) and NUMBER.fullmatch(out[-1][4])):
            p = out[-1]
            out[-1] = (p[0], min(p[1], w[1]), w[2], max(p[3], w[3]), p[4] + ' ' + w[4]) + tuple(p[5:])
        else:
            out.append(w)
    return out


def blank_cell_rows(rows):
    """Rows of a table of figures whose empty cells would be lost when each row is written on a line: the columns come
    from the gaps between the words of the rows of figures, and every row is then written cell by cell with ' | ',
    blank cells kept. {} (rows left as they are) when no row has a blank cell or the columns do not hold together:
    three to sixteen columns, one word to a cell, at least six rows of figures."""
    leader = lambda w: set(w[4]) == {'\ufffd'}  # a dotted leader fills the place of a blank cell, it is not a cell
    rows = [[w for w in row if not leader(w)] for row in rows]
    rows = [run_in_words(row) for row in rows]
    figure = lambda row: sum(bool(NUMBER.fullmatch(w[4])) for w in row) >= 3
    body = [k for k, row in enumerate(rows) if figure(row)]
    if len(body) < 6:
        return {}
    # figures are set flush right, so the columns are the places where many right edges fall together
    edges = sorted(w[2] for k in body for w in rows[k])
    groups = []
    for x in edges:
        if groups and x - groups[-1][-1] <= 2.5:
            groups[-1].append(x)
        else:
            groups.append([x])
    centres = [sum(g) / len(g) for g in groups if len(g) >= max(4, .15 * len(body))]
    if not 3 <= len(centres) <= 16:
        return {}
    grid = {}
    for k in body:
        cells = [[] for _ in centres]
        for w in rows[k]:
            n = min(range(len(centres)), key=lambda n: abs(centres[n] - w[2]))
            cells[n].append(w[4] if abs(centres[n] - w[2]) <= 4 else None)
        if all(len(c) <= 1 and None not in c for c in cells):  # a row that does not fit (a note) is left alone
            grid[k] = cells
    if grid and max(sum(map(bool, cells)) for cells in grid.values()) < len(centres) - 1:
        return {}  # no row comes near filling the columns: these are separate grids laid over one another
    if len(grid) < 6:
        return {}
    # a blank cell: an empty column between the first and the last cell of a row of figures
    if not any(not c and any(row[:n]) and any(row[n + 1:]) for row in grid.values() for n, c in enumerate(row)):
        return {}
    return {k: ' | '.join(' '.join(c) for c in row) for k, row in grid.items()}


def figure_rows(found, share=0):
    """How many visual rows hold four or more figures, making up at least this share of the row's words."""
    return sum(sum(bool(re.fullmatch(r'[-+(\u2013\u2212]?\d*[.,]?\d+%?\)?', w[4])) for w in row) >= max(4, share * len(row))
               for row in visual_rows(found))


LEADER_WORD = re.compile(r'[.\u2026\u00b7]{4,}')
FIGURE_CELL = re.compile(r'[-+\u2013\u2212]?[\[(]?\d[\d,.]*[)\]]?')


def whole_source_rows(content, blocks):
    """Put back on one line each row of a monospaced block that a reading broke apart: a column of figures set far to
    the right in program output is otherwise read as a line of its own."""
    for row in (row for block in blocks for row in block.split('\n')):
        parts = row.split()
        if len(parts) < 2:
            continue
        broken = re.compile(r'(?m)^[ \t]*' + r'\s+'.join(map(re.escape, parts)) + r'[ \t]*$')
        content = broken.sub(lambda m: ' '.join(parts) if '\n' in m.group() else m.group(), content, count=1)
    return content


def same_baseline_lines(lines, scripts_apart=False):
    """Join PDF lines that are one printed line: a style change (bold run, italic run) can start a new PDF line
    in the middle of a printed line, which reading by columns would then take for a column of its own.
    Neighbouring words of different PDF lines on one visual row are joined when no more than a word space lies
    between them, or a little more when the left line stops short of the right margin of its column (a label
    such as "QNLI:" followed by its text); a left line that runs to the margin ends a column and is not joined.
    With scripts_apart, a small piece touching the word before it (a raised or lowered figure) is left for the
    caller to attach to its word."""
    parent = {key: key for key in lines}

    def root(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    extent = {key: (min(w[0] for w in line), max(w[2] for w in line)) for key, line in lines.items()}
    owner = {tuple(w[:4]): key for key, line in lines.items() for w in line}
    every = [w for line in lines.values() for w in line]
    for row in visual_rows(every):
        for a, b in zip(row, row[1:]):
            if owner[tuple(a[:4])] == owner[tuple(b[:4])]:
                continue
            if any(len(w[4]) > 3 and w[3] - w[1] > 2 * (w[2] - w[0]) for w in (a, b)):  # turned text (an axis title) is no part of a line
                continue
            height = max(a[3] - a[1], b[3] - b[1])
            gap = b[0] - a[2]
            if scripts_apart and len(b[4]) <= 3 and b[3] - b[1] <= .85 * (a[3] - a[1]) and gap <= .3 * height:
                continue
            if gap >= -1 and re.fullmatch(r'[.\u2026\u00b7 ]{3,}', a[4]) and b[0] > a[2] and not re.fullmatch(r'[.\u2026\u00b7 ]+', b[4]):
                # a dotted leader runs on to its figure; a figure far off, or across the margin that the other lines of the
                # leader's column stop at, is in the next column
                if gap <= 12 * height:
                    rights = sorted(right for key, (left, right) in extent.items()
                                    if left <= a[0] <= right and not any(set(w[4]) <= set('.\u2026\u00b7 ') and len(w[4]) >= 3 for w in lines[key]))
                    margin = rights[len(rights) // 2] if rights else None
                    # (a figure that stands in a column of figures is the row's own, wherever the lines of the text stop)
                    in_column = bool(re.fullmatch(r'[\u2013\u2212-]?[\[(]?\d[\d,.]*[)\]]?', b[4])) and sum(
                        abs(w[0] - b[0]) < 1.5 and abs(w[1] - b[1]) > height / 2 and bool(re.fullmatch(r'[\u2013\u2212-]?[\[(]?\d[\d,.]*[)\]]?', w[4]))
                        for w in every) >= 2
                    # (a signed figure ends where the other figures of its column end)
                    in_column = in_column or b[4][:1] in '+-\u2013\u2212' and bool(FIGURE_CELL.fullmatch(b[4])) and sum(
                        abs(w[2] - b[2]) < 1.5 and abs(w[1] - b[1]) > height / 2 and bool(FIGURE_CELL.fullmatch(w[4]))
                        for w in every) >= 2
                    if margin is None or a[2] < margin - 1.5 * height or gap <= .6 * height or in_column:
                        parent[root(owner[tuple(b[:4])])] = root(owner[tuple(a[:4])])
                continue
            if height < gap <= 12 * height and FIGURE_CELL.fullmatch(a[4]) and FIGURE_CELL.fullmatch(b[4]) \
                    and any(w[2] <= a[0] and LEADER_WORD.fullmatch(w[4]) for w in row) \
                    and sum(abs(w[2] - b[2]) < 1.5 and abs(w[1] - b[1]) > height / 2 and bool(FIGURE_CELL.fullmatch(w[4]))
                            for w in every) >= 2:
                # a further column of figures in a table whose labels run on by dotted leaders (a change column)
                parent[root(owner[tuple(b[:4])])] = root(owner[tuple(a[:4])])
                continue
            if gap > 2.3 * height or gap < -1:
                continue
            if gap > .6 * height:
                # the right margin of the column the left word is in
                rights = sorted(right for left, right in extent.values() if left <= a[0] <= right)
                margin = rights[len(rights) // 2] if rights else a[2]
                if a[2] > margin - 1.5 * height:  # a word at the margin of its column is the end of the column, not of a style run
                    continue
                if gap > 1.2 * height and not a[4].endswith(':'):
                    continue
            parent[root(owner[tuple(b[:4])])] = root(owner[tuple(a[:4])])
    merged = {}
    for key, line in lines.items():
        merged.setdefault(root(key), []).extend(line)
    return merged


def column_joins(page):
    """Word pairs that sit side by side across the gutter of a two-column page: [(last word on the left, first word on
    the right)], each word as page_words gives it. Empty unless the page plainly has two columns of prose (many text rows with a gap at one place, each
    side holding several words, and the right side starting at one left edge). A reading that writes such a pair
    next to each other has run across the columns."""
    words = [w for w in page_words(page) if w[4].strip()]
    rows = [row for row in visual_rows(words) if len(row) >= 6 and sum(bool(re.search(r'[A-Za-z]{2}', w[4])) for w in row) >= .7 * len(row)]
    if len(rows) < 8:
        return []
    width = page.rect.width
    for x in range(int(.35 * width), int(.65 * width) + 1, 3):
        pairs = []
        for row in rows:
            for a, b in zip(row, row[1:]):
                height = max(a[3] - a[1], b[3] - b[1])
                if a[2] <= x <= b[0] and b[0] - a[2] >= .9 * height:
                    left = [w for w in row if w[2] <= a[2] + .1]
                    right = [w for w in row if w[0] >= b[0] - .1]
                    if len(left) >= 3 and len(right) >= 3:
                        pairs.append((a, b))
                    break
        if len(pairs) >= 8:
            starts = sorted(b[0] for _, b in pairs)
            middle = starts[len(starts) // 2]
            near = [(a, b) for a, b in pairs if abs(b[0] - middle) < 3]
            if len(near) >= .7 * len(pairs):
                return [(a, b) for a, b in near]
    return []


def last_figure(figure, head):
    """Index of the first figure row at or below row head."""
    return next(i for i in range(head, len(figure)) if figure[i])


def over_columns(row, figures):
    """A long row of headings is a table's own when most of its words stand over a figure of the row below."""
    return sum(any(w[0] < f[2] and f[0] < w[2] for f in figures) for w in row) >= .8 * len(row)


def figure_bands(found):
    """Split a page's words into prose and bands of figure rows: (prose words, [words of each band]).

    A band runs from a figure row (four or more figures) to the last figure row that follows within two other rows,
    with up to two short heading rows just above it. Prose set in columns around a table of figures can then be read
    column by column, while the table keeps its rows.
    """
    rows = visual_rows(found)
    figure = [sum(bool(re.fullmatch(r'[-+(\u2013\u2212]?\d*[.,]?\d+%?\)?', w[4])) for w in row) >= 4 for row in rows]
    spans, start = [], None
    for i, is_figure in enumerate(figure):
        if not is_figure:
            continue
        if start is not None and i - spans[-1][1] <= 3:
            spans[-1][1] = i
        else:
            spans.append([i, i])
    taken = set()
    bands = []
    for first, last in spans:
        head = first
        while head > 0 and first - head < 2 and not figure[head - 1] and (head - 1) not in taken \
                and (len(rows[head - 1]) <= 15 or over_columns(rows[head - 1], rows[last_figure(figure, head)])) \
                and not rows[head - 1][-1][4].endswith(('.', ':')) \
                and rows[head][0][1] - rows[head - 1][0][3] < 1.8 * (rows[head][0][3] - rows[head][0][1]):
            head -= 1
        indices = range(head, last + 1)
        taken.update(indices)
        bands.append([w for i in indices for w in rows[i]])
    prose = [w for i, row in enumerate(rows) if i not in taken for w in row]
    return prose, bands


@lru_cache(maxsize=1 << 16)
def has_letters(text):
    return bool(re.search(r'[A-Za-z]{2}', text))


def cut_at(line, x):
    """A PDF line's words as the pieces on each side of x, when a column gap lies across it. A short line with a
    wide word space (a running head) stays whole, and a line with no gap keeps the order of its words (turned text)."""
    ordered = sorted(line, key=lambda w: w[0])
    for i in range(1, len(ordered)):
        a, b = ordered[i - 1], ordered[i]
        if a[2] <= x <= b[0] and b[0] - a[2] >= .8 * (b[3] - b[1]) and any(
                sum(has_letters(w[4]) for w in side) >= 3 for side in (ordered[:i], ordered[i:])):
            return [ordered[:i], ordered[i:]]
    return [line]


FIGURE_CELL = re.compile(r'[-+(\u2013\u2212$]?\d[\d.,]*[%BMKx]?\)?[*\u2020]?|[-\u2013\u2014]')


def two_columns(found, width, close=False):
    """The words of a page set in two columns from top to bottom as [left, right, lines that span both], or None.

    Unlike column_joins this does not need the lines of the two columns to stand at the same heights: it looks for an
    x near the middle with many long lines of words ending before it and many starting after it, few lines across it,
    and no table of figures that runs across it.
    """
    lines = {}
    for w in found:
        lines.setdefault(w[5:7], []).append(w)

    def wordy(piece):
        return sum(has_letters(w[4]) for w in piece) >= 3

    def long_line(piece):
        return max(w[2] for w in piece) - min(w[0] for w in piece) >= .18 * width and wordy(piece)

    # What does not depend on x is worked out once: each piece's ends and length, and where each line can be cut.
    def measured(piece):
        return piece, min(w[0] for w in piece), max(w[2] for w in piece), long_line(piece)

    cuttable = []
    for line in lines.values():
        ordered = sorted(line, key=lambda w: w[0])
        cuts = [(a[2], b[0], (measured(ordered[:i]), measured(ordered[i:])))
                for i, (a, b) in enumerate(zip(ordered, ordered[1:]), 1)
                if b[0] - a[2] >= .8 * (b[3] - b[1]) and (wordy(ordered[:i]) or wordy(ordered[i:]))]
        cuttable.append(((measured(line),), cuts))

    best = None
    for x in range(int(.4 * width), int(.6 * width) + 1, 2):
        sides, long = [[], [], []], [[], [], []]
        for whole, cuts in cuttable:
            pieces = next((two for end, start, two in cuts if end <= x <= start), whole)  # cut_at's rule
            for piece, first, last, is_long in pieces:
                side = 0 if last <= x + 1 else 1 if first >= x - 1 else 2
                sides[side].append(piece)
                if is_long:
                    long[side].append(piece)
        left, right, across = long
        if len(left) < 8 or len(right) < 8 or len(across) > .2 * (len(left) + len(right)):
            continue
        # each column's lines start at one edge
        edges = [Counter(round(min(w[0] for w in p) / 3) for p in side) for side in (left, right)]
        if any(sum(n for _, n in e.most_common(3)) < .4 * len(side) for e, side in zip(edges, (left, right))):
            continue
        # and the two columns stand beside each other, not one above the other
        spans = [(min(p[0][1] for p in side), max(p[0][3] for p in side)) for side in (left, right)]
        if min(spans[0][1], spans[1][1]) - max(spans[0][0], spans[1][0]) < 60:
            continue
        # of two places as good, the one that fewer pieces of any length cross: a point inside a column's right edge
        # puts its short lines on both columns, and what stands level with them goes with those
        score = (len(left) + len(right) - 4 * len(across), -len(sides[2]) if close else 0)
        if best is None or score > best[0]:
            best = (score, x, sides)
    if best is None:
        return None
    _, x, sides = best
    # a table of figures set across the whole page has its rows on both sides: it must keep them
    bare = 0
    for row in visual_rows(found):
        parts = [[w for w in row if w[2] <= x], [w for w in row if w[0] >= x]]
        if all(p and any(re.search(r'\d', w[4]) for w in p) and not wordy(p)
               and not any(LEADER_WORD.search(w[4]) for w in p) for p in parts):
            bare += 1
    if bare >= 4:
        return None
    # a line spread over the page (a running head in spaced letters) has its short pieces on either side read with it
    spread = [(min(w[1] for w in p), max(w[3] for w in p)) for p in sides[2]]
    out = [[], [], []]
    for n, side in enumerate(sides):
        for piece in side:
            middle = (piece[0][1] + piece[0][3]) / 2
            short = n < 2 and not long_line(piece) and any(top < middle < bottom for top, bottom in spread)
            out[2 if short else n] += piece
    return out


def figure_rows_scattered(page, content):
    """True when a page of figure rows was written with its rows broken up: most rows of four or more figures
    do not stand together on one line of the text."""
    rows = [[w[4] for w in row] for row in visual_rows(page.get_text('words'))]
    rows = [[t for t in row if re.fullmatch(r'[-+(\u2013\u2212]?\d*[.,]?\d+%?\)?', t)] for row in rows]
    rows = [r for r in rows if len(r) >= 4]
    if len(rows) < 5:
        return False
    lines = [re.sub(r'[|\s]+', ' ', line) for line in content.splitlines()]
    whole = sum(any(' '.join(r) in line for line in lines) for r in rows)
    return whole < .5 * len(rows)


def number_table(page):
    """True for a page of figures set out in rows, which must not be read column by column."""
    words = page.get_text('words')
    if figure_rows(words) < 5:
        return False
    # On a page of three columns of prose, a printed row crosses all three: dates and notice numbers ("84 FR 40213")
    # then pass for a row of figures. There a row of figures is one that is mostly figures.
    return not set_in_three_columns(page) or figure_rows(words, share=.5) >= 5


def side_by_side(found):
    """Split two tables of figures that sit next to each other, so their rows do not merge."""
    spans = sorted((w[0], w[2]) for w in found)
    end, gaps = spans[0][1] if spans else 0, []
    for start, stop in spans[1:]:
        if start > end + 2:
            gaps.append((start - end, (start + end) / 2))
        end = max(end, stop)
    if not gaps:
        return [found]
    usual = sorted(width for width, _ in gaps)[len(gaps) // 2]
    width, cut = max(gaps)
    # Only a gutter far wider than the ordinary column spacing separates two tables.
    if width < max(30, 2.5 * usual):
        return [found]
    left, right = [w for w in found if w[0] < cut], [w for w in found if w[0] >= cut]
    if figure_rows(left) >= 5 and figure_rows(right) >= 5:
        return side_by_side(left) + side_by_side(right)
    return [found]


YEAR_HEADING = re.compile(r'(?:19|20)\d\d (?:actual|est\.|estimate|enacted|request)', re.I)


def account_side(rows):
    """One side of side_by_side account tables as lines, its rows of figures written as a Markdown table.

    rows: the printed rows as lists of words. The year headings name the columns; without them, the commonest number
    of figures that end a row does. A row inside the table without figures (a sub-heading) is a row with empty cells.
    """
    def figure(word):
        return bool(FIGURE_CELL.fullmatch(word) or re.fullmatch(r'\.{6,}', word))

    def trailing(words):
        """How many figures follow the dot leader of a row (an empty cell is a run of dots too)."""
        at = next((i for i, w in enumerate(words) if LEADER_WORD.search(w)), len(words))
        return len(words) - at - 1 if all(figure(w) for w in words[at + 1:]) else 0

    texts = [' '.join(w[4] for w in row) for row in rows]
    heading = max((len(YEAR_HEADING.findall(t)) for t in texts), default=0)
    counts = Counter(k for row in rows if (k := trailing([w[4] for w in row])) >= 2)
    n = heading if heading >= 2 else counts.most_common(1)[0][0] if counts else 0
    data = [bool(n) and len(row) > n and all(figure(w[4]) for w in row[-n:])
            and any(LEADER_WORD.search(w[4]) for w in row[:-n]) for row in rows]
    if not any(data):
        return '\n'.join(texts)

    def cells(values):
        return '| ' + ' | '.join(v.replace('|', '\\|') for v in values) + ' |'

    first, last = data.index(True), len(data) - 1 - data[::-1].index(True)
    headed = next((i for i in range(first - 1, -1, -1) if len(YEAR_HEADING.findall(texts[i])) == n), None)
    header = [''] * (n + 1)
    if headed is not None:
        years = YEAR_HEADING.findall(texts[headed])
        header = [texts[headed][:texts[headed].index(years[0])].strip(), *years]
    start = first
    while start - 1 > (headed if headed is not None else -1) and texts[start - 1].endswith(':'):
        start -= 1  # the sub-headings over the first figures
    out = [t for i, t in enumerate(texts[:start]) if i != headed]
    out += ['', cells(header), cells(['---'] * (n + 1))]
    for i in range(start, last + 1):
        words = [w[4] for w in rows[i]]
        out.append(cells([' '.join(words[:-n]), *words[-n:]] if data[i] else [texts[i], *[''] * n]))
    return '\n'.join(out + [''] + texts[last + 1:])


def account_columns(page):
    """The text of a page of two account tables set as columns, a gutter apart (a budget appendix), or ''.

    Read row by row, a line of one takes turns with a line of the other. Both sides are known by the dot leaders that
    run from their labels to their figures, and no word crosses the gutter between them near the middle.
    """
    found = page_words(page)
    if not found or sum(bool(LEADER_WORD.search(w[4])) for w in found) < 20:
        return ''
    spans = sorted((w[0], w[2]) for w in found)
    low, high, end = spans[0][0], max(stop for _, stop in spans), spans[0][1]
    cuts = []
    for start, stop in spans[1:]:
        if start > end + 2:
            cuts.append((start + end) / 2)
        end = max(end, stop)
    # the gap nearest the middle first: a gap between two columns of figures of one table may be near it too
    for cut in sorted(cuts, key=lambda c: abs((c - low) / (high - low) - .5)):
        if not .4 < (cut - low) / (high - low) < .6:
            break
        parts = [[w for w in found if w[0] < cut], [w for w in found if w[0] >= cut]]
        if all(sum(bool(LEADER_WORD.search(w[4])) for w in part) >= 10
               and sum(sum(bool(FIGURE_CELL.fullmatch(w[4])) for w in row) >= 2 for row in visual_rows(part)) >= 5
               for part in parts):
            return clean('\n\n'.join(account_side(visual_rows(part)) for part in parts))
    return ''


def wide_table(found, width):
    """(top, bottom) of a table of figures set across both halves of the page, with its heading rows and the
    full-width lines that follow it (its caption), or None. Its rows run on from figures in the left half into nothing but figures in the right half;
    labels of several words do not make such a table two columns of prose."""
    def cell(word):
        return bool(FIGURE_CELL.fullmatch(word[4]))

    rows = visual_rows(found)
    wide = []
    for i, row in enumerate(rows):
        left = [w for w in row if w[0] + w[2] <= width]
        right = [w for w in row if w[0] + w[2] > width]
        if len(right) >= 2 and all(map(cell, right)) and left and sum(map(cell, row)) >= 4 \
                and right[0][0] - left[-1][2] < 6 * (row[0][3] - row[0][1]):
            wide.append(i)
    if len(wide) < 4:
        return None
    first, last = wide[0], wide[-1]
    top = min(w[1] for w in rows[first])
    for row in reversed(rows[:first]):  # its heading rows
        height = row[0][3] - row[0][1]
        if top - max(w[3] for w in row) > 1.8 * height:
            break
        top = min(w[1] for w in row)
    bottom = max(w[3] for w in rows[last])
    for row in rows[last + 1:]:  # the caption: lines set straight across the middle
        height = row[0][3] - row[0][1]
        if row[0][1] - bottom > 2.5 * height or not any(a[0] < width / 2 < b[2] and b[0] - a[2] < .8 * height
                                                        for a, b in zip(row, row[1:])):
            break
        bottom = max(w[3] for w in row)
    return top, bottom


def column_parts(found, width, close=False):
    """The words of a page with two columns as [left column, right column, lines that span both, block above the
    columns], or None.

    The columns may take the whole page, or only the part below a full-width table or figure. A table of figures
    across the page is read a row at a time (in the third list); any other block above the columns keeps its own
    lines (the fourth).
    """
    def split(y, top=0):
        """Words of the PDF lines that stand between top and y, and of the others."""
        lines = {}
        for w in found:
            lines.setdefault(w[5:7], []).append(w)
        above = {key for key, line in lines.items() if max(w[3] for w in line) <= y + 1 and min(w[1] for w in line) >= top - 1}
        return [w for w in found if w[5:7] in above], [w for w in found if w[5:7] not in above]

    table = wide_table(found, width)
    if table:
        block, rest = split(table[1], table[0])
        parts = two_columns(rest, width, close)
        if not parts:  # what stands above the table is no column either: the columns start below it
            block, rest = split(table[1])
            parts = two_columns(rest, width, close)
        return parts and [parts[0], parts[1], parts[2] + block, []]
    parts = two_columns(found, width, close)
    if parts:
        return [*parts, []]
    if not found:
        return None
    # the highest line set across the middle below which the page is in two columns
    height = max(w[3] for w in found)
    spans = {}
    for w in found:
        line = spans.setdefault(w[5:7], [w[0], w[2], w[3]])
        line[:] = min(line[0], w[0]), max(line[1], w[2]), max(line[2], w[3])
    crossing = sorted({y for x0, x1, y in spans.values() if x0 < .45 * width and x1 > .55 * width and y < .7 * height})
    for y in crossing:
        above, below = split(y)
        parts = two_columns(below, width, close)
        if not parts:
            continue
        prose = Counter(w[5:7] for w in above)
        figure = sum(any(c.isdigit() for c in w[4]) for w in above) >= .15 * len(above)
        if figure and sum(n for n in prose.values() if n >= 8) < .5 * len(above):  # charts: legend rows stay whole
            return [parts[0], parts[1], parts[2] + above, []]
        rows = visual_rows(above)
        cells = [sum(bool(FIGURE_CELL.fullmatch(w[4])) for w in row) for row in rows]
        tabular = [n >= 3 and n >= .4 * len(row) for n, row in zip(cells, rows)]
        kept = {w[:8] for i, row in enumerate(rows) if tabular[i] or i + 1 < len(rows) and tabular[i + 1] for w in row}
        return [parts[0], parts[1], parts[2] + [w for w in above if w[:8] in kept], [w for w in above if w[:8] not in kept]]
    return None


def repair_cmex_codes(page, text):
    """Replace (cid:N) codes in MarkItDown text when the page uses the TeX extension font."""
    fonts = [f[3].upper() for f in page.get_fonts()]
    if not any('CMEX' in f for f in fonts):
        return text
    return re.sub(r'\(cid:(\d+)\)', lambda m: CMEX.get(int(m.group(1)), m.group(0)), text)


def repair_bar_codes(page, text):
    """The bars of TeX's symbol font, on codes no other math font leaves unnamed. Run after the two readings have
    been compared: the codes are what shows that a first reading is unreadable."""
    if any('CMSY' in f[3].upper() for f in page.get_fonts()):
        text = text.replace('(cid:107)', '‖').replace('(cid:106)', '|')
    return text


def table_markdown(table):
    def cell(value):
        # A bare ampersand reads as itself; only one that would start an entity is escaped.
        text = re.sub(r'&(?=#?\w+;)', '&amp;', str(value or ''))
        text = text.replace('<', '&lt;').replace('>', '&gt;')
        text = re.sub(r'([\\`*_\[\]{}|])', r'\\\1', text)
        return text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '<br>')
    rows = [table['header'], *table['rows']]
    width = max(map(len, rows), default=0)
    rendered = ['| ' + ' | '.join(cell(v) for v in [*row, *([''] * (width - len(row)))]) + ' |' for row in rows]
    if rendered:
        rendered.insert(1, '| ' + ' | '.join(['---'] * width) + ' |')
    return '\n'.join(rendered)


def joined_run_ins(content, page):
    """A bold run-in heading ("Variable Spacing.") and the text that follows it on the same printed line are two
    PDF lines, which the first reading can write apart and in the wrong order; each pair that stands as two whole
    lines of `content` is written as one line, heading first."""
    lines = {}
    for w in page_words(page):
        lines.setdefault(w[5:7], []).append(w)
    if len(lines) < 2:
        return content
    groups, owner = {}, {}
    merged = same_baseline_lines(lines, scripts_apart=True)
    for root, line in merged.items():
        for w in line:
            owner[w[5:7]] = root
    for key in lines:
        groups.setdefault(owner[key], []).append(key)
    text = content.split('\n')
    for keys in groups.values():
        if len(keys) != 2:
            continue
        pieces = sorted(((min(w[0] for w in lines[k]), ' '.join(w[4] for w in sorted(lines[k], key=lambda w: w[0]))) for k in keys))
        (_, first), (_, second) = pieces
        if len(first.split()) > 6 or not first.rstrip().endswith('.') or text.count(first) != 1 or text.count(second) != 1:
            continue
        at, then = text.index(first), text.index(second)
        if abs(at - then) > 1 and at < then:
            continue
        text[at] = f'{first} {second}'
        del text[then]
    return '\n'.join(text)


FIGURE_CAPTION = re.compile(r'(?:Figure|Fig\.|Table) ?[A-Z]?\.?\d+[:.|]')


def side_figure(words, width):
    """(words of a narrow figure that the body text runs beside, pairs of body lines that follow one another there).

    Found from its caption: it starts in the right half of the page, the text to its left is much wider than it, and
    no line runs from one into the other. Two columns of equal width are not this.
    """
    lines = {}
    for w in words:
        lines.setdefault(w[5:7], []).append(w)
    boxes = line_boxes(lines)
    side, pairs = set(), set()
    for x0, y0, x1, y1, key in boxes:
        first = ' '.join(w[4] for w in sorted(lines[key], key=lambda w: w[0])[:3])
        if x0 <= .5 * width or x1 - x0 >= .4 * width or not FIGURE_CAPTION.match(first):
            continue
        edge = x0 - 3
        across = [b for b in boxes if b[0] < edge < b[2]]
        top = max((b[3] for b in across if b[1] < y0), default=0)
        bottom = min((b[1] for b in across if b[1] > y0), default=float('inf'))
        within = [b for b in boxes if b[1] >= top - 1 and b[3] <= bottom + 1]
        beside = sorted((b for b in within if b[2] <= edge and b[2] - b[0] >= .25 * width), key=lambda b: b[1])
        right = [b for b in within if b[0] >= edge]
        if len(beside) < 8 or max(b[2] for b in right) - edge > .75 * (edge - min(b[0] for b in beside)):
            continue
        # a line that starts between the body and the caption and runs past it is a second column of the page
        end = sorted(b[2] for b in beside)[len(beside) // 2]
        if any(end < b[0] < edge < b[2] and b[2] - b[0] >= .25 * width for b in boxes):
            continue
        side.update(w for b in right for w in lines[b[4]])
        text = [' '.join(w[4] for w in sorted(lines[b[4]], key=lambda w: w[0])) for b in beside]
        pairs.update((a, b) for (a, b, above, below) in zip(text, text[1:], beside, beside[1:])
                     if below[1] - above[3] < above[3] - above[1])
    return side, sorted(pairs)


def fraction_rules(page):
    """The drawn bars that stand clear of any other drawing: a bar beside a tick, a shape or a curve is part of a
    chart or a diagram."""
    bars = drawn_bars(page)
    if not bars or len(bars) > 600:
        return []
    other = [pdfengine.Rect(d['rect']) for d in page.get_drawings()
             if any(not (i[0] == 'l' and abs(i[1].y - i[2].y) < .5 or i[0] == 're' and i[1].height <= 1.5) for i in d['items'])]
    clear = []
    for left, right, y in bars:
        area = pdfengine.Rect(left - 3, y - 12, right + 3, y + 12)
        if not any(o.x0 <= area.x1 and o.x1 >= area.x0 and o.y0 <= area.y1 and o.y1 >= area.y0
                   and not (o + (-1, -1, 1, 1)).contains(area) for o in other):
            clear.append((left, right, y))
    return clear


def joined_roots(words, bars, size):
    """A square root under a fraction bar, such as the √2π below a 1: the root sign and what stands under its own line
    are one word "√(2π)", so the line over the radicand is not taken for another fraction. Returns (words, bars)."""
    bars = list(bars)
    for bar in list(bars):
        left, right, y = bar
        if not any(b != bar and b[0] <= left - 3 and b[1] >= right - 1 and 0 < y - b[2] < size for b in bars):
            continue
        # only inside a line of prose: a displayed formula is read whole by the equation reader, from the lines as they are
        if sum(len(w[4]) >= 3 and w[4].isalpha() and w[1] - .5 * size < y < w[3] + .5 * size for w in words) < 3:
            continue
        sign = next((w for w in words if w[4] == '√' and abs(w[2] - left) <= 3 and w[1] - 3 <= y <= w[3]), None)
        under = [w for w in words if w is not sign and w[0] >= left - 2 and w[2] <= right + 2 and 0 < (w[1] + w[3]) / 2 - y < size]
        if sign is None or not under:
            continue
        under.sort(key=lambda w: w[0])
        text = ' '.join(w[4] for w in under)
        root = (sign[0], under[0][1], max(w[2] for w in under), under[0][3], f'√({text})' if len(text) > 1 else f'√{text}', *under[0][5:])
        gone = {id(sign), *(id(w) for w in under)}
        words = [root if w is under[0] else w for w in words if id(w) not in gone or w is under[0]]
        bars.remove(bar)
    return words, bars


MANY_FRACTIONS = 8  # a page of prose with this many fractions is read by its columns, each on its own
LONG_NUMBER = re.compile(r'\d,?\d{3}')


def fold_fractions(words, bars, width):
    """fold_in_column, one column at a time on a page of two with many fractions: the words across the gutter are
    within reach of a fraction at a column's edge, but are no part of its line."""
    if not words or len(bars) < MANY_FRACTIONS:
        return fold_in_column(words, bars, width)
    size = median(w[3] - w[1] for w in words)
    # the columns are found without what stands on the bars: two rows of small figures side by side pass for a table
    clear = [w for w in words if not any(w[0] < r and w[2] > l and abs((w[1] + w[3]) / 2 - y) < 1.15 * size for l, r, y in bars)]
    parts = column_parts(clear, width, close=True)
    if not parts or not parts[0] or not parts[1]:
        return fold_in_column(words, bars, width)
    gutter = (max(w[2] for w in parts[0]) + min(w[0] for w in parts[1])) / 2
    spanning = [(w[1] - size, w[3] + size) for part in parts[2:] for w in part if w[0] < gutter < w[2]]

    def column(left, right, y):
        if any(top <= y <= bottom for top, bottom in spanning):
            return 2
        return 0 if (left + right) / 2 < gutter else 1

    out, folded = [], []
    for n in range(3):
        part = [w for w in words if column(w[0], w[2], (w[1] + w[3]) / 2) == n]
        if not part:
            continue
        found, sides = fold_in_column(part, [b for b in bars if column(*b) == n], width)
        # a fraction at the column's edge is not widened into the gutter, which has to stay open
        low, high = min(w[0] for w in part), max(w[2] for w in part)
        out += [w if low <= w[0] and w[2] <= high else (max(w[0], low), w[1], min(w[2], high), *w[3:]) for w in found]
        folded += sides
    return out, folded


def fold_in_column(words, bars, width):
    """Words with each stacked fraction of a printed line written in that line as top/bottom.

    A fraction drawn inside a line sets its top above the line and its bottom below it, so reading the words row by
    row moves both away from the sentence they belong to. A drawn bar counts only when it has words above and below
    it that stand alone there, and a word of the line stands level with the bar beside it: text above an underline
    or a table rule sits higher than that.
    Returns (words, the sides of the fractions written).
    """
    if not words or not bars:
        return words, []
    size = median(w[3] - w[1] for w in words)
    words, folded = list(words), []
    words, bars = joined_roots(words, bars, size)

    def in_prose(bar):
        # a word of the sentence stands level with the bar, beside it: the fraction sits inside a line of text
        left, right, y = bar
        return any((w[2] <= left + 1 or w[0] >= right - 1) and max(left - w[2], w[0] - right) <= 1.2 * size
                   and abs((w[1] + w[3]) / 2 - y) <= .22 * size and sum(map(str.isalpha, w[4])) >= 2 for w in words)

    lines_bars = [b for b in bars if in_prose(b)]
    for left, right, y in sorted(bars, key=lambda b: b[1] - b[0]):
        if not 2.5 <= right - left <= width * .4 or \
                any(b != (left, right, y) and abs(b[0] - left) < 3 and abs(b[1] - right) < 3 and abs(b[2] - y) < 3 * size
                    and not (b in lines_bars and (left, right, y) in lines_bars) for b in bars):
            continue  # ruled lines of a table or a form
        over = [w for w in words if w[0] < right and w[2] > left and abs((w[1] + w[3]) / 2 - y) < 1.15 * size]
        if any('√' in w[4] and w[0] < left - 3 and w[1] - 3 <= y <= w[1] + .5 * (w[3] - w[1]) for w in over):
            continue  # the line over a root
        if (left, right, y) in lines_bars:
            # in closely set text the fraction of the next or the last line comes near: what is nearer its bar is its own
            others = [b for b in lines_bars if abs(b[2] - y) >= .6 * size]  # not the bars of this line
            over = [w for w in over if not any(
                w[0] < r and w[2] > l and abs((w[1] + w[3]) / 2 - at) < abs((w[1] + w[3]) / 2 - y) for l, r, at in others)]
        # a comma or full stop set tight against one side belongs to the sentence, not to the fraction
        tails = {id(w): w[4][-1] for w in over if w[0] >= left - 2.5 and right + 2.5 < w[2] <= right + .6 * size
                 and len(w[4]) > 1 and w[4][-1] in '.,;:'}
        inside = [w for w in over if w[0] >= left - 2.5 and (w[2] <= right + 2.5 or id(w) in tails)]
        # the small type of a fraction inside a line sits closer to the bar than the type of the page does
        top = [w for w in inside if (w[1] + w[3]) / 2 < y - .2 * min(size, .8 * (w[3] - w[1]))]
        bottom = [w for w in inside if (w[1] + w[3]) / 2 > y + .2 * min(size, .8 * (w[3] - w[1]))
                  or id(w) in tails and w[1] > y - .6 * size and w[3] > y + .6 * size]  # the mark makes its box taller
        if not top or not bottom or len(top) > 8 or len(bottom) > 8 or len(inside) != len(over) or len(top) + len(bottom) != len(inside):
            continue  # words run past the bar, or through it
        if any(b[0] - a[2] > 1.5 * size for side in (top, bottom) for a, b in zip(sorted(side), sorted(side)[1:])
               if abs(a[3] - b[3]) < .3 * size):
            continue  # words set far apart, such as the labels along an axis, are no one side of a fraction
        hosts = [w for w in words if (w[2] <= left + 1 or w[0] >= right - 1) and max(left - w[2], w[0] - right) <= 1.2 * size
                 and abs((w[1] + w[3]) / 2 - y) <= .22 * size and w[3] - w[1] >= .7 * size]
        # A fraction wrapped onto a line of its own has no word beside it: its small type, both sides centred on a
        # bar just as wide as the longer one, says it is one.
        plain = [side for side in ([w for w in s if id(w) not in tails] for s in (top, bottom)) if side]  # no mark
        alone = not hosts and bool(plain) and all(w[3] - w[1] < .8 * size for side in plain for w in side) \
            and all(abs(min(w[0] for w in side) + max(w[2] for w in side) - left - right) < 2 for side in plain) \
            and max(max(w[2] for w in side) - min(w[0] for w in side) for side in plain) > right - left - 2
        # nothing else stands level with either side: in a table, the cells of the same row do
        alone = alone and not any(abs((o[1] + o[3]) - (w[1] + w[3])) < .8 * size
                                  and max(left - o[2], o[0] - right) <= 3 * size
                                  for w in inside for o in words if o[2] <= left or o[0] >= right)
        # alone, an underlined line over a centred one looks the same: a phrase, a year or a total is no side
        alone = alone and not any(sum(len(w[4]) > 1 and has_letters(w[4]) for w in side) > 1
                                  or any(LONG_NUMBER.search(w[4]) for w in side) for side in (top, bottom))
        if not hosts and not alone:
            continue
        if any(abs((o[1] + o[3]) / 2 - (w[1] + w[3]) / 2) < .25 * size and max(o[0] - w[2], w[0] - o[2]) < .45 * size
               for w in inside if id(w) not in tails  # the mark's box reaches the sentence, a space before its next word
               for o in words if (o[2] <= left or o[0] >= right) and o[4][:1] not in '∑∏∫'):
            continue  # a row that carries on beside the bar is prose, not one side of a fraction
        sides = []
        for side in (top, bottom):
            text = ' '.join(w[4][:-1] if id(w) in tails else w[4]
                            for w in sorted(side, key=lambda w: w[0]))
            sides.append(f'({text})')
        tail = ''.join(tails.get(id(w), '') for w in bottom + top)[:1]
        used = {id(w) for w in inside}
        if alone:
            host = (left, y - size / 2, right, y + size / 2, '', *top[0][5:])
            at = next(i for i, w in enumerate(words) if id(w) in used)
            words = [w for w in words if id(w) not in used]
        else:
            host = min(hosts, key=lambda w: max(left - w[2], w[0] - right))
            words = [w for w in words if id(w) not in used]
            at = next(i for i, w in enumerate(words) if w is host) + (host[2] <= left + 1)
        spare = max(0, (host[3] - host[1]) / 2 - (right - left)) / 2  # a box far taller than wide reads as turned text
        words.insert(at, (left - spare, host[1], right + spare, host[3], '/'.join(sides) + tail, *host[5:]))
        folded += [' '.join(w[4] for w in top), ' '.join(w[4] for w in bottom)]
    return words, folded


def mend_inline_fractions(content, page):
    """Where a page is kept as first read, write a fraction left flat in its line ("= 1 2 π") as top/bottom.

    Only a place that reads exactly as the word before, the top, the bottom and the word after is changed, and only
    when there is one such place."""
    words = page_words(page)
    folded, sides = fold_fractions(words, fraction_rules(page), page.rect.width)
    if not sides:
        return content
    for word in folded:
        parts = re.fullmatch(r'\(([^()\s]+)\)/\(([^()\s]+)\)', word[4])
        if not parts:
            continue
        level = [w for w in folded if w is not word and abs((w[1] + w[3]) - (word[1] + word[3])) < .5 * (word[3] - word[1])]
        before = max((w for w in level if w[0] < word[0]), key=lambda w: w[0], default=None)
        after = min((w for w in level if w[0] > word[0]), key=lambda w: w[0], default=None)
        if before is None or after is None:
            continue
        flat = [before[4], parts[1], parts[2], after[4]]
        pattern = r'(?<!\S)' + re.escape(flat[0]) + ' +' + re.escape(flat[1]) + ' +' + re.escape(flat[2]) + ' *' + re.escape(flat[3])
        if len(re.findall(pattern, content)) == 1:
            content = re.sub(pattern, lambda _: f'{flat[0]} {word[4]} {flat[3]}', content)
    return content


def in_columns(page):
    """Whether the page's prose runs in two or three columns, where rebuilding it from positions is less sure."""
    return bool(any(column_joins(page)) or column_parts(page_words(page), page.rect.width) or set_in_three_columns(page))


def two_prose_columns(page):
    """Whether the page is plainly in two columns that page_text reads one after the other."""
    words, sides = fold_fractions(page_words(page), fraction_rules(page), page.rect.width)
    return len(sides) >= 2 * MANY_FRACTIONS and bool(column_parts(words, page.rect.width, close=True)) \
        and not set_in_three_columns(page)


def side_headings(page):
    """(left edge of the body, heading blocks) of a page with headings in a margin of their own beside the text.

    Government reports set each section's heading in a narrow left column, level with the first line of the
    section. Read as a column it comes before all the text, and read row by row it is cut into the sentences. It
    counts when the headings are in larger type than the body, the body is one wide column to their right and no
    line crosses between them. Returns None for any other page.
    """
    width, height = page.rect.width, page.rect.height
    lines = {}
    for w in page_words(page):
        lines.setdefault(w[5:7], []).append(w)
    boxes = sorted(line_boxes(lines), key=lambda b: (b[1], b[0]))
    wide = [b for b in boxes if b[2] - b[0] >= .4 * width]
    if len(wide) < 6:
        return None
    edge = median(b[0] for b in wide) - 3
    body = [b for b in boxes if b[0] >= edge]
    left = [b for b in boxes if b[0] < edge]
    if not left or any(b[2] > edge for b in left):
        return None
    size = median(b[3] - b[1] for b in wide)
    # running heads and page numbers may stand in the margin too, in any type
    heads = [b for b in left if .08 * height < b[1] < .9 * height]
    if not heads or any(b[3] - b[1] < 1.15 * size for b in heads) \
            or max(b[2] for b in heads) - min(b[0] for b in heads) > .35 * width:
        return None
    blocks = []
    for b in heads:
        if blocks and b[1] - blocks[-1][-1][3] < .8 * (b[3] - b[1]):
            blocks[-1].append(b)
        else:
            blocks.append([b])
    # each heading starts level with a line of the body
    if not all(any(abs(b[1] - block[0][1]) <= 1.2 * size for b in body) for block in blocks):
        return None
    return edge, [(block[0][1], block[-1][3]) for block in blocks]


def side_heading_text(page, edge, blocks):
    """The page with each margin heading written before the text it stands beside."""
    words = page_words(page)
    margin = {}
    for w in words:
        if w[0] < edge:
            margin.setdefault(w[5:7], []).append(w)
    items = [(min(w[1] for w in row), 1, 0, ' '.join(w[4] for w in row))
             for row in visual_rows([w for w in words if w[0] >= edge])]
    for line in margin.values():
        top = min(w[1] for w in line)
        # a heading stands at its block's top, ahead of the body line level with it
        block = next((i for i, (y0, y1) in enumerate(blocks) if y0 - 1 <= top <= y1), None)
        key = top if block is None else blocks[block][0] - 5  # one key for the block, so its lines stay together
        items.append((key, 0, top, ' '.join(w[4] for w in sorted(line, key=lambda w: w[0]))))
    return '\n'.join(item[-1] for item in sorted(items, key=lambda item: item[:3]))


def side_panels(page):
    """Frames drawn side by side, each a column of its own words, such as the screens of a wireframe.

    Read row by row, their lines take turns. A panel is a tall drawn shape; panels count when two or more share
    their top and height, stand apart, and each holds three lines of text or more. Returns their boxes, left to
    right, or [] when the page has no such row of panels.
    """
    frames = []
    for drawing in page.get_drawings():
        rect = drawing['rect']
        if (len(drawing['items']) >= 4 or drawing['items'][0][0] == 're') and rect.width >= 70 and rect.height >= max(120, rect.width) \
                and rect.width <= .5 * page.rect.width:
            frames.append(tuple(rect))
    if halves := spread(page):
        return halves
    if not 2 <= len(frames) <= 40:
        return []
    words = page_words(page)
    for first in sorted(frames, key=lambda f: f[1]):
        row = []
        for f in sorted(frames):
            if abs(f[1] - first[1]) <= 5 and abs(f[3] - first[3]) <= 5 and (not row or f[0] >= row[-1][2] + 4):
                row.append(f)
        # each holds words: the frames of two plots hold mostly numbers
        held = [panel_words(words, f) for f in row]
        if len(row) >= 2 and all(len(visual_rows(h)) >= 3 and sum(bool(re.search(r'[^\W\d_]{2}', w[4])) for w in h) >= .6 * len(h)
                                 for h in held):
            return row
    return []


def spread(page):
    """The two pages of a spread saved as one wide page, one of them on a background of its own, or [].

    Read row by row, the lines of the two pages take turns. Only a fill that covers exactly one half, top to
    bottom, on a page twice as wide as a page of text counts: a coloured side bar is narrower or wider.
    """
    width, height = page.rect.width, page.rect.height
    if width < 1.6 * height:
        return []
    for drawing in page.get_drawings():
        rect = drawing['rect']
        if drawing.get('fill') and tuple(drawing['fill']) != (1.0, 1.0, 1.0) and rect.height >= .95 * height \
                and abs(rect.width - width / 2) <= .01 * width \
                and min(abs(rect.x0 - width / 2), abs(rect.x1 - width / 2)) <= .01 * width:
            return [(0, 0, width / 2, height), (width / 2, 0, width, height)]
    return []


YEAR_SPAN = re.compile(r'((?:19|20)\d\d) ?[-–] ?(?:(?:19|20)\d\d|Present)$', re.IGNORECASE)


def dated_columns(words):
    """A list of dated entries set in columns, as [above it, each column, below it], or [] for anything else.

    Such as the past holders of an office: each entry starts with its years, and the years run down one column and
    carry on at the top of the next, so reading row by row jumps about in time. That the years do run so is what
    tells the columns apart from a table or a timeline read across.
    """
    lines = {}
    for w in words:
        lines.setdefault(w[5:7], []).append(w)
    labels = []  # (left, top, first year)
    for line in lines.values():
        line = sorted(line, key=lambda w: w[0])
        height = line[0][3] - line[0][1]
        starts = [0] + [i for i in range(1, len(line)) if line[i][0] - line[i - 1][2] > height] + [len(line)]
        for a, b in zip(starts, starts[1:]):
            if match := YEAR_SPAN.match(' '.join(w[4] for w in line[a:b])):
                labels.append((line[a][0], line[a][1], int(match[1])))
    columns = []
    for label in sorted(labels):
        if columns and label[0] - columns[-1][0][0] <= 5:
            columns[-1].append(label)
        else:
            columns.append([label])
    if len(columns) < 2 or any(len(c) < 3 for c in columns):
        return []
    columns = [sorted(c, key=lambda label: label[1]) for c in columns]
    if any(abs(c[0][1] - columns[0][0][1]) > 5 for c in columns):
        return []
    years = [label[2] for c in columns for label in c]
    if years != sorted(years) and years != sorted(years, reverse=True):
        return []
    top = columns[0][0][1] - 2
    pitch = max(b[1] - a[1] for c in columns for a, b in zip(c, c[1:]))
    bottom = max(c[-1][1] for c in columns) + pitch
    edges = [c[0][0] - 3 for c in columns]
    # the last column is as wide as the widest step between columns
    right = edges[-1] + max(b - a for a, b in zip(edges, edges[1:]))
    inside = lambda w: top <= w[1] < bottom and edges[0] <= w[0] < right
    parts = [[w for w in words if not inside(w) and w[1] < top]]
    parts += [[w for w in words if inside(w) and a <= w[0] < b] for a, b in zip(edges, [*edges[1:], right])]
    parts += [[w for w in words if not inside(w) and w[1] >= top]]
    return parts


def panel_words(words, box):
    return [w for w in words if box[0] <= (w[0] + w[2]) / 2 <= box[2] and box[1] <= (w[1] + w[3]) / 2 <= box[3]]


def panel_text(words, panels):
    """The text of a page of side-by-side panels: what is above them, each panel in turn, then what is around them.

    A label in the gap between two panels, such as the word on an arrow, is written with the two it stands between.
    """
    top, bottom = min(p[1] for p in panels), max(p[3] for p in panels)
    read = lambda found: [' '.join(w[4] for w in row) for part in dated_columns(found) or [found]
                          for row in visual_rows(part)]
    runs = []  # words printed together go together, so that a label over a panel's edge is not cut in two
    size = median(w[3] - w[1] for w in words)
    for w in words:
        last = runs[-1][-1] if runs else None
        if last and last[5:7] == w[5:7] and w[0] - last[2] < .6 * size:
            runs[-1].append(w)
        else:
            runs.append([w])
    middles = {id(w): ((r[0][0] + r[-1][2]) / 2, (w[1] + w[3]) / 2) for r in runs for w in r}
    held = [[w for w in words if p[0] <= middles[id(w)][0] <= p[2] and p[1] <= middles[id(w)][1] <= p[3]] for p in panels]
    used = {id(w) for found in held for w in found}
    free = [w for w in words if id(w) not in used]
    blocks = ['\n'.join(read([w for w in free if (w[1] + w[3]) / 2 < top]))]
    blocks += ['\n'.join(read(found)) for found in held]
    beside = [w for w in free if top <= (w[1] + w[3]) / 2 <= bottom]
    for left, right in zip(panels, panels[1:]):
        between = [w for w in beside if left[2] - 2 <= middles[id(w)][0] <= right[0] + 2]
        if between:
            names = [read(panel_words(words, p))[0] for p in (left, right)]
            blocks.append('\n'.join(f'Between {names[0]} and {names[1]}: {line}' for line in read(between)))
            used |= {id(w) for w in between}
    blocks.append('\n'.join(read([w for w in beside if id(w) not in used])))
    blocks.append('\n'.join(read([w for w in free if (w[1] + w[3]) / 2 > bottom])))
    return '\n\n'.join(b for b in blocks if b)


def inline_fractions(page):
    """The sides of the stacked fractions that page_text would write into their lines on this page."""
    return fold_fractions(page_words(page), fraction_rules(page), page.rect.width)[1]


def page_text(page, tables, *, horizontal_only=False, markdown=False):
    """The page's own words in reading order. Table rows are kept together."""
    used = set().union(*(t['words'] for t in tables)) if tables else set()
    if not tables and not horizontal_only and (panels := side_panels(page)):
        return clean(panel_text(page_words(page), panels)), True
    if not tables and not horizontal_only and (aside_heads := side_headings(page)):
        return clean(side_heading_text(page, *aside_heads)), True
    if not tables and not horizontal_only and (dated := dated_columns(page_words(page))):
        return clean('\n'.join(' '.join(w[4] for w in row) for part in dated for row in visual_rows(part))), True
    free = [w for w in page_words(page) if w[5:8] not in used]
    free, sides = fold_fractions(free, fraction_rules(page), page.rect.width)
    close = len(sides) >= 2 * MANY_FRACTIONS
    if horizontal_only:
        allowed = {(block['number'], index) for block in page.get_text('dict')['blocks']
                   for index, line in enumerate(block.get('lines', []))
                   if line.get('wmode', 0) == 0 and line.get('dir', (1, 0))[0] > .9}
        free = [w for w in free if w[5:7] in allowed]
    # a figure that the body runs beside is written after the body, not line by line between its lines
    aside = side_figure(free, page.rect.width)[0]
    free = [w for w in free if w not in aside]
    lines = {}
    aligned = {}
    figures = number_table(page)
    bands = []
    # two columns of prose are read one after the other; each is laid out on its own, so that no row, table of
    # figures or styled line of one column takes in words of the other
    parts = None if set_in_three_columns(page) else column_parts(free, page.rect.width, close)
    if parts and figures:
        for n, part in enumerate(parts):
            parts[n], found = figure_bands(part)
            bands += found
        free = [w for part in parts for w in part]
    elif figures and column_joins(page):
        free, bands = figure_bands(free)
    elif figures:
        # a page of figures without columns of prose: every row is read whole, side-by-side tables one after the other
        lines = {i: row for i, row in enumerate(row for part in side_by_side(free) for row in visual_rows(part))}
        aligned = blank_cell_rows(list(lines.values())) if len(side_by_side(free)) == 1 else {}
        aligned = {list(lines)[k]: text for k, text in aligned.items()}
        free = []
    if figures and not bands and not free:
        pass
    elif highlighted_prose(page) and not parts:
        # Styling can split one sentence into unrelated PDF text blocks. Join
        # neighbouring runs on the same baseline, but retain wide column gutters.
        joined = []
        across = {tuple(b[:4]) for _, b in column_joins(page)}
        for row in visual_rows(free):
            for i, word in enumerate(row):
                if i == 0 or word[0] - row[i-1][2] > 3 * max(word[3]-word[1], row[i-1][3]-row[i-1][1]) \
                        or tuple(word[:4]) in across:
                    joined.append([])
                joined[-1].append(word)
        lines = dict(enumerate(joined))
    else:
        for w in free:
            lines.setdefault(w[5:7], []).append(w)
        joins = column_joins(page)
        if parts:
            lines = {}
            for n, part in enumerate(parts):
                if n == 2:  # what spans both columns is read a printed row at a time
                    lines.update({(0, i, n): row for i, row in enumerate(visual_rows(part))})
                    continue
                if figures and sum(bool(LEADER_WORD.search(w[4])) for w in part) >= 5:
                    # a column of an account table: its label, leader and figures are one row
                    lines.update({(0, i, n): row for i, row in enumerate(visual_rows(part))})
                    continue
                side = {}
                for w in part:
                    turned = len(w[4]) > 3 and w[3] - w[1] > 2 * (w[2] - w[0])  # an axis title: its words stay apart
                    side.setdefault((w[5], w[6], n, w[7] if turned else -1), []).append(w)
                if side:
                    lines.update(same_baseline_lines(side, scripts_apart=True))
        elif joins:  # only a page of two prose columns: elsewhere a label and its value stay apart
            starts = {tuple(b[:4]) for _, b in joins}
            cut = {}
            for key, line in lines.items():  # a PDF line that runs across the gutter is two lines
                part = 0
                for w in sorted(line, key=lambda w: w[0]):
                    part += tuple(w[:4]) in starts
                    cut.setdefault((key, part), []).append(w)
            lines = same_baseline_lines({(*key, part): line for (key, part), line in cut.items()})
        else:  # a bold run-in heading and the text after it are PDF lines of their own, but one printed line
            # (a raised or lowered figure is a line of its own that is joined to its word below, never here)
            lines = same_baseline_lines(lines, scripts_apart=True)
        joined = []
        for line in lines.values():
            last = joined[-1][-1] if joined else None
            height = line[0][3] - line[0][1]
            if last and len(line[0][4]) <= 3 and height <= .85 * (last[3] - last[1]) and -1 <= line[0][0] - last[2] <= .3 * max(height, last[3] - last[1]) \
                    and min(line[0][3], last[3]) - max(line[0][1], last[1]) >= .5 * min(height, last[3] - last[1]):
                if line[0][0] - last[2] < .5:  # no space between them, as in "n" and a raised "7"
                    joined[-1][-1] = (*last[:2], line[0][2], max(last[3], line[0][3]), last[4] + line[0][4], *last[5:])
                    joined[-1].extend(line[1:])
                else:
                    joined[-1].extend(line)
            else:
                joined.append(list(line))
        lines = dict(enumerate(joined))
    lines = at_column_gutters(lines)
    boxes = [(min(w[0] for w in line), min(w[1] for w in line), max(w[2] for w in line), max(w[3] for w in line),
              aligned.get(key) or ' '.join(w[4] for w in line)) for key, line in lines.items()]
    for band in bands:
        rows = [row for part in side_by_side(band) for row in visual_rows(part)]
        boxes.append((min(w[0] for w in band), min(w[1] for w in band), max(w[2] for w in band), max(w[3] for w in band),
                      '\n'.join(' '.join(w[4] for w in row) for row in rows)))
    for table in tables:
        if markdown and table.get('rule'):
            boxes.append((*table['bbox'], table_markdown(table)))
            continue
        rows = '\n'.join(' | '.join(cell.replace('\n', ' ') for cell in row) for row in [table['header'], *table['rows']])
        boxes.append((*table['bbox'], rows))
    beside = '\n'.join(' '.join(w[4] for w in row) for row in visual_rows([w for w in page_words(page) if w in aside]))
    if figures and not bands and not free:  # already one row per line
        return clean('\n'.join([*(b[4] for b in boxes), beside])), False
    # columns already found may be closer than reading_order asks for: TeX sets them 10pt, or 9.96 points, apart
    items, _ = reading_order(boxes, 9.5 if close and parts and parts[0] and parts[1] else 10)
    items += [beside] if beside else []
    # Footers and page numbers sit side by side but do not make the page a column layout.
    columns = reading_order([b for b in boxes if b[1] < page.rect.height * .9])[1]
    return clean('\n'.join(items)), columns


def style_notes(page):
    """Colour and bold, one note per line of the page so words are never split into letters."""
    spans = [s for b in page.get_text('dict')['blocks'] for l in b.get('lines', []) for s in l['spans'] if s['text'].strip()]
    if not spans:
        return []
    colours = Counter()
    for span in spans:
        colours[span['color']] += len(span['text'])
    main = colours.most_common(1)[0][0]
    bold_share = sum(len(s['text']) for s in spans if s['flags'] & 16) / sum(len(s['text']) for s in spans)
    notes = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            marks = {}
            for span in line['spans']:
                key = []
                if span['color'] != main and colours[span['color']] / sum(colours.values()) < .5:
                    key.append(f"colour #{span['color']:06x}")
                if span['flags'] & 16 and bold_share < .5:
                    key.append('bold')
                if key:
                    name = ', '.join(key)
                    marks[name] = marks.get(name, '') + span['text']
            notes += [f'{name}: {clean(text)}' for name, text in marks.items()
                      if clean(text).strip('{}•‣▪◦●○■□➢❖»·:–- \uf07d')]  # a coloured bullet or colon says nothing
    return notes[:100]


def text_covered(page, scale, origin=(0, 0)):
    """Test whether an OCR box, in picture pixels, lies over words the file already holds."""
    held = [pdfengine.Rect(w[:4]) for w in page.get_text('words')]

    def covered(x0, y0, x1, y1):
        box = pdfengine.Rect(origin[0] + x0 / scale, origin[1] + y0 / scale,
                           origin[0] + x1 / scale, origin[1] + y1 / scale)
        return abs(box) > 0 and sum(abs(box & w) for w in held) >= .5 * abs(box)

    return covered


def tokens(text):
    return re.findall(r'\w+', text.casefold())


def merged_copy(block, content):
    """Whether a table kept from a first reading only repeats rows the content already writes a line each, with two or
    more figures run into one of its cells (a grid of values with no rules): a worse copy, not a second view."""
    rows = [[c.strip() for c in line.strip().strip('|').split('|')] for line in block.split('\n') if line.strip().startswith('|')]
    rows = [row for row in rows if not all(re.fullmatch(r'[:\- ]*', c) for c in row)]
    joined = any(sum(bool(NUMBER.fullmatch(w)) for w in cell.split()) >= 2 for row in rows for cell in row)
    lines = {' '.join(line.split()) for line in content.split('\n')}
    return joined and all(' '.join(' '.join(row).split()) in lines for row in rows)


def real_table_blocks(markdown, page_text, sorted_text=''):
    """Runs of pipe rows in a first reading that are a table of the page, as Markdown text.

    A run is four or more rows in a row with the same number of cells, three or more cells, at least 80% of
    them filled, none longer than 30 characters, no `(cid:` code, and every word of every cell present among the
    page's own words. False rows written around formulas fail one of these (ragged, empty, or words the page
    does not hold), so only a table the page really has is kept when the rest is rebuilt from the page text.

    A table of two columns, with cells up to 60 characters (a method name and its score), with up to a fifth of
    its rows off the common cell count, or a few more empty cells (70% filled) is kept only on stronger proof:
    the words of at least 80% of its rows must also stand in the same order, side by side, in the page's text,
    and its cells must not be mostly one or two characters. Stream order is trusted as it is; a row found only in
    the text sorted by position counts only when some column holds short cells (two words or fewer on average),
    because sorting reads two columns of prose, or a formula split in two, across line by line, and every column
    of those holds whole phrases.
    """
    held = Counter(tokens(page_text))
    streams = [tokens(page_text), tokens(sorted_text)] if sorted_text else [tokens(page_text)]
    blocks, run = [], []

    def found(row, which):
        want = [w for c in row for w in tokens(c)]
        if not want:
            return True
        n = len(want)
        return any(want == stream[i:i + n] for stream in which for i in range(len(stream) - n + 1))

    def side_by_side(row, may_sort):
        return found(row, streams[:1]) or (may_sort and found(row, streams[1:]))

    def has_short_column(cells):
        for c in range(max(len(r) for r in cells)):
            counts = [len(tokens(r[c])) for r in cells if c < len(r) and r[c]]
            if counts and sum(counts) / len(counts) <= 2:
                return True
        return False

    def close():
        cells = [r for r in run if not all(re.fullmatch(r':?-{2,}:?', c) for c in r)]
        if len(cells) >= 4:
            flat = [c for r in cells for c in r]
            words = Counter(w for c in flat for w in tokens(c))
            clean = not any('(cid:' in c for c in flat) and not words - held
            short = has_short_column(cells)
            sizes = Counter(len(r) for r in cells)
            width, count = sizes.most_common(1)[0]
            strict = (len(sizes) == 1 and width >= 3 and sum(bool(c) for c in flat) >= .8 * len(flat)
                      and all(len(c) <= 30 for c in flat))
            if clean and strict:
                blocks.append(run[:])
            elif (clean and width >= 2 and count >= .8 * len(cells) and sum(bool(c) for c in flat) >= .7 * len(flat)
                    and all(len(c) <= 60 for c in flat)
                    and sum(len(c) >= 3 for c in flat if c) >= .5 * sum(bool(c) for c in flat)
                    and sum(side_by_side(r, short) for r in cells) >= .8 * len(cells)):
                blocks.append(run[:])
        run.clear()

    lines = markdown.splitlines()
    spans = []
    start = None
    for number, line in enumerate(lines + ['']):
        if line.strip().startswith('|') and line.strip().endswith('|'):
            run.append([c.strip() for c in line.strip()[1:-1].split('|')])
            start = number if start is None else start
        else:
            before = len(blocks)
            close()
            if len(blocks) > before:
                spans.append((start, number))
            start = None
    return [without_empty_columns(lines[a:b]) for a, b in spans]


def without_empty_columns(lines):
    """A kept table's pipe rows with any column that is empty in every row taken out (a gap the reader made)."""
    rows = [[c.strip() for c in re.split(r'(?<!\\)\|', line.strip()[1:-1])] for line in lines]
    body = [r for r in rows if not all(re.fullmatch(r':?-{2,}:?', c) for c in r)]
    if len({len(r) for r in rows}) != 1 or not body:
        return '\n'.join(lines)
    empty = {i for i in range(len(rows[0])) if not any(r[i] for r in body)}
    if not empty or len(empty) == len(rows[0]):
        return '\n'.join(lines)
    return '\n'.join('| ' + ' | '.join(c for i, c in enumerate(r) if i not in empty) + ' |' for r in rows)


def plain_grid(items, height):
    """Columns and rows of OCR boxes that make a plain table of one-line cells, or None.

    Each line of boxes is a row. Columns are stretches of the width that a good share of the rows cross and
    that are separated by a gap wider than a character; a line with a single box (a title, a note) crosses
    them all and does not count. The grid is kept only with at least four lines of two or more boxes, three
    to twelve columns, and most of those lines putting their boxes in different columns, so prose set in
    columns or an indented list does not qualify.
    """
    boxes = [(x0, y0, x1, y1, t, (y0 + y1) / 2) for x0, y0, x1, y1, t in items]
    lines = line_groups(boxes, height * .5)
    rows = [line for line in lines if len(line['items']) >= 2]
    if len(rows) < 4 or len(rows) * 10 < len(lines) * 6:
        return None
    need = max(2, int(len(rows) * .5))
    left, right = int(min(b[0] for b in boxes)), int(max(b[2] for b in boxes))
    coverage = [sum(any(b[0] <= x <= b[2] for b in row['items']) for row in rows) for x in range(left, right + 1)]
    spans, start = [], None
    for x, count in zip(range(left, right + 2), coverage + [0]):
        if count >= need and start is None:
            start = x
        elif count < need and start is not None:
            spans.append([start, x - 1])
            start = None
    merged = []
    for span in spans:
        if merged and span[0] - merged[-1][1] <= height * .5:
            merged[-1][1] = span[1]
        else:
            merged.append(span)
    spans = merged
    if not 3 <= len(spans) <= 12:
        return None
    which = lambda r: min(range(len(spans)), key=lambda i: 0 if spans[i][0] <= (r[0] + r[2]) / 2 <= spans[i][1]
                          else min(abs(spans[i][0] - r[0]), abs(spans[i][1] - r[2])))
    grid = []
    for line in lines:
        row = [[] for _ in spans]
        for b in line['items']:
            row[which(b)].append(b)
        grid.append(row)
    clean_rows = sum(all(len(cell) <= 1 for cell in row) and sum(bool(cell) for cell in row) >= len(spans) - 1 for row in grid)
    if clean_rows * 10 < len(grid) * 7:
        return None
    # Prose set in columns and a contents page have sentence-like cells in one column; a table's cells are short.
    words = [[sum(len(b[4].split()) for b in cell) for cell in row] for row in grid]
    # One wordy label or description column at an edge is a real table when every other column is short.
    average = []
    for index in range(len(spans)):
        filled = [row[index] for row in words if row[index]]
        average.append(sum(filled) / len(filled) if filled else 0)
    wordy = [i for i, a in enumerate(average) if a > 3]
    if len(wordy) > 1 or (wordy and wordy[0] not in (0, len(spans) - 1)):
        return None
    if wordy and any(a > 1.5 for i, a in enumerate(average) if i != wordy[0]):
        return None
    return spans, which, grid


def ocr_table(result):
    """A table read from OCR boxes by columns and rows, or None; set only when the whole picture is one.

    Needs at least three columns and three rows of mostly full cells, where some cells run over lines
    and the labels are one line each, as for the table read from a drawn page. The first row is the header.
    """
    items, low = [], set()
    for points, text, score in result or []:
        if float(score) >= TABLE_MINIMUM and text.strip():
            xs, ys = [q[0] for q in points], [q[1] for q in points]
            if max(ys) > min(ys):
                items.append((min(xs), min(ys), max(xs), max(ys), text.strip()))
                if float(score) < OCR_MINIMUM:
                    low.add(items[-1])
    if len(items) < 12:
        return None
    found = grid_table(items, len(low)) or table_in_page(items, low)
    if found and not rows_lost(found):
        return found
    # A grid that stacked several printed rows in one cell is not kept: the page is read line by line from its
    # numbers, and left as plain OCR lines when that does not give a table either.
    if found:
        return body_table(items, low)
    # Boxes that ran a long label and the number beside it together are cut apart and tried once more.
    cut, low = split_label_numbers(items, low)
    if cut is None:
        return None
    found = grid_table(cut, len(low)) or table_in_page(cut, low)
    if found and not rows_lost(found):
        return found
    return body_table(cut, low)


NUMBER = re.compile(r'(?=[^\d]*\d)[\d.,%:;()$+\-\u2013\u2014*]+')


def split_label_numbers(items, low):
    """The boxes with each label-then-numbers box cut in two, and the doubtful set to match; (None, low)
    when no box is of that kind.

    OCR sometimes reads a long label and the figure in the next column as one box when the gap between them
    is small. The numbers at the end of a box that begins with words are cut off at their share of its width,
    so each lands in its own column. The cut result still has to read as a table.
    """
    out, new_low, cut = [], set(low), False
    widths = [(i[2] - i[0]) / len(i[4]) for i in items if NUMBER.fullmatch(i[4]) and len(i[4]) >= 3]
    digit = median(widths) if widths else None
    for item in items:
        x0, y0, x1, y1, text = item
        # A figure with a thousands or decimal mark that OCR glued to the last letters of the label ("area2,235")
        # is parted from it. A plain run of digits ("covid19", "mp3") is a name, not a figure, and is left whole.
        text = re.sub(r'(?<=[A-Za-z]{2})(?=\d[\d.,]*[.,][\d.,]*\d$)', ' ', text)
        words = text.split()
        tail = len(words)
        while tail > 1 and NUMBER.fullmatch(words[tail - 1]):
            tail -= 1
        if 0 < tail < len(words) and not NUMBER.fullmatch(words[0]):
            head = ' '.join(words[:tail])
            numbers = ' '.join(words[tail:])
            scale = digit or (x1 - x0) / len(text)
            # The figures keep the width that figures have elsewhere on the page and sit against the right edge;
            # the label ends clear of them, so a column's stretch does not run into the next.
            start = max(x0 + 1, x1 - len(numbers) * scale)
            parts, at = [], 0
            for word in words[tail:]:
                at = numbers.index(word, at)
                width = (x1 - start) / len(numbers)
                parts.append((start + at * width, y0, start + (at + len(word)) * width, y1, word))
                at += len(word)
            parts.insert(0, (x0, y0, max(x0 + 1, min(x1 - len(numbers) * scale, start) - (y1 - y0) * .6), y1, head))
            out.extend(parts)
            if item in low:
                new_low.discard(item)
                new_low.update(parts)
            cut = True
        else:
            out.append(item)
    return (out if cut else None), new_low


def rows_lost(table):
    """True when a cell holds three or more lines that are mostly numbers: several printed rows in one."""
    for row in table['rows']:
        for cell in row:
            lines = cell.split('\n')
            if len(lines) >= 3 and sum(all(NUMBER.fullmatch(w) for w in line.split()) for line in lines) * 10 >= len(lines) * 7:
                return True
    return False


def body_table(items, low):
    """A dense table of numbers, one row for each printed line, for pages whose headers span columns.

    The rows are the longest stretch of lines holding two or more numbers (a single line of another kind, such
    as a section label, may stand inside it) and the columns come from the gaps between the boxes of those
    lines alone, so a heading that spans columns does not close a gap. A box of several numbers is shared out
    along its width. None without six such lines and three columns.
    """
    height = median(i[3] - i[1] for i in items)
    parts = []
    for item in items:
        x0, y0, x1, y1, text = item
        words = text.split()
        if len(words) > 1 and all(NUMBER.fullmatch(w) for w in words):
            at, scale = 0, (x1 - x0) / len(text)
            for word in words:
                at = text.index(word, at)
                part = (x0 + at * scale, y0, x0 + (at + len(word)) * scale, y1, word)
                parts.append(part)
                if item in low:
                    low = low | {part}
                at += len(word)
        else:
            parts.append(item)
    lines = line_groups([(*i, (i[1] + i[3]) / 2) for i in parts], height * .5)
    body = [sum(bool(NUMBER.fullmatch(i[4])) for i in line['items']) >= 2 for line in lines]
    inside = body[:]
    for k in range(1, len(lines) - 1):
        inside[k] = body[k] or (body[k - 1] and body[k + 1])
    best, start = (0, 0, 0), None
    for k, flag in enumerate(inside + [False]):
        if flag and start is None:
            start = k
        elif not flag and start is not None:
            best = max(best, (sum(body[start:k]), start, k))
            start = None
    count, first, last = best
    if count < 6:
        return None
    band = [line['items'] for line in lines[first:last]]
    spans = []
    for x0, x1 in sorted((i[0], i[2]) for k, line in enumerate(band) if body[first + k] for i in line):
        if spans and x0 - spans[-1][1] <= height * .5:
            spans[-1][1] = max(spans[-1][1], x1)
        else:
            spans.append([x0, x1])
    # Boxes of noise (dotted leaders and stains read as symbols) make columns that no other row has: when that
    # leaves more columns than a table has, a column is left out only if it has few rows and nothing in it was read
    # with confidence. A real column that is mostly empty is kept. What is left out is counted as doubtful.
    support = [sum(any(not (i[2] < x0 or i[0] > x1) for i in line) for k, line in enumerate(band) if body[first + k]) for x0, x1 in spans]
    needed = max(3, .3 * sum(body[first:last]))
    over = lambda box, span: not (box[2] < span[0] or box[0] > span[1])
    kept = [span for span, n in zip(spans, support)
            if n >= needed or any(i[:5] not in low for line in band for i in line if over(i, span))]
    dropped = 0
    if len(spans) > 16 and 3 <= len(kept) < len(spans):
        spans = kept
        before = sum(len(line) for line in band)
        band = [[i for i in line if i[:5] not in low or any(over(i, span) for span in spans)] for line in band]
        dropped = before - sum(len(line) for line in band)
    if not 3 <= len(spans) <= 16:
        return None
    def column(box):
        middle = (box[0] + box[2]) / 2
        return min(range(len(spans)), key=lambda n: max(spans[n][0] - middle, middle - spans[n][1], 0))
    def cells(line):
        row = [[] for _ in spans]
        for box in sorted(line, key=lambda b: b[0]):
            row[column(box)].append(box[4])
        return row
    grid = [cells(line) for line in band]
    # Two boxes of one line in one column mean two columns ran together; a few are noise, many are a wrong grid.
    if sum(len(c) > 1 for row in grid for c in row) * 10 > sum(bool(c) for row in grid for c in row):
        return None
    text_of = lambda line: ' '.join(i[4] for i in sorted(line['items'], key=lambda i: i[0]))
    header, lead = [''] * len(spans), lines[:first]
    if lead:
        above = cells(lead[-1]['items'])
        if len(lead[-1]['items']) >= 2 and all(len(c) <= 1 for c in above):
            header, lead = [' '.join(c) for c in above], lead[:-1]
    return {'header': header, 'rows': [[clean(' '.join(c)) for c in row] for row in grid],
            'lead': [text_of(line) for line in lead], 'trail': [text_of(line) for line in lines[last:]],
            'bbox': [min(i[0] for i in items), min(i[1] for i in items), max(i[2] for i in items), max(i[3] for i in items)],
            'words': set(), 'covered': False, 'fractions': 0, 'doubtful': dropped + sum(i[:5] in low for line in band for i in line),
            'loose_headings': True}


def table_in_page(items, low=frozenset()):
    """A table read from the stretch of lines that holds one among a title, notes or prose, with the text
    above and below kept in 'lead' and 'trail'; None when no stretch of at least four lines reads as a table."""
    height = median(i[3] - i[1] for i in items)
    lines = line_groups([(*i, (i[1] + i[3]) / 2) for i in items], height * .5)
    multi = [len(line['items']) >= 2 for line in lines]
    # A line with one box between two lines of several (a section label inside a table) stays in the stretch.
    for k in range(1, len(lines) - 1):
        if not multi[k] and multi[k - 1] and multi[k + 1] and len(lines[k]['items']) == 1:
            multi[k] = True
    best, start = None, None
    for k, flag in enumerate(multi + [False]):
        if flag and start is None:
            start = k
        elif not flag and start is not None:
            if k - start >= 4 and (best is None or k - start > best[1] - best[0]):
                best = (start, k)
            start = None
    if not best:
        return None
    take = lambda chunk: [i[:5] for line in chunk for i in line['items']]
    block = take(lines[best[0]:best[1]])
    found = grid_table(block, sum(i in low for i in block))
    if not found:
        return None
    text = lambda chunk: [' '.join(i[4] for i in sorted(line['items'], key=lambda i: i[0])) for line in chunk]
    found['lead'] = text(lines[:best[0]]) + found['lead']
    found['trail'] = text(lines[best[1]:])
    return found


def grid_table(items, doubtful=0):
    """The table that all of these OCR boxes make, or None (see ocr_table)."""
    height = median(i[3] - i[1] for i in items)
    runs = runs_of(items, height)
    found = column_grid(runs, min(i[0] for i in items), max(i[2] for i in items), height) or plain_grid(items, height)
    if not found:
        return None
    spans, which, grid = found
    rows = [[cell_text(cell, height) for cell in row] for row in grid]
    if len(spans) < 3 or len(rows) < 3 or sum(sum(bool(c) for c in row) >= len(spans) - 1 for row in rows) * 2 < len(rows):
        return None
    # Sparse rows above the first full one are a page title or caption: plain text, not the header row.
    lead = []
    while rows and sum(bool(c) for c in rows[0]) < len(spans) - 1:
        lead.append(' '.join(c for c in rows.pop(0) if c))
    # Likewise a note or source line (one filled cell) under the last full row is plain text after the table.
    trail = []
    # A lone short cell is kept: it can be a real last row with one value.
    while rows and sum(bool(c) for c in rows[-1]) == 1 and len(' '.join(rows[-1]).split()) >= 3:
        trail.insert(0, ' '.join(c for c in rows.pop() if c))
    if len(rows) < 3:
        return None
    return {'header': rows[0], 'rows': rows[1:], 'lead': lead, 'trail': trail, 'bbox': [min(i[0] for i in items), min(i[1] for i in items),
                                                          max(i[2] for i in items), max(i[3] for i in items)],
            'words': set(), 'covered': False, 'fractions': 0, 'doubtful': doubtful}


def ocr_weight(result):
    """How much confident text an OCR result holds: the sum of each line's confidence times its length."""
    return sum(float(s) * len(t.strip()) for _, t, s in result or [])


def reverse_reading(result, path):
    """An OCR result of a page that lies upside down, put in the order and place of the page turned upright.

    The engine corrects each flipped line itself, so the lines read right but in reverse order. Every box is
    mapped to where it lies on the half-turned picture, and the lines are sorted top to bottom, left to right.
    """
    from PIL import Image
    with Image.open(path) as picture:
        width, height = picture.size
    # The corners keep their order around the box, starting again at the top left.
    turned = [(([[width - x, height - y] for x, y in box][2:] + [[width - x, height - y] for x, y in box][:2]), text, score)
              for box, text, score in result]
    turned.sort(key=lambda item: (min(y for _, y in item[0]), min(x for x, _ in item[0])))
    # Half a usual line height, so the reach holds at any picture resolution.
    reach = median(max(y for _, y in box) - min(y for _, y in box) for box, _, _ in turned) / 2 if turned else 0
    for i in range(1, len(turned)):
        j = i
        # Boxes of one level line can differ by a few pixels in height; order those left to right.
        while j > 0 and abs(min(y for _, y in turned[j][0]) - min(y for _, y in turned[j - 1][0])) < reach \
                and min(x for x, _ in turned[j][0]) < min(x for x, _ in turned[j - 1][0]):
            turned[j], turned[j - 1] = turned[j - 1], turned[j]
            j -= 1
    return turned


def upright_ocr(engine, path):
    """OCR of a picture, turned when it was scanned sideways or upside down: (result, turned).

    A quarter turn is tried when most lines run up or down the page. When the engine reports how many of its
    lines it had to flip and most were flipped, the page lies upside down: it reads every line right but last
    line first, so the result is put in turned order without a second pass. Otherwise a half turn is tried when
    the lines are level but the reading is weak (fewer than 88% confident on average); it is kept only when it
    clearly wins, with at least a quarter more confident text than the picture as it lies. A page that reads
    well costs no further pass; the cut sits at 88% because clean upright scans score near 90%.
    """
    result, _ = engine(path)
    tall = [pts for pts, text, score in result or [] if len(text.strip()) >= 3
            and (max(q[1] for q in pts) - min(q[1] for q in pts)) > 1.5 * (max(q[0] for q in pts) - min(q[0] for q in pts))]
    if not result:
        return result, False
    base = ocr_weight(result)
    letters = sum(len(t.strip()) for _, t, _ in result)
    upside_down = False
    if len(tall) * 2 > len(result):
        angles = (90, -90)
    else:
        if len(result) < 3 or letters < 20:
            return result, False
        flipped = getattr(engine, 'flipped', None)
        upside_down = flipped is not None and flipped > .5
        if base / letters >= .88:
            return (reverse_reading(result, path), True) if upside_down else (deskewed(engine, path, result, 0), False)
        angles = (180,)
    from PIL import Image
    best, turned, quarter = (base * (1 if len(angles) == 2 or upside_down else 1.25), result, 0), False, len(angles) == 2
    options = []
    with Image.open(path) as picture:
        for angle in angles:
            turned_path = f'{path}.turned{angle}.png'
            picture.rotate(angle, expand=True).save(turned_path)
            try:
                again, _ = engine(turned_path)
                options.append((angle, again, getattr(engine, 'flipped', None)))
            finally:
                Path(turned_path).unlink(missing_ok=True)
    if quarter:
        # The engine reads sideways text almost as well as upright text, so both quarter turns read about the
        # same; the right one is the one whose lines it does not have to flip, then the better reading.
        options = [o for o in options if ocr_weight(o[1]) >= .9 * base]
        options.sort(key=lambda o: ((o[2] if o[2] is not None else 0) > .5, -ocr_weight(o[1])))
        if options and (options[0][2] is None or options[0][2] <= .5 or len(options) == 1):
            best, turned = (0, options[0][1], options[0][0]), True
    else:
        for angle, again, _ in options:
            if ocr_weight(again) > best[0]:
                best, turned = (ocr_weight(again), again, angle), True
    if upside_down and not turned:
        return reverse_reading(result, path), True
    return deskewed(engine, path, best[1], best[2] if turned else 0), turned


# A second OCR pass costs about as much as the first; a dense table turned 1.4 degrees already loses rows.
TILT_MINIMUM = 0.8


def skew_angle(result):
    """The tilt of level text in degrees, from the OCR boxes (0 when too little to tell).

    Positive when the text runs downhill to the right. Boxes of one line that stand far apart give the slope
    of the line itself (the height gained over the width crossed), which stays exact for small tilts where the
    top edge of a single box is rounded to whole pixels; with fewer than five such pairs the top edges of wide
    boxes of three characters or more are used.
    """
    boxes = []
    for points, text, _ in result or []:
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        if len(text.strip()) >= 2:
            boxes.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(ys) - min(ys), max(xs) - min(xs)))
    pairs = []
    for a in boxes:
        best = None
        for b in boxes:
            dx = b[0] - a[0]
            if dx > 4 * max(a[2], b[2]) and abs(b[1] - a[1]) < .6 * max(a[2], b[2]) + dx * .05:
                if best is None or abs(b[1] - a[1]) < abs(best[1] - a[1]):
                    best = b
        if best is not None:
            pairs.append(math.degrees(math.atan2(best[1] - a[1], best[0] - a[0])))
    if len(pairs) >= 5:
        return median(pairs)
    angles = []
    for points, text, _ in result or []:
        (x0, y0), (x1, y1) = points[0], points[1]
        if len(text.strip()) >= 3 and x1 - x0 > 1.5 * abs(points[3][1] - y0):
            angles.append(math.degrees(math.atan2(y1 - y0, x1 - x0)))
    return median(angles) if len(angles) >= 5 else 0.0


def deskewed(engine, path, result, turn):
    """The OCR result of a picture whose text is tilted by 0.8 to 25 degrees, read again with the tilt taken out.

    Tilted lines are not at one height across the page, so rows of a table fall out of order. The tilt is
    measured on the boxes of the reading already made, and the read again picture is kept only when its
    reading is at least as confident and its boxes are level to within half a degree.
    """
    tilt = skew_angle(result)
    if not TILT_MINIMUM <= abs(tilt) <= 25:
        return result
    from PIL import Image
    straight = f'{path}.straight.png'
    with Image.open(path) as picture:
        picture.convert('RGB').rotate(turn + tilt, Image.BICUBIC, expand=True, fillcolor=(255, 255, 255)).save(straight)
    try:
        again, _ = engine(straight)
    finally:
        Path(straight).unlink(missing_ok=True)
    if ocr_weight(again) >= .95 * ocr_weight(result) and abs(skew_angle(again)) < min(abs(tilt), .5 + abs(tilt) / 3):
        return again
    return result


def ocr_in_reading_order(result):
    """OCR (box, text, score) results in reading order: each text column read whole, a table's rows kept level.

    The page is cut where empty space runs across it: a gap between columns (read one after the other), or a gap
    between stretches (title, body, footer). Neighbouring columns that hold only short entries (numbers, labels)
    are one table and are read row by row. Boxes at the same height join into one line. A page with a single
    column comes back as it was.
    """
    result = list(result or [])
    if len(result) < 8:
        return result
    boxes = []
    for entry in result:
        xs, ys = [p[0] for p in entry[0]], [p[1] for p in entry[0]]
        boxes.append((min(xs), min(ys), max(xs), max(ys), entry))
    width = max(b[2] for b in boxes) - min(b[0] for b in boxes)
    if width <= 0:
        return result
    gap = max(2, .003 * width)
    ordered = []

    def cuts(group, low, high, minimum):
        spans = sorted((b[low], b[high]) for b in group)
        end, found = spans[0][1], []
        for start, stop in spans[1:]:
            if start - end >= minimum:
                found.append((end + start) / 2)
            end = max(end, stop)
        return found

    def rows(group):
        group = sorted(group, key=lambda b: (b[1] + b[3]) / 2)
        lines = []
        for b in group:
            centre, height = (b[1] + b[3]) / 2, b[3] - b[1]
            if lines and abs(centre - lines[-1]['centre']) <= .5 * max(height, lines[-1]['height']):
                lines[-1]['boxes'].append(b)
                lines[-1]['centre'] = sum((x[1] + x[3]) / 2 for x in lines[-1]['boxes']) / len(lines[-1]['boxes'])
            else:
                lines.append({'centre': centre, 'height': height, 'boxes': [b]})
        for line in lines:
            line = sorted(line['boxes'], key=lambda b: b[0])
            if len(line) == 1:
                ordered.append(line[0][4])
                continue
            x0, y0 = min(b[0] for b in line), min(b[1] for b in line)
            x1, y1 = max(b[2] for b in line), max(b[3] for b in line)
            ordered.append(([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], ' '.join(b[4][1] for b in line),
                            min(float(b[4][2]) for b in line)))

    def short(band):
        return sum(len(b[4][1].split()) <= 2 for b in band) >= .8 * len(band)

    def read(group, depth=0):
        if len(group) < 2 or depth > 8:
            rows(group)
            return
        found = cuts(group, 0, 2, gap)
        if found:
            bands = [[] for _ in range(len(found) + 1)]
            for b in group:
                bands[sum(b[0] > c for c in found)].append(b)
            blocks = []
            for band in bands:
                if blocks and short(band) and short(blocks[-1]):
                    blocks[-1].extend(band)
                else:
                    blocks.append(list(band))
            for block in blocks:
                if short(block):
                    rows(block)
                else:
                    read(block, depth + 1)
            return
        found = cuts(group, 1, 3, 1)
        if found:
            bands = [[] for _ in range(len(found) + 1)]
            for b in group:
                bands[sum((b[1] + b[3]) / 2 > c for c in found)].append(b)
            # Lines of one column section are separate stretches when the columns' lines are level;
            # keep such a section whole so its columns are read one after the other.
            sections = []
            for band in bands:
                if sections and cuts(band, 0, 2, gap) and cuts(sections[-1], 0, 2, gap) \
                        and cuts(sections[-1] + band, 0, 2, gap):
                    sections[-1] = sections[-1] + band
                else:
                    sections.append(band)
            for section in sections:
                read(section, depth + 1)
            return
        rows(group)

    read(boxes)
    return ordered


def ocr_entries(result, covered=None):
    """RapidOCR output as [{'text', 'score'}], with low-confidence and symbol-only lines dropped."""
    boxes = []
    for points, text, score in result or []:
        if float(score) >= OCR_MINIMUM and re.search(r'\w\w|\d', text):
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            if covered and covered(min(xs), min(ys), max(xs), max(ys)):
                continue
            boxes.append((min(xs), min(ys), max(xs), max(ys), {'text': text, 'score': round(float(score), 2)}))
    return reading_order(boxes)[0] if boxes else []  # columns inside a picture are read one at a time


# ---- Chart labels -------------------------------------------------------------------------------------------
# A chart's text is scattered by the extractors: axis values, category names, value labels and legend entries come
# out in one jumbled run. These functions sort the labels of one chart by their place and list each kind apart.
NUMBER = re.compile(r'^[(\[]?[-\u2212+]?[$\u00a3\u20ac]?\d[\d,]*(?:\.\d+)?\s?(?:%|[kKmMbB]n?)?[)\]]?$')


def is_number(text):
    return bool(NUMBER.match(text.strip()))


def label_runs(words):
    """Join words of one line that sit close together into labels: [(x0, y0, x1, y1, text)]."""
    rows = {}
    for w in words:
        rows.setdefault(w[5:7], []).append(w)
    labels = []
    for row in rows.values():
        row.sort(key=lambda w: w[0])
        run = [row[0]]
        for w in row[1:]:
            height = max(w[3] - w[1], run[-1][3] - run[-1][1])
            if w[0] - run[-1][2] <= .7 * height:
                run.append(w)
            else:
                labels.append(run)
                run = [w]
        labels.append(run)
    return [(min(w[0] for w in r), min(w[1] for w in r), max(w[2] for w in r), max(w[3] for w in r),
             ' '.join(w[4] for w in r)) for r in labels]


def chart_roles(labels, plot=None, swatches=(), bars=()):
    """Sort one chart's labels (x0, y0, x1, y1, text) by role; None when they do not form a chart.

    plot is the plot area (x0, y0, x1, y1) where known; swatches are (box, colour) of small filled squares, bars
    are (box, colour) of the drawn bars. Without a plot area it is estimated from the labels alone.
    """
    labels = [l for l in labels if l[4].strip()]
    if len(labels) < 4:
        return None
    size = median(l[3] - l[1] for l in labels)
    numbers = [l for l in labels if is_number(l[4])]

    def column(items):
        """The largest group of labels whose right edges line up: ticks of a vertical axis."""
        best = []
        for anchor in items:
            group = [l for l in items if abs(l[2] - anchor[2]) <= .6 * size]
            if len(group) > len(best):
                best = group
        return sorted(best, key=lambda l: l[1])

    ticks = column(numbers)
    # Rows of three or more labels level with each other, three times over, make a table, not a chart.
    heights = Counter(round((l[1] + l[3]) / 2 / max(size, 1)) for l in labels)
    if sum(count >= 3 for count in heights.values()) >= 3:
        return None
    if plot is None and len(ticks) < 3:
        return None
    if len(ticks) < 3 or any(b[1] - a[3] > 8 * size for a, b in zip(ticks, ticks[1:])):
        ticks = []
        if plot is None:  # widely spaced numbers and no drawn plot: nothing to measure a chart from
            return None
    left = plot[0] if plot else max(l[2] for l in ticks) + .4 * size
    if plot:
        ticks = [l for l in column([l for l in numbers if l[2] <= left + .5 * size]) if len(l[4]) < 14]
        if len(ticks) < 2:
            ticks = []
    rest = [l for l in labels if l not in ticks]
    # The row just under the plot: category names (or the values of a horizontal axis).
    if plot:
        bottom = plot[3]
    else:
        ys = sorted({round((l[1] + l[3]) / 2) for l in rest if l[1] >= ticks[-1][3] - size})
        bottom = ticks[-1][3] if ticks else min(l[1] for l in rest)
        rows = [r for r in ys if sum(abs((l[1] + l[3]) / 2 - r) <= .5 * size for l in rest) >= 3]
        if rows:
            bottom = min(rows) - size
    below = sorted([l for l in rest if l[1] >= bottom - .2 * size and l[0] >= left - 2 * size], key=lambda l: l[1])
    row = []
    if below:
        first = below[0]
        row = sorted([l for l in below if abs((l[1] + l[3]) / 2 - (first[1] + first[3]) / 2) <= .6 * size],
                     key=lambda l: l[0])
    if len(row) < 2:
        row = []
    rest = [l for l in rest if l not in row]
    # Legend entries: a label with a small filled square just before it.
    legend = []
    for l in rest:
        for box, colour in swatches:
            if 0 <= l[0] - box[2] <= 1.5 * size and abs((box[1] + box[3]) / 2 - (l[1] + l[3]) / 2) <= size:
                legend.append((l, colour))
                break
    rest = [l for l in rest if l not in [x[0] for x in legend]]
    # The tallest bar's value label sits above the bar, so the top of the area reaches a label and a gap higher.
    top = plot[1] - 2.5 * size if plot else (ticks[0][1] - size if ticks else min(l[1] for l in rest))
    right = plot[2] + size if plot else max([l[2] for l in row] + [left + 1])
    inside = [l for l in rest if is_number(l[4]) and l[0] >= left - .5 * size and l[2] <= right + size
              and top <= l[1] and l[3] <= (bottom + .5 * size)]
    rest = [l for l in rest if l not in inside]
    if not (ticks or row) or not (row or inside):
        return None
    rest = sorted(rest, key=lambda l: (l[1], l[0]))
    sentence = lambda l: len(l[4].split()) > 4 or len(l[4]) > 40  # prose, a caption or a title, not a chart label
    return {'ticks': ticks, 'row': row, 'values': sorted(inside, key=lambda l: (l[0], l[1])),
            'legend': legend, 'other': [l for l in rest if not sentence(l)], 'prose': [l for l in rest if sentence(l)],
            'bars': bars, 'size': size}


def colour_close(a, b):
    return a is not None and b is not None and all(abs(x - y) <= .06 for x, y in zip(a, b))


def chart_lines(roles):
    """The roles of one chart as lines of text, each kind of label on its own."""
    lines = []
    text = lambda items: ', '.join(l[4] for l in items)
    if roles['legend']:
        lines.append('- ' + 'Legend (series): ' + '; '.join(l[4] for l, _ in roles['legend']))
    if roles['ticks']:
        lines.append('- ' + 'Vertical axis values, top to bottom: ' + text(roles['ticks']))
    row = roles['row']
    if row:
        lines.append('- Horizontal axis labels, left to right: ' + text(row))
    values = roles['values']
    if values:
        lines.append('- ' + 'Value labels on the chart, left to right: ' + text(values))
        if row and (roles['bars'] or not all(is_number(l[4]) for l in row) or all(re.fullmatch(r'(19|20)\d\d', l[4]) for l in row)):
            half = max((b[0] - a[2]) for a, b in zip(row, row[1:])) / 2 + roles['size'] if len(row) > 1 else 1e9
            groups = {}
            for v in values:
                mid = (v[0] + v[2]) / 2
                near = min(row, key=lambda l: abs((l[0] + l[2]) / 2 - mid))
                if abs((near[0] + near[2]) / 2 - mid) <= 2 * half:
                    groups.setdefault(near[4], []).append(v)
            if sum(len(g) for g in groups.values()) == len(values):
                for name in [l[4] for l in row if l[4] in groups]:
                    parts = []
                    for v in groups[name]:
                        series = None
                        for box, colour in roles['bars']:
                            if box[0] - 1 <= (v[0] + v[2]) / 2 <= box[2] + 1:
                                for l, swatch in roles['legend']:
                                    if colour_close(colour, swatch):
                                        series = l[4]
                                break
                        parts.append(f'{series}: {v[4]}' if series else v[4])
                    lines.append(f'  - {name}: ' + ', '.join(parts))
    if roles['other']:
        lines.append('- ' + 'Other chart text: ' + '; '.join(l[4] for l in roles['other']))
    return lines


def chart_scale(group, lines, numbers):
    """True when the bars of a group stand on a shown scale: an axis line, a column of axis values, or value labels."""
    boxes = [b[0] for b in group]
    base = max(b.y1 for b in boxes)
    x0, x1, tall = min(b.x0 for b in boxes), max(b.x1 for b in boxes), max(b.height for b in boxes)
    if any(abs(l[1] - base) <= 3 and abs(l[3] - base) <= 3 and l[0] <= x0 + 6 and l[2] >= x1 - 6 for l in lines):
        return True
    if any(abs(l[0] - l[2]) <= 1 and l[0] <= x0 + 1 and abs(l[3] - base) <= 3 and l[3] - l[1] >= .5 * tall for l in lines):
        return True
    column = [w for w in numbers if w[2] <= x0 and x0 - w[2] <= 40 and base - tall - 10 <= (w[1] + w[3]) / 2 <= base + 6]
    if len(column) >= 3 and max(w[2] for w in column) - min(w[2] for w in column) <= 12:
        return True
    labelled = sum(any(abs((w[0] + w[2]) / 2 - (b.x0 + b.x1) / 2) <= b.width / 2 + 2 and 0 <= b.y0 - w[3] <= 16 for w in numbers)
                   for b in boxes)
    return labelled >= .8 * len(boxes)


def powers_of_ten(page, labels):
    """Axis labels such as 10 with a raised 3 (read as 103) written as 10^3, so a log scale is not read as 103."""
    chars = None
    out = []
    for l in labels:
        text = l[4]
        if re.fullmatch(r'10\d{1,2}', text):
            chars = math_chars(page) if chars is None else chars
            box = pdfengine.Rect(l[0] - 1, l[1] - 1, l[2] + 1, l[3] + 1)
            inside = sorted((c for c in chars if box.contains(centre(c[0])) and c[1].strip()), key=lambda c: c[0].x0)
            if len(inside) == len(text) and inside[2][2] < .8 * inside[0][2] and inside[2][3][1] < inside[0][3][1] - .15 * inside[0][2]:
                text = '10^' + text[2:]
        out.append((*l[:4], text))
    return out


def chart_regions(page):
    """Plot areas on the page: (plot box, swatches, bars), found from vertical bars on a common base or an axis pair."""
    fills, lines, offpage = [], [], []
    area = page.rect.width * page.rect.height
    for d in page.get_drawings():
        rect = d['rect']
        if rect.height > 3 * page.rect.height and rect.width < page.rect.width and d.get('fill') is not None:
            offpage += [(i[1], tuple(d['fill'])) for i in d['items'] if i[0] == 're']
            continue
        if rect.width * rect.height > .5 * area:
            continue
        for item in d['items']:
            if item[0] == 're' and d.get('fill') is not None and d['fill'] != (1, 1, 1):
                box = item[1]
                if box.width * box.height <= .5 * area:
                    fills.append((box, tuple(d['fill'])))
            elif item[0] == 'l':
                a, b = item[1], item[2]
                lines.append((min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)))
    # A bar that runs far off the page (a bar on a log scale starts below the plot) ends on the axis line under its top.
    for box, colour in offpage:
        floors = [l[1] for l in lines if abs(l[1] - l[3]) <= .5 and l[0] <= box.x0 + 1 and l[2] >= box.x1 - 1 and l[1] > box.y0 + 1]
        if floors:
            fills.append((pdfengine.Rect(box.x0, box.y0, box.x1, min(floors)), colour))
    numbers = [w for w in page_words(page) if is_number(w[4])]
    bars, swatches = [], []
    for box, colour in fills:
        if 9 <= box.width <= 80 and box.height >= 3 and not (box.width <= 14 and box.height <= 14):
            bars.append((box, colour))
        elif box.width <= 14 and box.height <= 14:
            swatches.append((box, colour))
    found = []
    # Vertical bars: three or more with one base line and similar widths.
    by_base = {}
    for box, colour in bars:
        by_base.setdefault(round(box.y1 / 2), []).append((box, colour))
    for group in by_base.values():
        group.sort(key=lambda b: b[0].x0)
        heights = [b[0].height for b in group]
        # Bars of one chart share a width and stand on one scale, shown by an axis line along the base or up the
        # side, a column of axis values to the left, or a value label over each bar. Boxes with none of these
        # (numbered steps, rating badges, a taller box from wrapped text) are not bars, however their heights differ.
        if (len(group) >= 3 and max(b[0].width for b in group) <= 1.25 * min(b[0].width for b in group)
                and chart_scale(group, lines, numbers)):
            found.append(group)
    regions = []
    for group in found:
        base = max(b[0].y1 for b in group)
        x0, x1 = min(b[0].x0 for b in group), max(b[0].x1 for b in group)
        top = min(b[0].y0 for b in group)
        # An axis line along the base, and one up its left side, widen the plot area.
        for l in lines:
            if abs(l[1] - base) <= 3 and abs(l[3] - base) <= 3 and l[0] <= x0 + 6 and l[2] >= x1 - 6:
                x0, x1 = min(x0, l[0]), max(x1, l[2])
        for l in lines:
            if abs(l[0] - l[2]) <= 1 and l[0] <= x0 + 1 and abs(l[3] - base) <= 3:
                x0, top = min(x0, l[0]), min(top, l[1])
        regions.append(((x0, top, x1, base), group))
    return regions, swatches


def chart_labels(page, tables=()):
    """Lines listing each kind of label of every drawn bar chart on the page; [] when there is none."""
    regions, swatches = chart_regions(page)
    import vector_chart  # a line or scatter chart on a log scale has no bars; its plot box comes from its axes
    for box in vector_chart.log_plots(page):
        if not any(pdfengine.Rect(*box).intersects(pdfengine.Rect(*r[0])) for r in regions):
            regions.append((box, []))
    used = set().union(*(t['words'] for t in tables)) if tables else set()
    words = [w for w in page_words(page) if w[5:8] not in used]
    result = []
    for plot, bars in regions:
        zone = pdfengine.Rect(plot[0] - 70, plot[1] - 34, plot[2] + 130, plot[3] + 44)
        near = [w for w in words if zone.contains(pdfengine.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))]
        roles = chart_roles(label_runs(near), plot, [(tuple(b), c) for b, c in swatches if zone.intersects(b)],
                            [(tuple(b), c) for b, c in bars])
        if roles:
            roles['ticks'] = powers_of_ten(page, roles['ticks'])
            roles['legend'] = [x for x in roles['legend']]
            result.append(chart_lines(roles))
    return result


def unjustify_tables(content):
    """A fully justified paragraph whose wide word spaces were taken for column gaps comes out as a table: write each
    of its rows as one line again."""
    out, block = [], []
    for line in content.split('\n') + [None]:
        if line is not None and line.lstrip().startswith('|'):
            block.append(line)
            continue
        if block:
            rule = [bool(re.fullmatch(r'\s*\|(\s*:?-+:?\s*\|)+\s*', b)) for b in block]
            rows = [[c.strip() for c in re.split(r'(?<!\\)\|', b.strip().strip('|')) if c.strip()]
                    for b, r in zip(block, rule) if not r]
            out.extend([' '.join(row) for row in rows if row] if any(rule) and justified_prose(rows) else block)
            block = []
        if line is not None:
            out.append(line)
    return '\n'.join(out)


def columns_mixed(page, content):
    """True when the first reading cut a page set in columns into table cells: many neighbouring lines of its prose,
    as the page's own columns give them, are no longer neighbours in the reading."""
    if not column_parts(page.get_text('words'), page.rect.width):
        return False

    def bare(s):
        return re.sub(r'[^a-z0-9]', '', re.sub(r'<[^>]+>', '', s).lower())

    own = page_text(page, [])[0].splitlines()
    text = bare(content)
    pairs = [bare(a)[-14:] + bare(b)[:14] for a, b in zip(own, own[1:])
             if len(re.findall('[A-Za-z]{2,}', a)) >= 3 and len(re.findall('[A-Za-z]{2,}', b)) >= 3]
    return len(pairs) >= 20 and sum(pair not in text for pair in pairs) > .4 * len(pairs)


def parted_tables(content):
    """A blank line before a table that follows another directly: read as Markdown, the two were one table and the
    second one's heading a row of the first."""
    out = []
    for line in content.split('\n'):
        if re.fullmatch(r'\s*\|(\s*:?-{3,}:?\s*\|)+\s*', line) and len(out) > 1 and out[-2].lstrip().startswith('|'):
            out.insert(len(out) - 1, '')
        out.append(line)
    return '\n'.join(out)


def unframed_leftovers(content, tables):
    """A block of mostly empty pipe rows that repeats a smaller table found on the page is prose beside that table,
    which the first reader boxed together with it. Its rows are written as plain lines; no text is taken away.
    A block with no more columns than the found table is that table, badly split, and stays one."""
    if not tables:
        return content
    lines, out, at = content.split('\n'), [], 0
    while at < len(lines):
        end = at
        while end < len(lines) and lines[end].lstrip().startswith('|'):
            end += 1
        if end == at:
            out.append(lines[at])
            at += 1
            continue
        rows = [[c.strip() for c in re.split(r'(?<!\\)\|', line.strip().strip('|'))] for line in lines[at:end]
                if not re.fullmatch(r'[|\s:-]+', line.strip())]
        cells = [c for row in rows for c in row]
        width = max((len(row) for row in rows), default=0)
        known = {c.strip() for t in tables if len(t['header']) < width
                 for row in [t['header'], *t['rows']] for c in row if c.strip()}
        if width >= 5 and sum(not c for c in cells) >= .65 * len(cells) and sum(c in known for c in cells) >= 2:
            out += [' '.join(c for c in row if c) for row in rows if any(row)]
        else:
            out += lines[at:end]
        at = end
    return '\n'.join(out)


def drop_empty_tables(content, page_text=''):
    """Markdown tables that hold only a heading row (no data row) are not tables. The row is removed when its words
    stand elsewhere on the page too, and written as a plain line when they do not (the first line of a paragraph
    that the first reader took for a table's heading).

    A line the page prints more often than the rest of the text holds it is kept: its words standing somewhere
    in other lines do not make it written (a repeated line of a law or a form)."""
    lines = content.split('\n')
    out, i = [], 0
    bare = lambda i: (i + 1 < len(lines) and lines[i].lstrip().startswith('|')
                      and re.fullmatch(r'\s*\|(\s*:?-{3,}:?\s*\|)+\s*', lines[i + 1])
                      and not (i + 2 < len(lines) and lines[i + 2].lstrip().startswith('|')))
    elsewhere = None
    squash = lambda t: ' '.join(re.sub(r'\\(?=[^\w\s])', '', t).split())
    printed = squash(page_text)
    while i < len(lines):
        if bare(i):
            if elsewhere is None:
                elsewhere = words('\n'.join(line for line in lines if not line.lstrip().startswith('|')))
            heading = ' '.join(c.strip() for c in re.split(r'(?<!\\)\|', lines[i].strip().strip('|')) if c.strip())
            phrase = squash(heading)
            times = printed.count(phrase) if phrase else 0
            if times:
                written = squash(' '.join(line for line in [*out, *lines[i + 2:]] if not line.lstrip().startswith('|')))
                if written.count(phrase) < times:
                    out.append(heading)
            elif words(heading) - elsewhere:
                out.append(heading)
            i += 2
            while out and out[-1] == '' and i < len(lines) and lines[i] == '':
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return '\n'.join(out)


def drop_pie_ocr_lines(content):
    """With a pie block on the page, local OCR lines that pair a percentage with a name are dropped: the pie
    block pairs them by slice, and OCR pairings by reading order can contradict it."""
    if '- Kind: pie chart' not in content:
        return content
    names = {m.group(1).casefold() for m in re.finditer(r'^- (?!Kind)([^:\n]+): ', content.split('- Kind: pie chart', 1)[1], re.MULTILINE)}

    def clean(match):
        kept = [l for l in match.group(2).split('\n')
                if not (re.search(r'\d\s*%', l) and any(n in l.casefold() for n in names) or re.fullmatch(r'\s*\d+(\.\d+)?\s*%\s*', l))]
        return match.group(1) + '\n'.join(kept) if kept else ''
    return re.sub(r'(\n\n\[Local OCR; verify against page\]\n)((?:(?!\n\n).)*)', clean, content, flags=re.DOTALL)


def ocr_chart(result):
    """(lines listing the kinds of label in a charted picture read by OCR, prose lines beside it); ([], []) when not one."""
    labels = []
    for points, text, score in result or []:
        text = re.sub(r'^(\S+)\s+[-\u2013\u2014_|]$', r'\1', text.strip())  # a tick mark read as a dash after a value
        if float(score) >= CHART_OCR_MINIMUM and text:
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            labels.append((min(xs), min(ys), max(xs), max(ys), text))
    roles = chart_roles(labels)
    return (chart_lines(roles), [l[4] for l in roles['prose']]) if roles else ([], [])


NOTE_KINDS = (('speaker notes: ', 'speaker_notes'), ('comment: ', 'comment'), ('link: ', 'link'),
              ('Link destination: ', 'link'),
              ('underlined: ', 'underlined'))


PDF_COMMENT = re.compile(r'Annotation \([^)\n]*\): ')  # sticky notes, text boxes and commented markup in a PDF


def note_items(notes):
    """The note strings with a fixed kind each: speaker_notes, comment, link, underlined, hidden_slide or other."""
    items = []
    for note in notes:
        annotation = PDF_COMMENT.match(note)
        if annotation:
            kind, text = 'comment', note[annotation.end():]
        else:
            kind, text = next(((kind, note[len(prefix):]) for prefix, kind in NOTE_KINDS if note.startswith(prefix)),
                              ('hidden_slide' if note == 'hidden slide' else 'other', note))
        items.append({'kind': kind, 'text': text})
    return items


def record(number, text, tables, reasons, notes, ocr, markdown, extra_flags=()):
    codes = flag_codes(reasons)
    codes += [c for c in extra_flags if c not in codes]
    return {'page': number, 'text': text, 'tables': [{'id': f'p{number}-t{i}', 'header': t['header'], 'rows': t['rows']}
                                                 for i, t in enumerate(tables, 1)],
            'flags': codes, 'flag_details': flag_details(reasons, number), 'reasons': reasons, 'notes': notes, 'note_items': note_items(notes), 'ocr': ocr, 'markdown': markdown}
