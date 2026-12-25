"""Bars over symbols (the mean of X, "not A"), written into the text layer as a combining macron.

A bar is either a short drawn rule or a macron sign set over the letter. Both are lost when the text is read line by
line. The letters under a bar are found on the page, and the finished text is marked where the same words stand.
"""
import bisect
import re
import unicodedata

SIGNS = '¯ˉ‾'
MARK = '\u0304'
LIMIT = 600  # more rules than this are a drawing


def _rules(drawings):
    for drawing in drawings:
        colours = [c for c in (drawing.get('color'), drawing.get('fill')) if c is not None]
        if not any(min(c) < .9 for c in colours):
            continue
        for item in drawing['items']:
            if item[0] == 'l' and abs(item[1].y - item[2].y) < .5:
                left, right = sorted((item[1].x, item[2].x))
                yield left, right, (item[1].y + item[2].y) / 2
            elif item[0] == 're' and item[1].height <= 1.5 and item[1].width > item[1].height:
                yield item[1].x0, item[1].x1, (item[1].y0 + item[1].y1) / 2


def _isolated(rules, drawings):
    """The rules that stand alone: not a side of a box, root sign or chart, and not a dash of a dashed line."""
    ends = []
    for drawing in drawings:
        for item in drawing['items']:
            if item[0] == 'l' and abs(item[1].y - item[2].y) >= .5:
                ends += [(item[1].x, item[1].y), (item[2].x, item[2].y)]
    ends.sort()
    found = sorted(set(rules), key=lambda r: (round(r[2], 1), r[0]))
    dashes, run = set(), []
    for rule in found + [None]:
        if run and rule and abs(rule[2] - run[-1][2]) < .3 and abs(rule[1] - rule[0] - run[-1][1] + run[-1][0]) < .3 \
                and rule[0] - run[-1][1] < 2 * (rule[1] - rule[0]):
            run.append(rule)
            continue
        if len(run) > 2:
            dashes.update(run)
        run = [rule]
    result = []
    for left, right, y in found:
        if (left, right, y) not in dashes and not any(
                abs(py - y) < 1.5 for x in (left, right)
                for px, py in ends[bisect.bisect_left(ends, (x - 1.5,)):bisect.bisect_right(ends, (x + 1.5,))]):
            result.append((left, right, y))
    return result


def _level(char):
    return char.ink is not None and abs(char.dir[0] - 1) < .01


def _under(letters, left, right, y):
    """The one to three letters or figures that a rule at height y stands right over, or []."""
    found = sorted((c for c in letters if left - 1 <= (c.ink[0] + c.ink[2]) / 2 <= right + 1
                    and -.08 * c.size <= c.ink[1] - y <= .36 * c.size), key=lambda c: c.ink[0])
    if not 1 <= len(found) <= 3 or max(c.y for c in found) - min(c.y for c in found) > .1 * found[0].size:
        return []
    size = found[0].size
    slack = .3 * size  # a slanted letter's bar is set a little to the right of it
    if not (left >= found[0].ink[0] - slack and right <= found[-1].ink[2] + slack):
        return []
    # A bar is as wide as the room its letters take; a total's or column head's line is padded out to its cell.
    if left < min(c.x for c in found) - .2 * size or right > max(c.x + c.advance for c in found) + .2 * size:
        return []
    return found


def _divides(chars, under, left, right, y):
    """True when the rule has text of its own above it (a fraction), or underlines the line above."""
    size = under[0].size
    above = [c for c in chars if c.c.strip() and c.x < right and c.x + c.advance > left and y - .8 * size < c.y <= y
             and c not in under]
    if not above:
        return False
    if any(y - c.y < .25 * c.size for c in above):
        return True
    # A numerator stays within its rule; a line of text above runs on past it.
    row = [c for c in chars if c.c.strip() and abs(c.y - above[0].y) < .1 * size]
    return not any(-.6 * size < left - (c.x + c.advance) < .6 * size and c.x < left - 1
                   or -.6 * size < c.x - right < .6 * size and c.x + c.advance > right + 1 for c in row)


def _in_word(letters, under):
    """True when the letters are a piece of a longer word: the rule over them is a link's or a box's, not a bar."""
    size = under[0].size
    row = sorted((c for c in letters if abs(c.y - under[0].y) < .1 * size), key=lambda c: c.x)
    first, last = row.index(under[0]), row.index(under[-1])
    before, after = first, last
    while before and row[before].x - row[before - 1].x - row[before - 1].advance < .12 * size:
        before -= 1
    while after + 1 < len(row) and row[after + 1].x - row[after].x - row[after].advance < .12 * size:
        after += 1
    extra = (first - before) + (after - last)
    return extra > 1 or extra == 1 and len(under) > 1


def _whole_number(letters, under):
    """True for two or three figures with no figure just before them: a total under its line. The barred figures of a
    recurring decimal follow the figures that do not recur."""
    first = under[0]
    return len(under) > 1 and all(c.c.isdigit() for c in under) and not any(
        c.c.isdigit() and abs(c.y - first.y) < .1 * first.size and -.1 * first.size < first.x - c.x - c.advance < .5 * first.size
        for c in letters)


