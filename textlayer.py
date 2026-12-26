"""Damaged text layers: private-use symbol codes, mojibake, doubled lines, and unreadable codes.

Some PDFs carry text that extracts as the wrong characters even though the page looks right: a symbol font
whose codes map to the private-use area (U+F0xx), UTF-8 read as Latin-1 ("cafÃ©"), or codes with no Unicode
value at all ("(cid:12)", control characters). The functions here repair what a fixed table can repair and
count what is left, so a page can be flagged. They work on plain strings and on the positioned characters.
"""
import re
import unicodedata
from difflib import SequenceMatcher

# Adobe Symbol encoding, as the private-use codes U+F020..U+F0FF of Office documents point at it.
_SYMBOL_LOW = (' !∀#∃%&∋()∗+,−./0123456789:;<=>?≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_‾αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼')
_SYMBOL_HIGH = {
    0xa0: '€', 0xa1: 'ϒ', 0xa2: '′', 0xa3: '≤', 0xa4: '⁄', 0xa5: '∞', 0xa6: 'ƒ', 0xa7: '♣', 0xa8: '♦', 0xa9: '♥',
    0xaa: '♠', 0xab: '↔', 0xac: '←', 0xad: '↑', 0xae: '→', 0xaf: '↓', 0xb0: '°', 0xb1: '±', 0xb2: '″', 0xb3: '≥',
    0xb4: '×', 0xb5: '∝', 0xb6: '∂', 0xb7: '•', 0xb8: '÷', 0xb9: '≠', 0xba: '≡', 0xbb: '≈', 0xbc: '…', 0xbf: '↵',
    0xc0: 'ℵ', 0xc1: 'ℑ', 0xc2: 'ℜ', 0xc3: '℘', 0xc4: '⊗', 0xc5: '⊕', 0xc6: '∅', 0xc7: '∩', 0xc8: '∪', 0xc9: '⊃',
    0xca: '⊇', 0xcb: '⊄', 0xcc: '⊂', 0xcd: '⊆', 0xce: '∈', 0xcf: '∉', 0xd0: '∠', 0xd1: '∇', 0xd2: '®', 0xd3: '©',
    0xd4: '™', 0xd5: '∏', 0xd6: '√', 0xd7: '⋅', 0xd8: '¬', 0xd9: '∧', 0xda: '∨', 0xdb: '⇔', 0xdc: '⇐', 0xdd: '⇑',
    0xde: '⇒', 0xdf: '⇓', 0xe0: '◊', 0xe1: '〈', 0xe5: '∑', 0xf1: '〉', 0xf2: '∫',
}
SYMBOL = {0xf000 + 0x20 + i: c for i, c in enumerate(_SYMBOL_LOW)}
SYMBOL.update({0xf000 + k: v for k, v in _SYMBOL_HIGH.items()})
WINGDINGS = {0xf0a7: '▪', 0xf0b7: '•', 0xf0d8: '➢', 0xf0fc: '✓', 0xf076: '❖', 0xf0a8: '◻', 0xf0e8: '→',
             0xf0fb: '✗', 0xf0fe: '☑', 0xf06e: '■', 0xf071: '❑', 0xf0a1: '○', 0xf09f: '•', 0xf0e0: '→'}
# The other thin arrows of Wingdings proper; only the font's name tells them from the Symbol font's signs.
WINGDINGS_ARROWS = {0xf0df: '←', 0xf0e1: '↑', 0xf0e2: '↓'}
# With no font to go by, a code both tables know is read as the bullet or tick it is almost always used for.
_AMBIGUOUS = {code: WINGDINGS[code] for code in WINGDINGS if code in SYMBOL and code != 0xf0b7}

PRIVATE = re.compile(r'[\uf020-\uf0ff]')
CID = re.compile(r'\(cid:\d+\)', re.IGNORECASE)
CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
_CONT = ('\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013\u2014\u2018-\u201a'
         '\u201c-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122')
MOJIBAKE = re.compile(rf'[\u00c2-\u00f4][{_CONT}]{{1,3}}')


def symbol_char(code, font=''):
    """The character a private-use code stands for in a symbol font, or None. The font's name picks the table."""
    name = font.casefold()
    if 'wingding' in name or 'webding' in name:
        arrow = WINGDINGS_ARROWS.get(code) if re.search(r'wingdings(?![ -]?[23])', name) else None
        return arrow or WINGDINGS.get(code)
    if 'symbol' in name:
        return SYMBOL.get(code)
    return _AMBIGUOUS.get(code) or SYMBOL.get(code)


