"""Displayed equations read as whole lines from the positions of their characters.

A page's characters are grouped into stacked fractions (a drawn bar with a line above and below it),
roots (a radical sign with a rule over its radicand), sums, products and limits with limits printed
above or below, and overbars. Each group is read by the same method, so fractions nest inside roots,
sums and other fractions. What is left on a line is written left to right, with raised and lowered
small characters as ^{...} and _{...}.
"""
import copy
import re
from collections import Counter
import unicodedata
from bisect import bisect_left, bisect_right
from statistics import median

import structure

OPERATORS = set(structure.OPERATORS)
LIMIT_WORDS = ('lim', 'max', 'min', 'sup', 'inf', 'argmax', 'argmin', 'limsup', 'liminf')
RELATIONS = set('=≈≤≥<>≠∝≡←→⇒⇔≪≫∈≃≅∼~')
FUNCTIONS = {'exp', 'log', 'sin', 'cos', 'tan', 'softmax', 'max', 'min', 'lim', 'sup', 'inf', 'ln', 'det', 'argmax',
             'argmin', 'clip', 'Var', 'Cov', 'tanh', 'sigmoid', 'relu', 'diag', 'tr', 'rank', 'sign', 'Attention',
             'MultiHead', 'head', 'LayerNorm', 'BN', 'ReLU', 'KL', 'dim', 'data', 'old', 'model', 'simple', 'CLIP'}
# codes the extractor reads wrongly: (in TeX's large-symbol font, code) -> sign
FIXES = {(True, 'h'): '[', (True, 'i'): ']', (False, 'ǫ'): 'ϵ'}
ATOM = re.compile(r'(?:[^\s+\-−±∓=<>≤≥≈←→⇒·×,;:|]|\([^()]*\)|\[[^\[\]]*\])+')


class Chars(list):
    """The characters of a page, with the boxes of the tall-bracket pieces that were left out."""
    dropped = ()
    pieces = ()  # (sign, box, size) of each piece of a tall round or square bracket, which add_tall_brackets joins again


TALL_PIECES = {**{c: '(' for c in '\uf8eb\uf8ec\uf8ed'}, **{c: '[' for c in '\uf8ee\uf8ef\uf8f0'},
               **{c: ')' for c in '\uf8f6\uf8f7\uf8f8'}, **{c: ']' for c in '\uf8f9\uf8fa\uf8fb'}}


class Ch:
    """One character or one already-read group, with its box and baseline."""
    __slots__ = ('x0', 'x1', 'top', 'bottom', 'base', 'size', 'text', 'piece', 'floating', 'font', 'texty')

    def __init__(self, x0, x1, top, bottom, base, size, text, piece=False):
        self.x0, self.x1, self.top, self.bottom, self.base, self.size, self.text, self.piece = \
            x0, x1, top, bottom, base, size, text, piece
        self.floating = False
        self.font = ''
        self.texty = 0

    @property
    def mid(self):
        return (self.x0 + self.x1) / 2


def joined(chars):
    """A macron, hat or tilde glyph that sits on its letter's own baseline (TeX's bar over a letter) is joined to that letter."""
    marks = [c for c in chars if c[1] in structure.ACCENTS]
    gone = set()
    out = list(chars)
    for mark in marks:
        centre = (mark[0].x0 + mark[0].x1) / 2
        under = [(k, c) for k, c in enumerate(out) if c is not mark and len(c[1]) == 1 and c[1].isalpha() and c[0].x0 - 1 <= centre <= c[0].x1 + 1
                 and abs(c[3][1] - mark[3][1]) <= .3 * c[2] and k not in gone]
        if under:
            k, letter = min(under, key=lambda kc: abs((kc[1][0].x0 + kc[1][0].x1) / 2 - centre))
            out[k] = (letter[0], unicodedata.normalize('NFC', letter[1] + structure.ACCENTS[mark[1]]), letter[2], letter[3])
            gone.add(id(mark))
    return [c for c in out if id(c) not in gone]


def stacked_pieces(chars, big):
    """A tall single or double bar of TeX's large-symbol font arrives as two glyphs of the same code, one above the
    other: keep one sign spanning both, so a norm reads as one bar on each side."""
    out, placed = [], set()
    for item in chars:
        r, v, s, o = item
        # only a tall bar looks for its other half: asking this of every glyph pair made full pages slow
        twin = next((k for k in out if id(k) in big and k[1] == v and abs(k[0].x0 - r.x0) < 1
                     and k[0].y0 - 1 <= r.y1 and r.y0 <= k[0].y1 + 1), None) if id(item) in big and v in '|‖' else None
        if twin is None:
            out.append(item)
            continue
        box = structure.pdfengine.Rect(twin[0].x0, min(twin[0].y0, r.y0), twin[0].x1, max(twin[0].y1, r.y1))
        # a tall bar's lower end sits about a quarter em under the line's baseline, so it needs no settling
        merged = (box, v, s, (0, max(twin[3][1], o[1]) - .5))
        out[out.index(twin)] = merged
        big.discard(id(twin))
        placed.add(id(merged))
    return out, placed


def page_chars(page):
    chars, big, fonts, dropped, pieces = [], set(), {}, [], []
    inks, inked = {}, []  # outline boxes of the large operators
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            if abs(line['dir'][0] - 1) > .01 or abs(line['dir'][1]) > .01:
                continue
            for span in line['spans']:
                radical = span['font'].upper().startswith(('CMSY', 'CMEX'))
                for c in span.get('chars', []):
                    if not c['c'].strip() and not (c['c'] in '\t\n\x0b\x0c\r' and structure.large_symbol_font(span['font'])):
                        continue  # a space; code 0x0d of TeX's large-symbol font is a double bar, but arrives as a carriage return
                    value = '√' if radical and (c['c'] == 'p' or c['c'] in 'qrs' and 'CMEX' in span['font'].upper()) else structure.large_symbol(span['font'], c['c'])
                    value = FIXES.get((structure.large_symbol_font(span['font']), value), value)
                    if structure.large_symbol_font(span['font']) and value == c['c'] and (value < ' ' or '\ue000' <= value <= '\uf8ff'):
                        ink = c.get('ink')
                        dropped.append(structure.pdfengine.Rect((c['bbox'][0], ink[1], c['bbox'][2], ink[3]) if ink else c['bbox']))  # the height of the piece's own outline
                        if value in TALL_PIECES:
                            pieces.append((TALL_PIECES[value], dropped[-1], span['size']))
                        continue  # a piece of a tall bracket
                    b = c['bbox']
                    if structure.large_symbol_font(span['font']) and c.get('ink') and value in OPERATORS:
                        inked.append(c['ink'])
                    elif structure.large_symbol_font(span['font']) and c.get('ink'):
                        b = (b[0], c['ink'][1], b[2], c['ink'][3])  # a big sign hangs far below its font's box (sum, integral, tall bracket): its own outline gives the height
                    item = (structure.pdfengine.Rect(b), value, span['size'], c['origin'])
                    if inked and value in OPERATORS:
                        inks[id(item)] = inked.pop()
                    fonts[(round(b[0], 1), round(c['origin'][1], 1))] = span['font']
                    chars.append(item)
                    if structure.large_symbol_font(span['font']) and value != '√':
                        big.add(id(item))
    chars, placed = stacked_pieces(chars, big)
    out = []
    for item in joined(structure.joined_accents(chars)):
        r, v, s, o = item
        ch = Ch(r.x0, r.x1, r.y0, r.y1, o[1], s, v)
        ch.floating = id(item) in big and id(item) not in placed
        if ch.floating and id(item) in inks:
            # TeX centres a large operator on the math axis (a quarter of its size above the baseline): its outline gives the baseline
            ink = inks[id(item)]
            ch.x0, ch.x1, ch.top, ch.bottom = ink[0], ink[2], ink[1], ink[3]  # (the font's own width is often missing for these signs)
            ch.base = (ink[1] + ink[3]) / 2 + .25 * s
            ch.floating = False
        ch.font = fonts.get((round(r.x0, 1), round(o[1], 1)), '')
        if ch.text in OPERATORS and ch.text not in '∫∮' and ch.x1 - ch.x0 < .9 * s and ch.floating:
            ch.x1 = ch.x0 + 1.05 * s  # a sign whose font lacks widths: the printed sign is about an em wide
        if ch.text == '√' and ch.x1 - ch.x0 < .7 * s:
            ch.x1 = ch.x0 + .83 * s  # a radical sign whose font lacks widths: it is about 0.83 em wide, and the rule starts at its edge
        out.append(ch)
    result = Chars(out)
    result.dropped = dropped
    result.pieces = pieces
    return result