def _root_line(chars, left, y):
    """True when the rule runs on from a sign that ends at its left end and reaches up to it: the top of a root."""
    return any((not c.c.isalnum() and c.c not in '([{' or c.font.upper().startswith('CMEX')) and abs(left - c.x - c.advance) <= 3 and c.ink and c.ink[1] - 2 <= y <= c.ink[3]
               or c.c == '√' and abs(left - c.x - c.advance) <= 3 and abs(c.y - y) < 1.5 * c.size for c in chars)


def barred(chars, drawings):
    """The ids of the letters that stand under a bar. drawings is called for the page's drawn paths."""
    letters = [c for c in chars if c.c.isalnum() and len(c.c) == 1 and _level(c)]
    if not letters:
        return set()
    marked = set()
    for sign in chars:
        if sign.c in SIGNS and _level(sign):
            marked.update(map(id, _under(letters, sign.ink[0], sign.ink[2], (sign.ink[1] + sign.ink[3]) / 2)))
    paths = drawings()
    rules = list(_rules(paths))
    if len(rules) <= LIMIT:
        widest = max(c.size for c in letters)
        for left, right, y in _isolated(rules, paths):
            if not 2 <= right - left <= 3 * widest or _root_line(chars, left, y):
                continue
            under = _under(letters, left, right, y)
            if under and not _whole_number(letters, under) and not _in_word(letters, under) and not _divides(chars, under, left, right, y):
                marked.update(map(id, under))
    return marked


# what a reading may add to or leave out of the page's own characters: spaces, Markdown signs, script tags, the bars
SKIPPED = re.compile(r'</?su[pb]>|[\\\s*_|#`^{}¯ˉ‾\u0304\u0305]')
WINDOWS = ((8, 8), (8, 2), (2, 8), (8, 0), (0, 8), (4, 4), (4, 0), (0, 4), (2, 2))


def _bare(text):
    """(the text without what a reading may change, where each of its characters stands in text)."""
    keep, start = [], 0
    for found in SKIPPED.finditer(text):
        keep.extend(range(start, found.start()))
        start = found.end()
    keep.extend(range(start, len(text)))
    return ''.join(text[i] for i in keep), keep


def _starts(text, part):
    at = text.find(part)
    while at >= 0:
        yield at
        at = text.find(part, at + 1)


def lines_with_bars(page):
    """The page's characters in drawing order as one bare string, and the places in it that carry a bar."""
    chars = [c for c, mode, _ in page._chars() if mode not in (3, 7)]
    under = barred(chars, page.get_drawings)
    text, marks, breaks = [], set(), [0]
    previous = None
    for c in chars:
        if previous is not None and (abs(c.y - previous.y) > .6 * previous.size or c.x < previous.x - previous.size):
            breaks.append(len(text))
        bare = SKIPPED.sub('', c.c)
        if bare:
            previous = c
            if id(c) in under:
                marks.add(len(text))
            text.extend(bare)
    return ''.join(text), marks, breaks + [len(text)]


def restore(content, page):
    """content with a macron after each letter that the page shows under a bar.

    A letter is marked where its own line, or failing that the characters round it, are found in content, and only if
    every place on the page with those characters has the bar too and content holds no more places than the page does:
    an X without one is never given one. The page's text and each note under it are looked through apart, as a note
    may repeat what the text says.
    """
    text, marks, breaks = lines_with_bars(page)
    if not marks:
        return content
    return '\n\n['.join(_marked(part, text, marks, breaks) for part in content.split('\n\n['))


def _marked(content, text, marks, breaks):
    bare, where = _bare(content)
    targets = set()
    for mark in sorted(marks):
        start = max(b for b in breaks if b <= mark)
        end = min(b for b in breaks if b > mark)
        for left, right in ((mark - start, end - mark - 1),) + WINDOWS:
            a, b = max(start, mark - left), min(end, mark + right + 1)
            part, offset = text[a:b], mark - a
            places = list(_starts(text, part))
            if len(part) < 3 or len(part) < 4 and (a, b) != (start, end) or not all(at + offset in marks for at in places):
                continue
            found = [at + offset for at in _starts(bare, part)]
            if found:
                if len(found) <= len(places):
                    targets.update(found)
                break
    for target in sorted(targets, reverse=True):
        at = where[target]
        letter, rest = content[at], content[at + 1:]
        if rest[:1] in ('\u0304', '\u0305') or unicodedata.decomposition(letter).endswith('0304'):
            continue  # the text already has it
        if rest[:1] and rest[0] in SIGNS:
            rest = rest[1:]
        before = content[:at]
        if before[-1:] and before[-1] in SIGNS:
            before = before[:-1]
        content = before + unicodedata.normalize('NFC', letter + MARK) + rest
    return content