def _bytes(run):
    try:
        return b''.join(c.encode('cp1252') if ord(c) > 255 else bytes([ord(c)]) for c in run)
    except UnicodeEncodeError:
        return None


def unmojibake(run):
    """A run of UTF-8 bytes shown as Latin-1/cp1252 letters -> the text it was, or the run itself when it was not."""
    data = _bytes(run)
    if data is None:
        return run
    try:
        fixed = data.decode('utf-8')
    except UnicodeDecodeError:
        return run
    # Only text in Latin, Greek, Cyrillic or the punctuation and symbol blocks counts; anything else is chance.
    plausible = all(ord(c) < 0x530 or 0x2000 <= ord(c) <= 0x2bff or 0xfb00 <= ord(c) <= 0xfb06 for c in fixed)
    return fixed if plausible and len(fixed) < len(run) else run


LEADER = re.compile(r'[ \t]*(?:\ufffd[ \t]?){3,}(?=[ \t]*(?:[\d$(\-\u2212\u2014|]|$))', re.MULTILINE)


def without_leaders(text):
    """A run of three or more unreadable characters is a dotted leader line (a row label dotted out to its figures),
    whose dot glyph has no character value: one space replaces it. Only a run that ends a line, a cell, or leads into a
    figure counts; a run inside a line of words is an unreadable word and stays, so that it is flagged."""
    return LEADER.sub(' ', text)


# A tall bracket drawn in pieces reaches the text as one private-use code per piece (Adobe's Symbol codes, which TeX's
# large-symbol font also gets). The top piece stands for the bracket and the other pieces add nothing.
TOPS = {'\uf8eb': '(', '\uf8ee': '[', '\uf8f1': '{', '\uf8f6': ')', '\uf8f9': ']', '\uf8fc': '}',
        '\uf8e8': '\u00ae', '\uf8e9': '\u00a9', '\uf8ea': '\u2122'}
PIECE = re.compile('[\uf8e5-\uf8fe]')


def whole_brackets(text):
    """Each bracket built from pieces written once; a line or list entry that held only further pieces goes."""
    if not PIECE.search(text):
        return text
    out = []
    for line in text.split('\n'):
        if PIECE.search(line):
            line = PIECE.sub(lambda m: TOPS.get(m.group(), ''), line)
            if line.strip() in ('', '-'):
                continue
        out.append(line)
    return '\n'.join(out)


def joined_entries(text):
    """A numbered entry (a Roman numeral and two spaces, then a title ending in a bracketed part range) that breaks
    across lines is one line again, whatever lies between: 'I  Office of ... for' / 'Grants (Parts 2' ... '199)'."""
    entry = re.compile(r'[IVXLC]+ {2}\S')
    lines, out, i = text.split('\n'), [], 0
    while i < len(lines):
        line = lines[i]
        if entry.match(line) and not line.rstrip().endswith(')'):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            nxt = lines[j] if j < len(lines) else ''
            if nxt.rstrip().endswith(')') and not entry.match(nxt) and not nxt.isupper() and len(nxt) < 90:
                joined = re.sub(r'(?<=\S) {2,}', ' ', line.rstrip() + ' ' + nxt.strip())
                out.append(re.sub(r'(\d\u2014) (?=\d)', r'\1', joined))  # a range split at its dash
                i = j + 1
                continue
        out.append(line)
        i += 1
    return '\n'.join(out)


# Accent signs TeX prints as characters of their own, and the combining mark each stands for.
OVERLAID = {'\u00b4': '\u0301', '`': '\u0300', '\u02c6': '\u0302', '\u02dc': '\u0303', '\u00a8': '\u0308',
            '\u02da': '\u030a', '\u02c7': '\u030c'}