def words_left(items):
    """How many letters of text fonts among items are not part of a function name: a piece with such letters holds words."""
    letters = ''.join(c.text for c in sorted((c for c in items if not c.piece and c.text.isalpha() and not c.font.upper().startswith(MATH_FONTS)
                                              and not ITALIC.search(c.font) and c.text.isascii()), key=lambda c: (c.x0)))
    for name in sorted(KNOWN_WORDS, key=len, reverse=True):
        letters = letters.replace(name, '')
    return len(letters) + sum(c.texty for c in items if c.piece)


def vincula(pool, bars):
    """Rules that start at a root sign's right edge: the line over a radicand."""
    roots = [c for c in pool if c.text == '√']
    return [b for b in bars if any(abs(b[0] - c.x1) <= 3 and c.top - 3 <= b[2] <= c.bottom + 1 for c in roots)]


def letter_index(pool):
    """The text letters of pool in baseline order, so that one line can be found without a walk through the whole page."""
    found = sorted((c.base, i, c) for i, c in enumerate(pool) if not c.piece and c.text.isalpha() and c.text.isascii())
    return [base for base, _, _ in found], found


def in_word(char, index, letters=6):
    """True for a letter of a long word of the page's text: the text line under a small fraction is not its denominator."""
    if char.piece or not (char.text.isalpha() and char.text.isascii()):
        return False
    bases, found = index
    reach = .15 * char.size
    near = found[bisect_left(bases, char.base - reach - 1):bisect_right(bases, char.base + reach + 1)]
    # letters at the same x keep their page order
    row = [c for _, _, c in sorted((c.x0, i, c) for _, i, c in near if abs(c.base - char.base) < reach
                                   and c.size >= .85 * char.size and abs(c.mid - char.mid) < 12 * char.size)]
    at = row.index(char) if char in row else -1
    if at < 0:
        return False
    first = last = at
    while first > 0 and row[first].x0 - row[first - 1].x1 < .35 * char.size:
        first -= 1
    while last + 1 < len(row) and row[last + 1].x0 - row[last].x1 < .35 * char.size:
        last += 1
    return last - first + 1 >= letters


def stack(pool, bar, above, size, bars=()):
    """The characters stacked above or below a bar: successive lines, none more than ~1.5 sizes from the last."""
    near = [c for c in pool if bar[0] - 2 <= c.mid <= bar[1] + 2
            and ((c.base <= bar[2] - .1 * c.size or c.base < bar[2] + .2 * c.size and c.bottom <= bar[2] + .3 * c.size) if above
                 else (c.base >= bar[2] + .5 * c.size or c.top >= bar[2] - .3 * c.size))]
    if above:
        near = [c for c in near if c.base <= bar[2] + .2 * size]
    else:
        near = [c for c in near if c.base > bar[2]]
    if near:
        index = letter_index(pool)
        near = [c for c in near if not in_word(c, index)]
    hanging = [c for c in near if c.floating]
    near = [c for c in near if not c.floating]
    near.sort(key=lambda c: abs(bar[2] - c.base))
    taken, reach = [], bar[2]
    rows = []
    for b in bars:
        if b is not bar and bar[0] - 2 <= b[0] and b[1] <= bar[1] + 2 and (b[2] < bar[2] if above else b[2] > bar[2]):
            rows.append([b[2], [], True])
    for c in near:
        for row in rows:
            # a line of a nested bar's own: the letters of its axis stand a little below the rule, not above it
            if (-.15 * size <= c.base - row[0] <= .45 * size) if len(row) > 2 else abs(row[0] - c.base) <= .45 * size:
                row[1].append(c)
                break
        else:
            rows.append([c.base, [c]])
    rows.sort(key=lambda row: abs(bar[2] - row[0]))
    can_main = True
    roofs = vincula(pool, bars)
    for row in rows:
        base, members = row[:2]
        if members:
            low, high = min(c.top for c in members), max(c.bottom for c in members)
        else:
            low = high = base
        gap = max(0, (reach - high) if above else (low - reach))
        if gap > .3 * size:
            break
        biggest = max((c.size for c in members), default=0)
        # a script stands at the right edge of the letter it belongs to; a small character set over the middle of a big one is not its script
        script = any(o is not row and o[1] and abs(o[0] - base) <= 1.1 * size and max(c.size for c in o[1]) * .85 >= biggest
                     and any(-.15 * m.size <= m.x0 - t.x1 <= 1.5 * size for m in members for t in o[1])
                     for o in rows)
        if members and taken and script and not any(t.size * .85 >= biggest and any(m.x0 - .6 * size <= t.x1 and t.x0 <= m.x1 + .6 * size for m in members)
                                                    for t in taken):
            break  # a small line that is not a script of anything in this stack belongs to another formula
        if members and not script and not can_main:
            # another line of text without a bar between is not part of this stack, unless a bar of a nested fraction follows it
            edge = reach
            if not any(b is not bar and b not in roofs and bar[0] - 2 <= b[0] and b[1] <= bar[1] + 2 and ((b[2] < edge and b[2] > edge - .9 * size) if above
                                                                                   else (b[2] > edge and b[2] < edge + .9 * size)) for b in bars):
                break
        if not members or len(row) > 2:
            can_main = True  # (a nested bar's own line holds only what stands on its axis: the lines on both sides still count)
        elif not script:
            can_main = False
        taken += members
        reach = low if above else high
    if taken:
        low, high = min(c.top for c in taken), max(c.bottom for c in taken)
        taken += [c for c in hanging if low - .5 * size <= c.base <= high]
    return taken


def plain(text):
    return re.sub(r'\s', '', text)


def strip_scripts(text):
    """text without its _{...}, ^{...}, _x and ^x scripts and with each bracketed group shown as ()."""
    out, depth, index = '', 0, 0
    while index < len(text):
        ch = text[index]
        if ch in '_^':
            index += 1
            if index < len(text) and text[index] == '{':
                level = 0
                while index < len(text):
                    level += (text[index] == '{') - (text[index] == '}')
                    index += 1
                    if level == 0:
                        break
            else:
                index += 1
            continue
        if ch in '([':
            if depth == 0:
                out += '('
            depth += 1
        elif ch in ')]':
            depth -= 1
            if depth == 0:
                out += ')'
        elif depth == 0:
            out += ch
        index += 1
    return out


def wordy(text):
    """True when a fraction side carries words rather than a formula."""
    for name in sorted(FUNCTIONS, key=len, reverse=True):
        text = text.replace(name, ' ')
    runs = re.findall(r'[A-Za-z]{4,}', text)
    return any(len(r) >= 6 for r in runs) or len(runs) >= 2


def bad_side(text):
    """True for a fraction side that is not a formula part: a chart axis (a row of bare numbers) or a fragment cut from a longer line."""
    t = plain(text)
    if re.fullmatch(r'[\d.,−\-\s]+', text.strip()) and (len(re.findall(r'\d+', text)) >= 3 or len(text.split()) >= 2):
        return True  # axis values, not one number over another
    if re.match(r'[_^]', t) or re.search(r'[,;:_^]$', t) or re.search(r'[,;]_', t):
        return True  # starts on a script, ends on a separator, or a comma before a script: a piece of another line
    return False


def wrapped(text):
    """A fraction side or radicand, in brackets when it has an operator at its top level or several factors."""
    top = strip_scripts(text)
    if re.search(r'[+\-−±∓=<>≤≥≈←→⇒·×,;|∧∨/\s]', top):
        return f'({text})'
    top = re.sub(r'(?:' + '|'.join(sorted(FUNCTIONS, key=len, reverse=True)) + r')', 'f', top)
    factors = len(re.findall(r'\d+|[^\W\d_]|\(\)', top))
    return f'({text})' if factors >= 4 else text