def overlaid_accents(spans, words):
    """{word as read: word with its accents joined} for accent signs drawn over the letter that follows them.
    spans is the page's text trace (characters with their boxes, in drawing order)."""
    chars = [(chr(c[0]), c[3]) for span in spans for c in span['chars']]
    pairs, leaning = set(), set()
    for (mark, a), (letter, b) in zip(chars, chars[1:]):
        if mark in OVERLAID and letter.isalpha() and b[0] < (a[0] + a[2]) / 2 < b[2] and abs(a[3] - b[3]) < .5 * (b[3] - b[1]):
            pairs.add(mark + letter)
            # an accent sits over the middle of its letter; a sign that only leans on it was typed before it
            if abs((a[0] + a[2]) - (b[0] + b[2])) > .5 * (b[2] - b[0]):
                leaning.add(mark + letter)
    # TeX also sets a diaeresis beside its letter, with no overlap to see; inside a word it can only belong to the next
    beside = {word: fixed for word in words for fixed in
              [re.sub('(?<=[^\\W\\d_])\u00a8([aeiouAOU])', lambda m: unicodedata.normalize('NFC', m[1] + '\u0308'), word)]
              if fixed != word}
    if not pairs:
        return beside
    # an acute sign used as an apostrophe ("Lord\u00b4s") overlaps the next letter as an accent does
    apostrophe = lambda m: m[0][0] == '\u00b4' and m.start() and m.string[m.start() - 1].isalpha() and (re.match(
        r'(?:s|t|d|m|re|ve|ll)(?![^\W\d_])', m.string[m.start() + 1:])
        # also O\u00b4Connor and l\u00b4eau, where the sign is off the middle of the letter after it
        or m[0] in leaning and re.search(r'(?<![^\W\d_])[OLDld]$', m.string[:m.start()]))
    join = lambda m: unicodedata.normalize('NFC', {'\u0131': 'i', '\u0237': 'j'}.get(m[0][1], m[0][1]) + OVERLAID[m[0][0]]) \
        if m[0] in pairs and not apostrophe(m) else m[0]
    pattern = re.compile('[' + re.escape(''.join(OVERLAID)) + r'][^\W\d_]')
    return {**beside, **{word: fixed for word in words for fixed in [pattern.sub(join, word)] if fixed != word}}


def composed(text, fixes):
    """The text with each word of overlaid_accents written with its accents joined."""
    for word in sorted(fixes, key=len, reverse=True):
        # the spelling escaped for a table cell first, as the plain one is found inside it
        text = text.replace(word.replace('`', '\\`'), fixes[word]).replace(word, fixes[word])
    return text


def fix_text(text):
    """Private-use symbol codes and mojibake in a string, repaired where a table says what they are."""
    text = without_leaders(text)
    # A triangle bullet of Wingdings 3 shares its code with the Symbol font's closing brace; alone at the start of a
    # line, with no opening brace anywhere, it is the bullet.
    if '\uf07d' in text and '\uf07b' not in text:
        text = re.sub(r'(?m)^([ \t]*)\uf07d(?=[ \t]+\S)', '\\1•', text)
    # Word's maths font often gives its root sign the code of a Sinhala letter: with no Sinhala beside it, it is the root.
    text = re.sub('\u0da5(?![\u0d80-\u0dff])', '√', text) if not re.search('[\u0d80-\u0da4\u0da6-\u0dff]', text) else text
    if PRIVATE.search(text):
        text = PRIVATE.sub(lambda m: symbol_char(ord(m.group())) or m.group(), text)
    if MOJIBAKE.search(text):
        text = MOJIBAKE.sub(lambda m: unmojibake(m.group()), text)
    text = re.sub(r'(?<=\d)\u00a5(?=\$)', '\u2013', text)  # a dash between two dollar amounts, drawn on the code of the yen sign
    text = text.replace('\u2206', '\u0394')  # the increment sign TeX fonts give a capital delta
    return text.replace('\u223c=', '\u2245')  # LaTeX draws \\cong as a tilde and an equals sign


def repair_chars(result):
    """Merge mojibake runs among positioned characters ((Char, mode, object) triples, in drawing order)."""
    out, i = [], 0
    while i < len(result):
        char = result[i][0]
        if '\u00c2' <= char.c <= '\u00f4' and len(char.c) == 1:
            j = i + 1
            while j < len(result) and j < i + 4 and len(result[j][0].c) == 1 and re.fullmatch(f'[{_CONT}]', result[j][0].c):
                j += 1
            for stop in range(j, i + 1, -1):
                fixed = unmojibake(''.join(r[0].c for r in result[i:stop]))
                if len(fixed) == 1:
                    last = result[stop - 1][0]
                    char.c, char.advance = fixed, char.advance + sum(r[0].advance for r in result[i + 1:stop])
                    char.x1, char.y1 = max(char.x1, last.x1), max(char.y1, last.y1)
                    out.append(result[i])
                    i = stop
                    break
            else:
                out.append(result[i])
                i += 1
            continue
        out.append(result[i])
        i += 1
    return out