def group(items, size):
    """Items (characters, groups) of one line, as a (base, text) pair read left to right with scripts marked."""
    items = sorted(items, key=lambda c: (c.x0, c.base))
    if not items:
        return None, ''
    top = max(c.size for c in items if not c.piece) if any(not c.piece for c in items) else size
    mains = [c for c in items if c.piece or c.size >= .85 * top]
    # a small fraction set on the baseline right after another character (D^{-1/2}, (d/2)^2) is a neighbour of it, not its script
    for at, c in enumerate(items):
        if c not in mains and at and not c.piece and '/' in c.text and len(c.text) > 2 and c.size >= .6 * top \
                and items[at - 1] in mains and c.x0 - items[at - 1].x1 < .4 * top and abs(c.base - items[at - 1].base) <= .1 * top:
            mains.append(c)
    base = median(c.base for c in mains)
    out, previous, last_main = [], None, None
    index = 0
    while index < len(items):
        c = items[index]
        if c in mains:
            gap = c.x0 - previous.x1 if previous is not None else 0
            if previous is not None and gap > .3 * top and (out and (out[-1][-1:].isalnum() or out[-1][-1:] in ')]}')) \
                    and (c.text[:1].isalnum() or c.text[:1] in '([√'):
                out.append(' ')
            out.append(c.text)
            previous, last_main = c, c
            index += 1
            continue
        run = []
        while index < len(items) and items[index] not in mains:
            run.append(items[index])
            index += 1
        if last_main is None:
            out.append(group(run, top)[1])
            continue
        sups = [s for s in run if (base - s.base) / top > .15 or ((base - s.base) / top >= -.1 and s.base < base)]
        subs = [s for s in run if s not in sups]
        # a prime that follows the subscript on the raised line belongs to it: g_θ′ (a prime on the base stands over the subscript: θ′_0)
        while subs and sups and sups[0].text in '′' and sups[0].x0 >= max(m.x1 for m in subs) - .25 * sups[0].size \
                and all(sups[0].x0 >= m.x1 - .25 * sups[0].size for m in subs):
            subs.append(sups.pop(0))
        text = ''
        if subs:
            inner = group(subs, top)[1]
            text += '_' + (inner if len(plain(inner)) == 1 else '{' + inner + '}')
        if sups:
            inner = re.sub(r'(?<=\d)=(?=\d)', '/', group(sups, top)[1])  # a slash set in a font whose slash sits on the equals code
            text += '^' + (inner if len(plain(inner)) == 1 else '{' + inner + '}')
        out.append(text)
        previous = run[-1] if previous is None else previous if previous.x1 > run[-1].x1 else run[-1]
    return base, ''.join(out).strip()


def read(chars, bars, size, depth=0):
    """Replace each fraction, root, big operator and overbar among chars by one group; returns the new list."""
    pool = list(chars)
    bars = list(bars)
    if depth > 6:
        return pool
    roots = [c for c in pool if c.text == '√']
    # Roots: a rule that starts at the sign's right edge and runs over the radicand.
    for bar in sorted(bars, key=lambda b: -(b[1] - b[0])):
        sign = [r for r in roots if r in pool and abs(bar[0] - r.x1) <= 3 and r.top - 3 <= bar[2] <= r.bottom + 1]
        if not sign:
            continue
        sign = sign[0]
        inner = [c for c in stack(pool, bar, False, size, bars) if c is not sign and c.x0 < bar[1] - .15 * size]  # not the comma after the radicand
        if not inner:
            continue
        index = [c for c in pool if c.size < .85 * min(size, sign.size) and sign.x0 - 6 <= c.mid <= sign.x0 + 2 and sign.base - 1.3 * size < c.base < sign.base - .3 * size
                 and c is not sign]
        if not index:  # a root sign tall enough to hold its index in the crook of the sign (a fourth root)
            index = [c for c in pool if c.size < .85 * min(size, sign.size) and sign.x0 <= c.mid <= sign.x1 - .15 * size and sign.top - 1 <= c.top and c.bottom <= sign.bottom + 1
                     and c is not sign and c.text.isalnum()]
        for c in inner + index + [sign]:
            if c in pool:
                pool.remove(c)
        low = max(c.bottom for c in inner)
        nested = [b for b in bars if b is not bar and bar[0] - 1 <= b[0] and b[1] <= bar[1] + 1 and bar[2] < b[2] <= low + .3 * size]
        text = group(read(inner, nested, size, depth + 1), size)[1]
        prefix = group(index, size)[1] if index else ''
        base = median(c.base for c in inner)
        # a root over a fraction stands on the line of the fraction's bar, not on the line of its top
        over = [b for b in nested if b[1] - b[0] >= .8 * (max(c.x1 for c in inner) - min(c.x0 for c in inner))]
        if not over:  # a sum of fractions under one root (not of bars over letters, which have nothing above them)
            split = [b for b in nested if stack(inner, b, True, size, nested) and stack(inner, b, False, size, nested)]
            if len(split) > 1 and max(b[2] for b in split) - min(b[2] for b in split) <= .1 * size:
                over = split
        if over:
            base = over[0][2] + .25 * size
        pool.append(Ch(sign.x0 - (6 if index else 0), bar[1], bar[2] - 1, max(c.bottom for c in inner), base, size,
                       (f'{index_mark(prefix)}√' if prefix else '√') + (text if len(plain(text)) == 1 or ATOM.fullmatch(text) else '(' + text + ')'), True))
        if bar in bars:
            bars.remove(bar)
        for b in nested:
            if b in bars:
                bars.remove(b)
    # Fractions, widest bar first.
    for bar in sorted(bars, key=lambda b: -(b[1] - b[0])):
        if bar not in bars:
            continue
        top, bottom = stack(pool, bar, True, size, bars), stack(pool, bar, False, size, bars)
        if not top or not bottom:
            continue
        width = bar[1] - bar[0]
        sides = lambda side: (min(c.x0 for c in side), max(c.x1 for c in side))
        (t0, t1), (b0, b1) = sides(top), sides(bottom)
        if max(t1, b1) - bar[1] > 1.2 * size or bar[0] - min(t0, b0) > 1.2 * size or width - max(t1 - t0, b1 - b0) > 2.6 * size:
            continue
        # a bar through a glyph is a strikethrough
        if any(bar[0] < c.x1 and c.x0 < bar[1] and c.base - .7 * c.size < bar[2] < c.base - .12 * c.size and c.size >= size * .85 for c in pool
               if c not in top and c not in bottom and not c.piece):
            continue
        high, low = min(c.top for c in top), max(c.bottom for c in bottom)
        inside = [b for b in bars if b is not bar and bar[0] - 2 <= b[0] and b[1] <= bar[1] + 2 and high - .3 * size <= b[2] <= low + .3 * size]
        upper = [b for b in inside if b[2] < bar[2]]
        lower = [b for b in inside if b[2] > bar[2]]
        up = group(read(top, upper, size, depth + 1), size)[1]
        down = group(read(bottom, lower, size, depth + 1), size)[1]
        if wordy(up) or wordy(down) or bad_side(up) or bad_side(down):
            continue  # a rule over or under words (a citation, a chart label) is not a fraction
        for c in top + bottom:
            pool.remove(c)
        for b in inside:
            if b in bars:
                bars.remove(b)
        axis = bar[2] + .25 * size
        left, right = min(bar[0], t0, b0), max(bar[1], t1, b1)
        small = max(c.size for c in top + bottom)
        # a fraction made of small characters that stands at the top or bottom right of a full-size letter is that letter's script
        # (N^{αN/αD}): it stays one small character, which line reading then writes as a script
        carrier = small < .85 * size and any(
            not c.piece and c.size >= .85 * size and c.text.isalnum() and -.15 * size <= left - c.x1 <= .5 * size
            and (.4 * size < c.base - bar[2] <= .9 * size or .05 * size <= bar[2] - c.base <= .6 * size) for c in pool)  # raised or lowered on its own line, not a neighbour line
        # or it follows a script that stands on the same raised line (the minus of e^{−π/4}): it is one character of that script,
        # of the script's size (a fraction in a script is set one level smaller than the script round it)
        sibling = None if carrier or small >= .85 * size else next(
            (c for c in sorted(pool, key=lambda c: -c.x1) if not c.piece and c.size < .85 * size and -.15 * size <= left - c.x1 <= .5 * size
             and abs(c.base - (bar[2] + .25 * small)) <= .35 * size), None)
        pool.append(Ch(left, right, min(c.top for c in top), max(c.bottom for c in bottom), bar[2] + .25 * small if carrier or sibling else axis,
                       sibling.size if sibling else small if carrier else size, f'{wrapped(up)}/{wrapped(down)}', not (carrier or sibling)))
        pool[-1].texty = words_left(top + bottom)
        if bar in bars:
            bars.remove(bar)
    # Sums, products, integrals and words such as lim and max, with limits above and below.
    pool = limited(pool, size)
    # Overbars: a short rule right over characters with nothing above it.
    for bar in list(bars):
        under = [c for c in pool if bar[0] - 1.5 <= c.mid <= bar[1] + 1.5 and 0 <= c.top - bar[2] <= .45 * size and not c.piece
                 and c.text.isalnum()]
        if under and not any(c for c in pool if bar[0] <= c.mid <= bar[1] and c.base < bar[2] and bar[2] - c.bottom < .8 * size):
            for c in under:
                c.text += '\u0304'
    return pool


def limited(pool, size):
    pool = list(pool)
    for op in [c for c in pool if c.text in OPERATORS and c in pool]:
        if op.text in '∫∮':
            continue
        span = (op.x0 - 1.6 * size, op.x1 + 1.6 * size)
        small = [c for c in pool if c is not op and c.size < op.size * .85 and span[0] <= c.mid <= span[1]]
        # TeX's large signs hang below their baseline, so limits are placed by their distance from it
        near = sorted((c for c in small if -1.8 * size < c.base - op.base < 1.8 * size), key=lambda c: c.base)
        rows = []
        for c in near:
            if rows and c.base - rows[-1][0] <= .4 * size:
                rows[-1][1].append(c)
            else:
                rows.append([c.base, [c]])
        split = []
        for base, members in rows:
            members.sort(key=lambda c: c.x0)
            part = [members[0]]
            for c in members[1:]:
                if c.x0 - part[-1].x1 > .5 * size:
                    split.append([base, part])
                    part = []
                part.append(c)
            split.append([base, part])
        rows = split
        # limits set over and under the sign are centred on it; beside it they are ordinary scripts
        rows = [r for r in rows if abs((min(c.x0 for c in r[1]) + max(c.x1 for c in r[1])) / 2 - (op.x0 + op.x1) / 2) <= .35 * size + .25 * (op.x1 - op.x0)]
        if len(rows) >= 2 and rows[-1][0] - rows[0][0] >= .6 * size:
            above, below = rows[0][1], rows[-1][1]
        elif rows:
            above, below = (rows[0][1], []) if rows[0][0] < op.base else ([], rows[0][1])
        else:
            above, below = [], []
        if not (above or below):
            continue
        for c in above + below:
            pool.remove(c)
        pool.remove(op)
        text = op.text
        if below:
            inner = group(below, size)[1]
            text += '_' + ('{' + inner + '}' if len(plain(inner)) > 1 else inner)
        if above:
            inner = group(above, size)[1]
            text += '^' + ('{' + inner + '}' if len(plain(inner)) > 1 else inner)
        piece = Ch(min(c.x0 for c in above + below + [op]), max(c.x1 for c in above + below + [op]), op.top, op.bottom,
                   op.base, op.size, text, True)
        piece.floating = True
        pool.append(piece)
    # words with limits under them: lim, max, min
    mains = sorted([c for c in pool if not c.piece and c.size >= size * .85], key=lambda c: (round(c.base), c.x0))
    words = sorted(LIMIT_WORDS, key=len, reverse=True)
    index = 0
    while index < len(mains):
        run = None
        for w in words:
            part = mains[index:index + len(w)]
            if ''.join(c.text for c in part) == w and all(abs(c.base - part[0].base) < .2 * size for c in part) \
                    and all(-.4 * size < b.x0 - a.x1 < .3 * size for a, b in zip(part, part[1:])):
                run = part
                break
        if run is None:
            index += 1
            continue
        index += len(run)
        word = ''.join(c.text for c in run)
        x0, x1 = run[0].x0, run[-1].x1
        below = [c for c in pool if c.size < size * .85 and x0 - .3 * size <= c.mid <= x1 + .3 * size and c.base - run[0].base > .5 * size
                 and c.base - run[0].base < 1.8 * size]
        if not below:
            continue
        for c in below + run:
            if c in pool:
                pool.remove(c)
        inner = group(below, size)[1]
        pool.append(Ch(x0, max(x1, max(c.x1 for c in below)), run[0].top, max(c.bottom for c in below), run[0].base, size,
                       word + '_' + ('{' + inner + '}' if len(plain(inner)) > 1 else inner), True))
    return pool


def bracket_partners(chars, size):
    """Floating round brackets paired with the closing one of the same row and size: {id(bracket): its partner}."""
    rows = {}
    for c in chars:
        if c.floating and c.text in '()':
            rows.setdefault((round(c.base * 2), round(c.size)), []).append(c)
    pairs = {}
    for row in rows.values():
        open_ = []
        for c in sorted(row, key=lambda c: c.x0):
            if c.text == '(':
                open_.append(c)
            elif open_ and c.x0 - open_[-1].x1 < 14 * size:
                o = open_.pop()
                pairs[id(o)], pairs[id(c)] = c, o
    return pairs


def binomials(chars, bars, size):
    """Read each binomial coefficient (two rows inside tall round brackets, with no rule between) as one piece
    "binom(top, bottom)", in place; returns [(top, bottom)] in reading order.

    The rows of a displayed coefficient stand farther apart than the lines of a two-row column vector (1.36 against
    at most 1.25 of the type size), and those of one inside a line are set in smaller type.
    """
    tall = [c for c in chars if c.text in '()' and c.font.upper().startswith('CMEX')]
    found = []
    for left in sorted((c for c in tall if c.text == '('), key=lambda c: (c.top, c.x0)):
        right = min((c for c in tall if c.text == ')' and c.x0 > left.x1 - 1 and abs(c.top - left.top) < 1
                     and abs(c.bottom - left.bottom) < 1), key=lambda c: c.x0, default=None)
        if right is None or right.x0 - left.x1 > 12 * size:
            continue
        inner = [c for c in chars if left.x1 - 1 <= c.mid <= right.x0 + 1 and left.top < c.base <= left.bottom + 1
                 and c is not left and c is not right]
        if len(inner) < 2 or any(left.x1 - 2 <= b[0] and b[1] <= right.x0 + 2 and left.top < b[2] < left.bottom for b in bars):
            continue
        large = max(c.size for c in inner)
        mains = sorted((c.base for c in inner if c.size >= .85 * large))
        gap, cut = max(((b - a, (a + b) / 2) for a, b in zip(mains, mains[1:])), default=(0, 0))
        if not (.6 * large <= gap and (large < .85 * left.size or gap >= 1.3 * large)):
            continue
        rows = [[c for c in inner if c.base < cut], [c for c in inner if c.base >= cut]]
        if any(max(c.base for c in row if c.size >= .85 * large) - min(c.base for c in row if c.size >= .85 * large) > .2 * large
               for row in rows):
            continue  # a third row
        top, bottom = (group(row, large)[1] for row in rows)
        if not top or not bottom:
            continue
        for c in inner + [left, right]:
            chars.remove(c)
        piece = Ch(left.x0, right.x1, left.top, left.bottom, (left.top + left.bottom) / 2 + .25 * size, size,
                   f'binom({top}, {bottom})', True)
        chars.append(piece)
        found.append((top, bottom))
    return found


def write_binomials(content, found):
    """Where the body has a binomial coefficient flattened, "(n )" with the lower entry on a line of its own, write
    it as binom(n, k). Only a place that holds exactly the two entries is changed; returns (content, those not placed)."""
    missed = []
    for top, bottom in found:
        upper, lower = (r'\s*'.join(map(re.escape, re.sub(r'[_^{}\s]', '', side))) for side in (top, bottom))
        # The two brackets of a coefficient leave a gap before the closing one, "(n )"; a call such as T(n) has none.
        flat = re.search(rf'\((?:\s*_\{{?{upper}\}}?\^\{{?{lower}\}}?|\s*{upper}\s+)\)', content)
        if not flat:
            missed.append((top, bottom))
            continue
        before, after = content[:flat.start()], content[flat.end():]
        if '_' not in flat.group():  # the lower entry was left on a line of its own, after or before
            alone = re.compile(rf'(?m)^[ \t]*{lower}[ \t]*\n?')
            loose = alone.search(after)
            if loose and after[:loose.start()].count('\n') <= 4:
                after = after[:loose.start()] + after[loose.end():]
            else:
                earlier = [m for m in alone.finditer(before) if before[m.end():].count('\n') <= 3]
                if not earlier:
                    missed.append((top, bottom))
                    continue
                before = before[:earlier[-1].start()] + before[earlier[-1].end():]
        content = f'{before}binom({top}, {bottom}){after}'
    return content, missed


def fraction_bars(chars, bars):
    """The bars that are not the rule of a root sign (a root's rule lies on the top of its radicand, not on an axis)."""
    roots = [c for c in chars if c.text == '√']
    return [b for b in bars if not any(abs(b[0] - r.x1) <= 3 and r.top - 3 <= b[2] <= r.bottom + 1 for r in roots)]