# A word in capitals except for letters with neither ascender nor descender ("TAx", "ExPENDITuRES").
ODD_CAPITALS = re.compile(r'\b(?=(?:[a-z]*[A-Z]){2})(?=[A-Z]*[acemnorsuvwxz])[A-Zacemnorsuvwxz]{3,}\b')


def capital_case(text, page):
    """Write a word in capitals where its few lowercase letters are drawn as tall as the capitals.

    Some small-caps headings keep a lowercase code on a few of their capital glyphs ("TAx" prints TAX). A real mixed
    spelling such as MeV or mAP draws its lowercase letters short, so it stays as it is."""
    odd = set(ODD_CAPITALS.findall(text))
    if not odd:
        return text
    letters = [(c['c'], c['origin'][1] - c['ink'][1] if c['ink'] else None)
               for block in page.get_text('rawdict')['blocks'] for line in block.get('lines', ())
               for span in line['spans'] for c in span['chars'] if c['c'].isalnum()]
    drawn = ''.join(c[0] if len(c) == 1 else '?' for c, _ in letters).lower()
    for word in odd:
        found = []  # for each place the word is printed: whether its lowercase letters stand as tall as its first
        for match in re.finditer(re.escape(word.lower()), drawn):
            span = letters[match.start():match.end()]
            first, reference = span[0]
            if not (word[0].isupper() and first.isupper() and reference):
                continue  # it must start on a printed capital, which the others are measured against
            short = [height for letter, (_, height) in zip(word, span) if letter.islower() and height]
            if short:
                found.append(min(short) >= .93 * reference)
        if any(found):  # the text replaced is this exact odd spelling, so other places of the word do not count
            text = re.sub(rf'\b{word}\b', word.upper(), text)
    return text


def damage(text):
    """Counts of what is still unreadable in a text."""
    return {'cid': len(CID.findall(text)), 'private': len(PRIVATE.findall(text)) + len(re.findall('[\ue000-\uefff]', text)),
            'control': len(CONTROL.findall(text)), 'replacement': text.count('\ufffd')}


def _bad(token):
    return bool(CID.search(token) or PRIVATE.search(token) or CONTROL.search(token) or '\ufffd' in token)


def repair_lines(content, page_text):
    """Fill damaged words of a reading from the page's own text, where the two agree on the surroundings.

    A damaged word is replaced by the word the page text has in the same place: with its neighbours the same,
    or, for a word that is part damage and part letters ("(cid:15)-greedy"), the only word of that shape.
    Nothing is changed when more than one answer fits.
    """
    page = page_text.split()
    lines, changed = content.split('\n'), False
    for n, line in enumerate(lines):
        tokens = line.split(' ')
        if not any(_bad(t) for t in tokens) or line.lstrip().startswith('|'):
            continue
        for i, token in enumerate(tokens):
            if not _bad(token):
                continue
            before = tokens[i - 1] if i and tokens[i - 1] and not _bad(tokens[i - 1]) else None
            after = tokens[i + 1] if i + 1 < len(tokens) and tokens[i + 1] and not _bad(tokens[i + 1]) else None
            parts = _split_damage(token)
            shape = re.compile(''.join(r'\S{1,3}' if k % 2 else re.escape(part) for k, part in enumerate(parts)))
            compound = any(parts[::2])
            found = set()
            for j, word in enumerate(page):
                if _bad(word) or not shape.fullmatch(word):
                    continue
                if before is None and after is None and not compound:
                    continue  # a bare damaged word needs a neighbour to say which word it was
                if (before is None or (j and page[j - 1] == before)) and (after is None or (j + 1 < len(page) and page[j + 1] == after)):
                    found.add(word)
                elif compound and before is None and after is None:
                    found.add(word)
            if len(found) == 1:
                tokens[i] = found.pop()
                changed = True
        lines[n] = ' '.join(tokens)
    return '\n'.join(lines) if changed else content