def add_tall_brackets(chars, bars, size):
    """Join the pieces of tall round and square brackets (top, extenders, bottom, one column each) into one bracket.

    A pair of equal height that stands left and right of fraction bars is kept as two brackets on the axis of those bars;
    its pieces stop counting as left out. Without bars the pieces stay left out (the line is then not trusted).
    """
    bars = fraction_bars(chars, bars)
    columns = {}
    for sign, box, s in chars.pieces:
        columns.setdefault((round(box.x0), sign), []).append((box, s))
    tall = []
    for (_, sign), column in columns.items():
        column.sort(key=lambda it: it[0].y0)
        runs = [[column[0]]]
        for it in column[1:]:
            if it[0].y0 - runs[-1][-1][0].y1 > 1.6 * size:
                runs.append([])  # the next display: its own bracket
            runs[-1].append(it)
        for items in runs:
            if len(items) < 2:
                continue
            top, bottom = items[0][0].y0, items[-1][0].y1
            tall.append((sign, min(b.x0 for b, _ in items), max(b.x1 for b, _ in items), top, bottom, [b for b, _ in items], items[0][1]))
    tall.sort(key=lambda t: t[1])
    used, open_ = [], []
    for sign, x0, x1, top, bottom, boxes, s in tall:
        if sign in '([':
            open_.append((sign, x0, x1, top, bottom, boxes, s))
            continue
        for k in range(len(open_) - 1, -1, -1):
            o = open_[k]
            if o[0] == ('(' if sign == ')' else '[') and abs(o[3] - top) < 2 and abs(o[4] - bottom) < 2:
                del open_[k]
                inside = [b for b in bars if o[2] - 2 <= b[0] and b[1] <= x0 + 2 and top - .3 * size <= b[2] <= bottom + .3 * size]
                # only the bars not inside the side of a wider one: the nested ones sit off the line the brackets belong to
                top_level = [b for b in inside if not any(a is not b and a[0] - 1 <= b[0] and b[1] <= a[1] + 1 and a[1] - a[0] > b[1] - b[0] + 1 for a in inside)]
                if not top_level:
                    break
                axis = median(b[2] for b in top_level) + .25 * size
                for sg, a, z, boxes_ in ((o[0], o[1], o[2], o[5]), (sign, x0, x1, boxes)):
                    ch = Ch(a, z, top, bottom, axis, size, sg)
                    ch.font = 'CMEX10'
                    chars.append(ch)
                    used += boxes_
                break
    if used:
        chars.dropped = [d for d in chars.dropped if not any(d is u for u in used)]


def enclosing_brackets(chars, bars, size):
    """Tall brackets (( ) or [ ]) of one row that stand left and right of a fraction bar: {id(bracket): axis of the fraction}.

    Their box covers only the top of the real glyph, so the text line beside them cannot tell which fraction they wrap.
    """
    bars = fraction_bars(chars, bars)
    rows = {}
    for c in chars:
        if c.floating and c.text in '()[]' and c.size >= .85 * size:
            rows.setdefault((round(c.base * 2), c.text in '()'), []).append(c)
    found = {}
    for row in rows.values():
        open_ = []
        for c in sorted(row, key=lambda c: c.x0):
            if c.text in '([':
                open_.append(c)
                continue
            if not open_:
                continue
            o = open_.pop()
            inside = [b for b in bars if o.x1 - 2 <= b[0] and b[1] <= c.x0 + 2 and 0 < b[2] - o.top < 2.2 * size]
            if inside:
                axis = median(b[2] for b in inside) + .25 * size
                found[id(o)] = found[id(c)] = axis
    return found


def settle(chars, size, bars=()):
    """A big sign or bracket hangs below its own baseline: give it the baseline of the text just beside it."""
    fixed = [m for m in chars if not m.floating and m.size >= .85 * size]
    partner = bracket_partners(chars, size)
    around = enclosing_brackets(chars, bars, size)
    for c in chars:
        if not c.floating:
            continue
        low, high = (0.9, 1.5) if c.text in '∫∮' else (.65, 1.0) if c.text in OPERATORS else (-.2, 1.4)
        near = [m for m in fixed if -.4 * size < m.x0 - c.x1 < 1.6 * size or -.4 * size < c.x0 - m.x1 < 1.6 * size]
        distance = lambda b: max(c.base + low * size - b, b - (c.base + high * size), 0)
        near = [m.base for m in near if distance(m.base) < .3 * size]
        support = lambda b: sum(abs(m.base - b) < .3 * size and abs(m.mid - c.mid) < 6 * size for m in fixed)
        mate = partner.get(id(c))
        if mate is not None:
            # a round bracket and its partner of the same height enclose the text they belong to: that text's baselines decide
            left, right = sorted((c.x1, mate.x0)) if c.x0 < mate.x0 else sorted((mate.x1, c.x0))
            inside = [m.base for m in fixed if left <= m.mid <= right and distance(m.base) < .3 * size]
            if inside:
                near = inside
                support = lambda b: sum(abs(m.base - b) < .3 * size and left <= m.mid <= right for m in fixed)
        chosen = min(near, key=lambda b: (-support(b), distance(b))) if near else c.base + (low + high) / 2 * size
        if c.text in '()[]{}' and near:
            # a bracket whose middle lies on the text line above (its box only touches that line) goes to a line it lies on
            middle = (c.top + c.bottom) / 2
            if c.top >= chosen - .05 * size and not chosen - .85 * size <= middle <= chosen + .3 * size:
                on = [b for b in near if b - .85 * size <= middle <= b + .3 * size]
                chosen = min(on, key=lambda b: (-support(b), distance(b))) if on else chosen
        if id(c) in around:
            chosen = around[id(c)]
        shift = chosen - c.base
        c.base += shift
        c.top += shift
        c.bottom += shift
        c.floating = False


def attach_small(segment, small, size, base):
    """The small characters (scripts, limits) that belong to the main-size items of a line segment."""
    x0, x1 = segment[0].x0, segment[-1].x1
    integral = any(c.text in '∫∮' for c in segment)  # its limits sit farther from the line than ordinary scripts
    attached = []
    while True:
        more = [c for c in small if c not in attached and x0 - .3 * size <= c.x0 <= x1 + .6 * size + sum(a.x1 - a.x0 for a in attached)
                and -(1.5 if integral else .85) * size <= c.base - base <= (1.15 if integral else .55) * size
                and any(-(.15 if m in attached else .4) * size <= c.x0 - m.x1 <= .5 * size and (m.size >= .85 * size and abs(m.base - base) <= .35 * size or m in attached)
                        for m in segment + attached)]
        if not more:
            break
        attached += more
    return attached


ITALIC = re.compile(r'(?:\.I|[-,]?Ital(?:ic)?|[-,]It|Oblique)(?:\+\w+)?$')
BOLD = re.compile(r'(?:CMBX|CMBSY|CMMIB|LMRoman\w*-Bold|MathBold|[-,.]Bold|\.B)', re.I)  # bold letters stand for vectors and matrices
MATH_FONTS = ('CMMI', 'CMSY', 'CMEX', 'MSBM', 'MSAM', 'EUFM', 'EUSM', 'RTXMI', 'TXSY', 'TXMI', 'LMMATH', 'CMBSY', 'CMMIB', 'STIXMATH', 'CAMBRIAMATH')


def math_near(items, kind, k, size):
    """A formula character sits within a few characters of items[k] (a bold vector x in q(x) or dx)."""
    return any(kind[j] == 'm' and abs(items[j].x0 - items[k].x0) < 2.5 * size for j in range(max(0, k - 3), min(len(items), k + 4)) if j != k)


def word_space(chars, size):
    """The page's space between two words of running text, measured on the gaps between neighbouring letters of text fonts
    (the width of a space varies with the font and with how the line is justified); None when too few gaps were seen."""
    rows = {}
    for c in chars:
        if not c.piece and c.size >= .85 * size and c.text.isalnum() and not c.font.upper().startswith(MATH_FONTS):
            rows.setdefault(round(c.base), []).append(c)
    gaps = []
    for row in rows.values():
        row.sort(key=lambda c: c.x0)
        gaps += [b.x0 - a.x1 for a, b in zip(row, row[1:]) if .15 * size < b.x0 - a.x1 < .6 * size]
    return median(gaps) if len(gaps) >= 30 else None