def _split_damage(token):
    """The token cut at its damaged parts: letters, then a '' where the damage was, and so on."""
    parts, last = [], 0
    for m in re.finditer(r'\(cid:\d+\)|[\uf020-\uf0ff\ue000-\uefff\ufffd\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', token, re.IGNORECASE):
        parts += [token[last:m.start()], '']
        last = m.end()
    return parts + [token[last:]]


def drop_doubled_lines(content, page_text):
    """A line the reading repeats directly more often than the page text has it (text drawn twice for a bold look)."""
    def squash(s):
        return ' '.join(s.split())

    held = {}
    for line in page_text.splitlines():
        held[squash(line)] = held.get(squash(line), 0) + 1
    out, last, run = [], None, 0
    for line in content.split('\n'):
        key = squash(line)
        run = run + 1 if key and key == last else 1
        last = key
        if run > max(held.get(key, 0), 1) and held.get(key, 0) >= 1 and len(key) >= 8 and not key.startswith('|'):
            continue
        out.append(line)
    return '\n'.join(out)


_CODE = re.compile(r'\(cid:(\d+)\)|([\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd])', re.IGNORECASE)


def learn_ligatures(content, page_text):
    """Fill a damaged code that stands for the same letters wherever the page uses it (a lost "ti" ligature).

    A font that draws "ti" as one glyph with no Unicode value leaves "Produc(cid:31)vity". Where the page spells such
    a word out elsewhere ("productivity", in any case), that word says what the code was; the code is then filled
    in everywhere it stands, the title in capitals included. Nothing is changed when two different answers fit.
    """
    answer = ligature_codes(content, page_text)
    if not answer:
        return content

    def put(m):
        return answer.get(m.group(1) or m.group(2), m.group())

    return _CODE.sub(put, content)


def _vocabulary(text):
    return {w.casefold() for w in re.findall(r"[A-Za-z]{3,}", text)}


def ligature_codes(content, page_text):
    """What each damaged code of the content stands for, where the page's own words say so (see learn_ligatures)."""
    words = _vocabulary(page_text + ' ' + content)
    votes = {}
    for token in re.findall(r'[^ \t\r\n]+', content):
        marks = list(_CODE.finditer(token))
        if len(marks) != 1:
            continue
        m = marks[0]
        code = m.group(1) or m.group(2)
        head, tail = token[:m.start()], token[m.end():]
        head, tail = re.sub(r'^[^A-Za-z]+', '', head), re.sub(r'[^A-Za-z]+$', '', tail)
        if not head and not tail or _bad(head) or _bad(tail) or not re.fullmatch(r'[A-Za-z]*', head + tail):
            continue
        shape = re.compile(re.escape(head.casefold()) + '([a-z]{2,3})' + re.escape(tail.casefold()))
        found = {m2.group(1) for w in words if (m2 := shape.fullmatch(w))}
        if len(found) == 1:
            votes.setdefault(code, set()).add(found.pop())
    return {code: next(iter(found)) for code, found in votes.items() if len(found) == 1}


def close_ligature_gaps(text, letters, vocabulary_text):
    """Words a lost ligature split in two ("Produc vity") joined again with the letters the page's other lines show."""
    if not letters:
        return text
    words = _vocabulary(vocabulary_text)

    tokens = text.split(' ')
    out = []
    for token in tokens:
        if out and re.fullmatch(r'[A-Za-z]{2,}', token) and re.fullmatch(r'[A-Za-z]+', out[-1]):
            for ligature in letters:
                if (out[-1] + ligature + token).casefold() in words:
                    out[-1] += ligature + token
                    break
            else:
                out.append(token)
        else:
            out.append(token)
    return ' '.join(out)


# Mathematical italic, Latin and Greek, and the italic h that Unicode keeps among the letter-like symbols.
MATH_ITALIC = re.compile('[\u210e\U0001d434-\U0001d467\U0001d6e2-\U0001d71b]')


def plain_italics(text):
    """Formula letters in mathematical italic written as ordinary letters.

    The slant says nothing a reader needs and each such letter costs several tokens. Bold, script and
    double-struck letters stay as they are: they tell one symbol from another.
    """
    return MATH_ITALIC.sub(lambda m: unicodedata.normalize('NFKC', m[0]), text)