def math_runs(segment, size, small=(), space=None):
    """Stretches of a line of running text that are formulas: characters of math fonts, the digits and brackets
    between them, and function names, cut at every word of the text and at every gap wider than two word spaces
    (.7 em when the page's word space is not known)."""
    reach = .7 * size if space is None else min(.7 * size, max(.45 * size, 2 * space))
    items = sorted(segment, key=lambda c: c.x0)
    kind = []
    for c in items:
        if c.piece or c.font.upper().startswith(MATH_FONTS):
            kind.append('m')
        elif c.text.isalpha() and c.text.isascii():
            kind.append('t')
        else:
            kind.append('n')
    # a function name set in a text font is part of the formula when it is one of the known words
    k = 0
    while k < len(items):
        if kind[k] == 't':
            e = k
            while e + 1 < len(items) and kind[e + 1] == 't' and items[e + 1].x0 - items[e].x1 < .2 * size:
                e += 1
            if ''.join(c.text for c in items[k:e + 1]) in KNOWN_WORDS:
                kind[k:e + 1] = ['n'] * (e + 1 - k)
            k = e + 1
        else:
            k += 1
    # short italic groups of letters are variables (G M for a product), not words, unless they are a common word
    k = 0
    while k < len(items):
        if kind[k] == 't':
            e = k
            while e + 1 < len(items) and kind[e + 1] == 't' and items[e + 1].x0 - items[e].x1 < .12 * size:
                e += 1
            word = ''.join(c.text for c in items[k:e + 1])
            if e - k < 3 and all(ITALIC.search(c.font) for c in items[k:e + 1]) and not PROSE_WORDS.fullmatch(word) \
                    or e == k and BOLD.search(items[k].font) and (items[k].size < .95 * size or kind[k - 1:k] == ['m'] or kind[k + 1:k + 2] == ['m'] or math_near(items, kind, k, size)):
                kind[k:e + 1] = ['m'] * (e + 1 - k)
            k = e + 1
        else:
            k += 1
    runs, current = [], []

    def flush():
        while current and kind[current[-1]] == 'n' and (items[current[-1]].text in '.,;:' or items[current[-1]].text.isdigit() and False):
            current.pop()
        while current and kind[current[0]] == 'n' and items[current[0]].text in '.,;:)]':
            current.pop(0)
        if current and any(kind[k] == 'm' for k in current):
            runs.append([items[k] for k in current])
        current.clear()
    for k, c in enumerate(items):
        previous = items[current[-1]] if current else None
        spaced = previous is not None and previous.text not in RELATIONS | OPERATORS and c.text not in RELATIONS | OPERATORS  # a sign is spaced from its neighbours on both sides
        wide = previous is not None and c.x0 - previous.x1 > (reach if spaced else .7 * size) and not any(
            s.x0 >= previous.x1 - .3 * size and s.x1 <= c.x0 + .3 * size and abs(s.base - previous.base) < size for s in small)  # scripts fill a gap
        if current and (kind[k] == 't' or wide):
            flush()
        if kind[k] != 't':
            current.append(k)
    flush()
    return runs


def slide(page):
    """A page wider than it is tall: a slide, set in large type and often with one equation across most of its width."""
    return page.rect.width > page.rect.height


def candidate_bars(page):
    limit = page.rect.width * .75 if slide(page) else min(200, page.rect.width * .4)
    bars = [b for b in structure.drawn_bars(page) if 2.5 <= b[1] - b[0] <= limit]
    return bars if len(bars) <= 600 else []


def prose(line):
    """True when the characters of a line carry running text: long runs of letters, or several ordinary words."""
    full = max((m.size for m in line if not m.piece), default=0)
    # scripts are left out of the letters: ATT with the labels ipw and nev set beside it is a name, not a nine-letter word
    text = ''.join(c.text if not c.piece and c.size >= .85 * full else ' ' for c in sorted(line, key=lambda c: c.x0))
    for name in sorted(FUNCTIONS, key=len, reverse=True):
        text = text.replace(name, ' ')
    runs = re.findall(r'[A-Za-z]{4,}', text)
    parts = sorted((c for c in line if not c.piece and c.size >= .85 * max(m.size for m in line if not m.piece)), key=lambda c: c.x0) \
        if any(not c.piece for c in line) else []
    mark = [c for c in line if not c.piece and parts and c.size < .85 * max(m.size for m in parts)]  # scripts

    def scripted(a, b):  # a gap with a script in it is a formula's own: W_a s_i
        return any(a.x1 - .3 * a.size <= m.x0 and m.x1 <= b.x0 + .3 * a.size for m in mark)
    spaces = sum(1 for a, b in zip(parts, parts[1:]) if a.text[-1:].isalpha() and b.text[:1].isalpha() and .22 * a.size < b.x0 - a.x1 < 1.5 * a.size
                 and not scripted(a, b))
    return any(len(r) >= 9 for r in runs) or len(runs) >= 3 or spaces >= 3


KNOWN_WORDS = FUNCTIONS | {'binom', 'Var', 'Cov', 'Attention', 'clip', 'Uniform', 'data', 'old', 'CLIP', 'CPI', 'ReLU', 'Concat', 'head', 'MultiHead',
                         'tanh', 'sinh', 'cosh', 'diag', 'tr', 'Tr', 'dx', 'dt', 'prox', 'sign', 'Norm', 'LayerNorm', 'BN'}
PROSE_WORDS = re.compile(r'(?<![A-Za-z])(?:and|or|where|for|do|then|with|is|are|of|the|to|in|on|at|as|by|we|so|be|it|an|that|this|from|'
                         r'end|return|repeat|until|while|let|such|when|have|has|using|taking|note|since|thus|hence)(?![a-z])')


def index_mark(index):
    """The index of a root written so that it cannot be read as a factor: ⁴√ for digits, ^{n}√ for anything else."""
    return index.translate(str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹')) if index.isdigit() else '^{' + index + '}'


def joined_statements(text):
    """Two formulas joined by "and" or "or" ("a_t=...(1-b)andθ_t←...") are written with spaces round the joint.

    Only when a relation stands on each side and the word follows a closing bracket or an index, so words that
    end in "and" are never split.
    """
    match = re.fullmatch(r'(.*?[=←≤≥<>∈≈∼].*?[)\]}\d])(and|or)([^\W\d].*[=←≤≥<>∈≈∼].*)', text)
    return f'{match.group(1)} {match.group(2)} {match.group(3)}' if match else text


def unsure(text, line, pool, size, base, x0, x1, inline=False):
    """True when a line should not be written: it holds control codes or words, or characters of the same band were left out.

    A wrong equation is worse than a missing one, so every doubt drops the line.
    """
    if re.search(r'[\x00-\x1f\ue000-\uf8ff]', text):
        return True  # a piece of a tall bracket or a glyph without a code
    bare = re.sub(r'[_^]\{[^{}]*\}', '', text)
    if PROSE_WORDS.search(re.sub(r'[_^][^{}\s_^]', '', bare)):
        return True  # running text or pseudo-code joined to the formula
    if re.search(r'_[^{\s^_}]_|\^[^{\s^_}]\^|_[∑∏]|\^[∑∏]', bare):
        return True  # two scripts of one base written one after the other: letters of another row were taken in
    for limit in re.finditer(r'[∑∏]_(\{[^{}]*\}|.)', text):
        low = limit.group(1).strip('{}')
        if re.search(r'[=∈<≤→]', low) and not re.match(r'[A-Za-z](?:_\{?\w+\}?)?[=∈<≤→]', low):
            return True  # the lower limit of a sum holds more than "i=1": a letter of the row above came with it
    # a braced script ends the word before it when that is one or two letters (D^{−1/2}AD^{−1/2}: variables); behind a longer run of
    # letters it is taken out and the pieces join (orm_{γE}y is a fragment of a word); so do two lowercase letters before it
    # (th^{e}ory) and two lowercase letters after it (Wx_{i}yz) the pieces of a word that a script was set in the middle of
    letters = re.sub(r'[_^][^{}\s_^]', '', re.sub(r'[_^]\{[^{}]*\}', '', re.sub(r'(?<![A-Za-z])((?![a-z]{2}[_^])[A-Za-z]{0,2})[_^]\{[^{}]*\}(?!(?!d[xyzstuvw])[a-z]{2})', r'\1 ', text)))
    if any(len(w) >= 4 and not (w.startswith('if') and len(w) <= 4) and w not in KNOWN_WORDS and not any(k in w for k in KNOWN_WORDS if len(k) >= 3)
           for w in (re.sub(r'^(?:d[xyzstuvw])+(?=[A-Za-z])', '', w) for w in re.findall(r'[A-Za-z]+', letters))):
        return True  # a fragment of a word, or a word the formula does not use
    if sum(text.count(c) for c in ')]') > sum(text.count(c) for c in '(['):
        return True  # more closing brackets than opening ones: a tall opening bracket was lost
    mine = set(map(id, line))
    ends = min([x0] + [c.x0 for c in line]), max([x1] + [c.x1 for c in line])
    # words right beside the line (a caption, a legend, a sentence the sign belongs to) mean it is not a display; smaller letters count
    # when they stand exactly on the line's baseline (a scripts never does): a caption set smaller than the page's text
    rows = [c.base for c in line if not c.piece]
    row = median(rows) if rows else base  # a root's own baseline can sit a little off the letters beside it
    beside = [c for c in pool if id(c) not in mine and not c.piece and (c.size >= .85 * size or abs(c.base - row) < .1 * size) and abs(c.base - row) < .2 * size
              and len(c.text) == 1 and c.text.isascii() and c.text.isalpha() and (0 <= c.x0 - ends[1] <= 3 * size or 0 <= ends[0] - c.x1 <= 3 * size)]
    if len(beside) >= 2 and not inline:
        return True
    # a stack (c over G) that did not become a fraction, a sign beside the line: something of full size in the band is missing
    return any(id(c) not in mine and (c.piece or c.size >= .85 * size) and x0 <= c.mid <= x1 and .35 * size < abs(c.base - base) <= .9 * size
               and not c.text.isspace() for c in pool)


BAD_GLYPH = re.compile(r'[\x00-\x1f\ufdd0-\ufdef\ufff0-\uffff\ue000-\uf8ff]')
TRAILING = re.compile(r'[=<>≤≥≈≠∝≡←→⇒⇔∈∼~≃≅≪≫+×·±∓/⁄:]$')
BIG = re.compile(r'[∑∏∫√‖]|/')


def balanced(text):
    """Round and square brackets pair up (half-open intervals such as [0,1) are allowed)."""
    depth = 0
    for c in text:
        depth += c in '([' and 1 or c in ')]' and -1 or 0
        if depth < 0:
            return False
    return depth == 0


def unsafe_line(text, inline=False):
    """True for a line that is certainly not a whole, correct formula: better to write nothing than a wrong line.

    Replacement or unmapped glyphs, a line that ends on a relation or an operator (its right side was lost), brackets
    that do not pair, a line that starts on a fragment (a closing bracket, a script, an operator; a displayed line may
    start on a relation or a minus, it continues the line above), a lone root or other fragment with no relation,
    and for a formula found inside prose: no left or right side, or a comma before the first relation (prose joined in).
    """
    t = text.strip()
    if not t or BAD_GLYPH.search(t):
        return True
    # a fraction read over two rows of a big brace, or a bar and its script merged: the same digit over itself, a bar followed by a
    # script that holds another bar
    # (the cells of a table of fractions read as one fraction over another: 2/(42/(44/422)2))
    if re.search(r'(?<![\w.])(\d+)/\(\1/', t) or re.search(r'/\(\d+/\(\d+/', t) or re.search(r'\|[_^]\{[^{}]*\|', t):
        return True
    if TRAILING.search(t) or inline and t[-1] in ',;' or re.search(r'(?<![\^_{])[−\-]$', t):
        return True
    if not balanced(re.sub(r'[_^]\{[^{}]*\}', lambda m: re.sub(r'[^()\[\]]', '', m.group(0)), t)):
        return True
    signed = re.match(r'[−-](?=[∫∑∏])', t) and any(c in RELATIONS for c in t)  # "by design −∫ ... = H": a minus before a big sign
    if re.match(r'[)\]}^_,;:+×·/⁄≠≈<>≤≥∈∝≡∼]', t) or (inline and not signed and re.match(r'[=−\-←→]', t)):
        return True
    has_relation = any(c in RELATIONS for c in t)
    if not has_relation and not re.search(r'[∑∏∫‖/]|lim|max|min|\(|\[', t) and len(plain(t)) <= 6:
        return True  # a lone root or a lone letter with scripts
    if inline:
        first = min((i for i, c in enumerate(t) if c in RELATIONS), default=None)
        if first is None:
            return not BIG.search(t)
        depth, left = 0, t[:first]
        if re.fullmatch(r'\w(?:_\{?\w+\}?)?(?:,\w(?:_\{?\w+\}?)?)+', left):
            left = ''  # a list of variables with subscripts: β_1,β_2∈[0,1)
        for c in left:
            depth += c in '([{' and 1 or c in ')]}' and -1 or 0
            if c in ',;' and depth == 0:
                return True
        if not t[:first].strip('_^{}') or not t[first + 1:].strip():
            return True
    return False


def dangling(text):
    """True when the text ends on a piece after a comma outside every bracket that holds no relation sign (a cut condition)."""
    depth, last = 0, None
    for i, c in enumerate(re.sub(r'[_^]\{[^{}]*\}', '', text)):
        depth += c in '([{' and 1 or c in ')]}' and -1 or 0
        if c == ',' and depth == 0:
            last = i
    tail = re.sub(r'[_^]\{[^{}]*\}', '', text)[last + 1:] if last is not None else ''
    return last is not None and not any(c in RELATIONS for c in tail)


def sound_prefix(line, pool, size, base, x0):
    """The part of a displayed line that stands left of its last relation sign, when the whole line is not safe to write.

    A chain a = b = c is also the statement a = b, so a tail that cannot be trusted (a dotted letter, a stray mark, a
    caption beside the line) is cut at the sign in front of it; the part kept must pass every check on its own, and be
    a statement with a relation of its own. Nothing is written when no such part exists."""
    members = sorted(line, key=lambda c: c.x0)
    signs = [c for c in members if c.text in RELATIONS and not c.piece and c.size >= .85 * size]
    for sign in reversed(signs[1:]):
        part = [c for c in members if c.x1 <= sign.x0 + .1 * size]
        if not any(c.text in RELATIONS for c in part if not c.piece and c.size >= .85 * size):
            continue
        if sign.text in '→←⇒⇔∈':
            continue  # a limit arrow or a membership is a condition, not a chain link: the part before it is not a statement of its own
        text = group(part, size)[1]
        if dangling(text):
            continue  # "f(x)=1/x,x" of "f(x)=1/x,x≠0": the cut fell inside a condition
        if len(plain(text)) >= 6 and not unsure(text, part, pool, size, base, x0, sign.x0) and not unsafe_line(text):
            return text
    return None


def reading_key(text):
    """The letters, digits and signs of a text, however they are spaced, bracketed, raised or accented."""
    text = unicodedata.normalize('NFKD', re.sub(r'</?su[bp]>', '', text))
    text = re.sub(r'binom\(([^()]*?), ', r'(\1 ', text)  # a binomial coefficient adds no letters to what the page holds
    return Counter(c for c in text if not (c.isspace() or c in '()/_^{}ˆ˜' or unicodedata.combining(c) or unicodedata.category(c) in ('Sk', 'Cc', 'Co')))


def body_key(line):
    """reading_key of a body line; a Markdown table row counts by its cells, without the grid drawn round them."""
    if line.startswith('|'):
        if re.fullmatch(r'[|:\- ]+', line):
            return Counter()
        line = ' '.join(line.strip().strip('|').split(' | '))
        line = re.sub(r'(^|\s)\|(?=\s|$)', ' ', line)
    return reading_key(line)


def statement_heads(text):
    """The text itself, then the statement in front of each top-level comma: the body may hold a condition that
    follows a formula ("x = 0, 1, ..., n") somewhere else."""
    yield text
    depth, cuts = 0, []
    for i, c in enumerate(text):
        depth += c in '([{' and 1 or c in ')]}' and -1 or 0
        if c == ',' and depth == 0 and '=' in text[:i]:
            cuts.append(i)
    for i in reversed(cuts):
        yield text[:i + 1]


def tail_after(line, held, wanted):
    """What follows the formula on a body line that carries on with ", for x > 0" after its last part, else None."""
    for comma in re.finditer(',', line):
        if held + body_key(line[:comma.start()]) == wanted:
            return line[comma.start():]
    return None


def put_in_place(content, placed):
    """A displayed equation that the body has over several lines, in the order its pieces were drawn, is written
    there as its one whole line. Only a run of two or more body lines holding exactly the characters of that line is replaced
    (a condition after a comma stays behind it), so nothing on the page is lost and nothing is added."""
    for whole_text in placed:
        for text in statement_heads(whole_text):
            done = in_place(content, text)
            if done != content:
                content = done
                break
    return content


def in_place(content, text):
    wanted = reading_key(text)
    if sum(wanted.values()) < 4:
        return content
    lines = content.split('\n')
    # the notes under the page's own text each open with a blank line and a bracket; a bracket of the page's own does not
    notes = next((i for i in range(1, len(lines)) if not lines[i - 1] and re.match(r'\[[A-Z][a-z]+ [a-z]', lines[i])), len(lines))
    for start in range(notes):
        held, filled, tail = Counter(), 0, ''
        for end in range(start, notes):
            line = lines[end]
            if line.startswith(('#', '```')):
                break
            key = body_key(line)
            if not filled and not key:
                break
            if (held + key) - wanted:
                rest = None if line.startswith('|') or not filled else tail_after(line, held, wanted)
                if rest is None:
                    held += key
                    break
                held, filled, tail = Counter(wanted), filled + 1, rest
                break
            held += key
            filled += bool(line.strip())
            if held == wanted:
                break
        else:
            continue
        # a grid is taken whole or not at all: the bars of a chain of fractions can be read as a small table
        whole = not (lines[start].startswith('|') and start and lines[start - 1].startswith('|')
                     or lines[min(end, notes - 1)].startswith('|') and end + 1 < notes and lines[end + 1].startswith('|')
                     and held == wanted and body_key(lines[end + 1]))
        flattened = filled == 1 and '^' in text and '^' not in lines[end] and '<su' not in lines[end]  # a power written as a plain letter
        if held == wanted and (filled > 1 or flattened) and whole:
            lines[start:end + 1] = [text + tail]
            return '\n'.join(lines)
    return content


def cell_formulas(page, boxes):
    """{index: text} of the table cells among boxes that hold one line of formula with a fraction or a root, read the way
    a displayed equation is."""
    bars = candidate_bars(page)
    if not bars:
        return {}
    chars, found = None, {}
    for index, box in enumerate(boxes):
        x0, y0, x1, y1 = box
        inside = [b for b in bars if b[0] >= x0 + 1 and b[1] <= x1 - 1 and y0 + 1 < b[2] < y1 - 1]
        if not inside:
            continue
        chars = page_chars(page) if chars is None else chars
        held = [c for c in chars if x0 < c.mid < x1 and y0 < (c.top + c.bottom) / 2 < y1]
        if not held:
            continue
        written = sum(c.text.count('/') for c in held)
        # the line's size is that of its largest letter: where scripts and small fractions outnumber the letters, the
        # usual size is theirs. That is the second try, for a cell with one outsize letter.
        letters = [c.size for c in held if c.text.isalpha()]
        for size in dict.fromkeys(([max(letters)] if letters else []) + [median(c.size for c in held)]):
            cell = Chars(copy.copy(c) for c in held)
            cell.dropped, cell.pieces = [], chars.pieces
            settle(cell, size, inside)
            pool = read(cell, inside, size)
            mains = [c.base for c in pool if c.piece or c.size >= .85 * size]
            if not mains or max(mains) - min(mains) > .8 * size:  # more than one line: the reading did not come together
                continue
            text = group(pool, size)[1]
            # a slash already written ("c/o") under an underline is no fraction
            if ('√' in text or text.count('/') > written) and balanced(text) and not re.search(r'[A-Za-z]{4,}', text):
                found[index] = text
                break
    return found


def equation_text(page, placed=None, coefficients=None):
    """Whole lines of the page's displayed equations: [(top of the line, text)], in reading order of the page.
    `placed`, when given, is filled with the lines that are displayed equations, not formulas within prose."""
    chars = page_chars(page)
    if not chars:
        return []
    size = median(c.size for c in chars)
    if not 5 <= size <= (40 if slide(page) else 16):
        return []
    bars = candidate_bars(page)
    space = word_space(chars, size)
    found = binomials(chars, bars, size)
    if coefficients is not None:
        coefficients.extend(found)
    add_tall_brackets(chars, bars, size)
    dropped = chars.dropped
    settle(chars, size, bars)
    pool = read(chars, bars, size)
    if not any(c.piece or c.text in RELATIONS or len(c.text) > 1 and '/' in c.text for c in pool):
        return []
    # lines of main-size items by baseline
    mains = sorted((c for c in pool if c.piece or c.size >= .85 * size), key=lambda c: c.base)
    lines = []
    for c in mains:
        if lines and abs(c.base - lines[-1][0]) < .35 * size:
            lines[-1][1].append(c)
            lines[-1][0] = median(m.base for m in lines[-1][1])
        else:
            lines.append([c.base, [c]])
    small = [c for c in pool if not (c.piece or c.size >= .85 * size)]
    result, inline = [], []
    for base, members in lines:
        members.sort(key=lambda c: c.x0)
        # split a line where there is a wide gap (a second column or a number at the margin)
        segments = [[members[0]]]
        for k, c in enumerate(members[1:], 1):
            numbered = c.text.isdigit() and k + 1 < len(members) and members[k + 1].text == ':' and c.x0 - segments[-1][-1].x1 > size
            covered = any(not (s.piece or s.size >= .85 * size) and abs(s.base - base) <= 1.15 * size
                          and s.x0 < c.x0 and s.x1 > segments[-1][-1].x1 - .3 * size for s in small)
            if numbered or c.x0 - segments[-1][-1].x1 > 2.2 * size and not (covered and c.x0 - segments[-1][-1].x1 < 4 * size):
                segments.append([])
            segments[-1].append(c)
        for segment in segments:
            relation = any(c.text in RELATIONS for c in segment)
            # a short statement such as "ϵ ∼ N(0, I)": a relation sign with a math symbol beside it, which the page's
            # own text reader often garbles (a bold italic letter comes out as a backslash)
            statement = relation and len(segment) <= 14 and any(ord(c.text[0]) > 0x370 and c.text not in RELATIONS for c in segment) \
                and any(ord(c.text[0]) > 0x370 and c.text in RELATIONS and c.text != '=' for c in segment)
            fractional = any(len(c.text) > 1 and '/' in c.text and segment[0].x0 <= c.x0 <= segment[-1].x1 and abs(c.base - base) < size
                             for c in small)  # a fraction in a script
            if not any(c.piece for c in segment) and not statement and not fractional and not (
                    relation and any(c.size < .85 * size for c in small
                                     if segment[0].x0 <= c.x0 <= segment[-1].x1 and abs(c.base - base) < size)):
                continue
            x0, x1 = segment[0].x0, segment[-1].x1
            attached = attach_small(segment, small, size, base)
            line = segment + attached
            if prose(line):
                for run in math_runs(segment, size, small, space):
                    inline.append((base, run))
                continue
            text = group(line, size)[1]
            numbered = re.match(r'\d+:', text)
            text = re.sub(r'^\d+:\s*', '', text)  # the number of a line of an algorithm
            if (statement or numbered) and not any(c.piece for c in segment) and not fractional and re.search(r'[A-Za-z]{2}', re.sub('|'.join(sorted(FUNCTIONS, key=len, reverse=True)), '', text)):
                continue  # a statement, or a numbered line of an algorithm, with words in it is pseudo-code
            if len(plain(text)) < 4:
                continue
            if not any(c.piece for c in segment) and re.search(r'[A-Za-z]{4,}', re.sub('|'.join(sorted(FUNCTIONS, key=len, reverse=True)), ' ', text)):
                continue  # no fraction, root or big sign in it, and words: running text, not a formula
            joined = joined_statements(text)
            if unsure(re.sub(r' (?:and|or) ', ' ', joined) if joined != text else text, line, pool, size, base, x0, x1) or unsafe_line(joined):
                kept = sound_prefix(line, pool, size, base, x0)
                if kept:
                    result.append((base, kept))
                continue
            result.append((base, joined))
            if placed is not None:
                placed.append(joined)
    for base, run in inline:
        extra = attach_small(run, small, size, base)
        line = run + extra
        relation = any(c.text in RELATIONS for c in run)
        shaped = any((c.piece or len(c.text) > 1 and c.size < .85 * size) and ('/' in c.text or '√' in c.text) for c in run + extra)  # a fraction or a root, not "min" with a subscript
        if len(run) < 3 and not shaped or not (relation or shaped) or any(c.piece and c.texty >= 2 for c in run):
            continue
        text = group(line, size)[1].replace('−→', '→')  # a long arrow is a minus and an arrow head
        low, high = min(c.top for c in line), max(c.bottom for c in line)
        if any(run[0].x0 - .6 * size <= d.x0 <= run[-1].x1 + .6 * size and d.y0 < high + .3 * size and d.y1 > low - .3 * size for d in dropped):
            continue  # a tall bracket round part of the formula was left out of the characters: the line would lose it
        if len(plain(text)) < 4 or re.match(r'[|‖]?[/=+\-−×·∈<>≤≥≈∼~→←≃≳≲≡≅≪≫∝]', text) and not re.match(r'[−-][∫∑∏]', text) or text[-1:] in '=+-×·,':
            continue
        if sum(text.count(c) for c in '([') != sum(text.count(c) for c in ')]') or unsure(text, line, pool, size, base, run[0].x0, run[-1].x1, inline=True) \
                or unsafe_line(text, inline=True):
            continue
        result.append((base, text))
    result.sort(key=lambda r: r[0])
    return [t for _, t in result]
