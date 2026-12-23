"""Read a Word (.docx) file straight from its XML and write Markdown.

to_markdown(path, flags, grid) covers headings, bold, italic, strike-through, superscript
and subscript, links (including link fields), bulleted and numbered lists with the
numbers Word shows, nested lists, tables with merged cells, footnotes and endnotes,
equations (written as LaTeX), pictures, text boxes, content controls and tracked changes
(insertions kept, deletions left out). Comments, headers, footers, deleted text and
similar extras are read separately by office.word_extras.

grid(html, flags) squares up merged table cells (office.word_table_grid); it is passed
in so that table problems are flagged in one place.
"""
import html
import posixpath
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from flagcodes import coded

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
WP = '{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}'
V = '{urn:schemas-microsoft-com:vml}'
O = '{urn:schemas-microsoft-com:office:office}'
MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'

# ----- Equations (Office Math) to LaTeX

SYMBOLS = {
    'α': r'\alpha', 'β': r'\beta', 'γ': r'\gamma', 'δ': r'\delta', 'ε': r'\varepsilon', 'ϵ': r'\epsilon',
    'ζ': r'\zeta', 'η': r'\eta', 'θ': r'\theta', 'ϑ': r'\vartheta', 'ι': r'\iota', 'κ': r'\kappa',
    'λ': r'\lambda', 'μ': r'\mu', 'ν': r'\nu', 'ξ': r'\xi', 'π': r'\pi', 'ϖ': r'\varpi', 'ρ': r'\rho',
    'ϱ': r'\varrho', 'σ': r'\sigma', 'ς': r'\varsigma', 'τ': r'\tau', 'υ': r'\upsilon', 'φ': r'\varphi',
    'ϕ': r'\phi', 'χ': r'\chi', 'ψ': r'\psi', 'ω': r'\omega', 'Γ': r'\Gamma', 'Δ': r'\Delta',
    'Θ': r'\Theta', 'Λ': r'\Lambda', 'Ξ': r'\Xi', 'Π': r'\Pi', 'Σ': r'\Sigma', 'Υ': r'\Upsilon',
    'Φ': r'\Phi', 'Ψ': r'\Psi', 'Ω': r'\Omega',
    '×': r'\times', '÷': r'\div', '±': r'\pm', '∓': r'\mp', '≤': r'\le', '≥': r'\ge', '≠': r'\ne',
    '≈': r'\approx', '≡': r'\equiv', '∞': r'\infty', '→': r'\to', '←': r'\leftarrow', '⇒': r'\Rightarrow',
    '⇐': r'\Leftarrow', '⇔': r'\Leftrightarrow', '↔': r'\leftrightarrow', '∈': r'\in', '∉': r'\notin',
    '⊂': r'\subset', '⊆': r'\subseteq', '⊃': r'\supset', '⊇': r'\supseteq', '∪': r'\cup', '∩': r'\cap',
    '∅': r'\emptyset', '∀': r'\forall', '∃': r'\exists', '¬': r'\neg', '∧': r'\wedge', '∨': r'\vee',
    '∂': r'\partial', '∇': r'\nabla', '·': r'\cdot', '⋅': r'\cdot', '…': r'\ldots', '⋯': r'\cdots',
    '∝': r'\propto', '∼': r'\sim', '≪': r'\ll', '≫': r'\gg', '∠': r'\angle', '⊥': r'\perp',
    '∥': r'\parallel', '∘': r'\circ', '⊕': r'\oplus', '⊗': r'\otimes', 'ℏ': r'\hbar', 'ℓ': r'\ell',
    'ℝ': r'\mathbb{R}', 'ℕ': r'\mathbb{N}', 'ℤ': r'\mathbb{Z}', 'ℚ': r'\mathbb{Q}', 'ℂ': r'\mathbb{C}',
    '°': r'^{\circ}', '−': '-', '∗': '*', '′': "'", '″': "''", '\\': r'\backslash',
    '{': r'\{', '}': r'\}', '#': r'\#', '%': r'\%', '$': r'\$', '_': r'\_', '~': r'\sim',
}
NARY = {'∑': r'\sum', '∏': r'\prod', '∐': r'\coprod', '∫': r'\int', '∬': r'\iint', '∭': r'\iiint',
        '∮': r'\oint', '⋃': r'\bigcup', '⋂': r'\bigcap', '⋁': r'\bigvee', '⋀': r'\bigwedge'}
DELIMITERS = {'': '.', '{': r'\{', '}': r'\}', '‖': r'\|', '⟨': r'\langle', '⟩': r'\rangle', '〈': r'\langle',
              '〉': r'\rangle', '⌊': r'\lfloor', '⌋': r'\rfloor', '⌈': r'\lceil', '⌉': r'\rceil'}
ACCENTS = {'\u0302': r'\hat', '\u0303': r'\tilde', '\u0307': r'\dot', '\u0308': r'\ddot', '\u0304': r'\bar',
           '\u0305': r'\bar', '\u20d7': r'\vec', '\u030c': r'\check', '\u0301': r'\acute', '\u0300': r'\grave',
           '\u0306': r'\breve'}
FUNCTIONS = set('sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh coth log ln lg exp lim '
                'max min sup inf det dim ker gcd deg arg Pr'.split())
# Command -> the character Word stores, so office.missing_text can compare equations.
INVERSE = {**{v: k for k, v in SYMBOLS.items() if v.startswith('\\')},
           **{v: k for k, v in NARY.items()}, **{'\\' + f: f for f in FUNCTIONS}}


def _val(element, path, default=None):
    found = element.find(path)
    return default if found is None else found.get(M + 'val', default)


def _on(element, path):
    found = element.find(path)
    return found is not None and found.get(M + 'val', 'on') in ('1', 'on', 'true')


def _group(text):
    """A base for a power or index: one character or one command needs no braces."""
    text = text.strip()
    return text if len(text) == 1 or re.fullmatch(r'\\[A-Za-z]+', text) else '{' + text + '}'


def _math_text(text):
    out = []
    for char in text:
        if 0x1D400 <= ord(char) <= 0x1D7FF:  # mathematical italic and bold letters
            char = unicodedata.normalize('NFKC', char)
        command = SYMBOLS.get(char, char)
        out.append(command + (' ' if re.search(r'\\[A-Za-z]+$', command) else ''))
    return ''.join(out)


def latex(e):
    """LaTeX for an Office Math element."""
    if e.tag == W + 't':
        return _math_text(e.text or '')
    if e.tag in (W + 'del', W + 'moveFrom'):
        return ''
    if not e.tag.startswith(M):
        return ''.join(latex(c) for c in e)
    name = e.tag[len(M):]
    if name.endswith('Pr'):
        return ''

    def part(child):
        found = e.find(M + child)
        return '' if found is None else ''.join(latex(c) for c in found)

    if name == 'r':
        return _math_text(''.join(t.text or '' for t in e if t.tag in (M + 't', W + 't')))
    if name == 'f':
        kind = _val(e, f'{M}fPr/{M}type', 'bar')
        if kind == 'lin':
            return f"{part('num')}/{part('den')}"
        if kind == 'noBar':
            return f"{{{part('num')} \\atop {part('den')}}}"
        return f"\\frac{{{part('num')}}}{{{part('den')}}}"
    if name == 'sSup':
        return f"{_group(part('e'))}^{{{part('sup')}}}"
    if name == 'sSub':
        return f"{_group(part('e'))}_{{{part('sub')}}}"
    if name == 'sSubSup':
        return f"{_group(part('e'))}_{{{part('sub')}}}^{{{part('sup')}}}"
    if name == 'sPre':
        return f"{{}}_{{{part('sub')}}}^{{{part('sup')}}}{part('e')}"
    if name == 'rad':
        degree = part('deg')
        if _on(e, f'{M}radPr/{M}degHide') or not degree:
            return f"\\sqrt{{{part('e')}}}"
        return f"\\sqrt[{degree}]{{{part('e')}}}"
    if name == 'nary':
        char = _val(e, f'{M}naryPr/{M}chr', '∫')
        out = NARY.get(char, _math_text(char).strip())
        if not _on(e, f'{M}naryPr/{M}subHide') and part('sub'):
            out += f"_{{{part('sub')}}}"
        if not _on(e, f'{M}naryPr/{M}supHide') and part('sup'):
            out += f"^{{{part('sup')}}}"
        return f"{out} {part('e')}"
    if name == 'd':
        begin, end = _val(e, f'{M}dPr/{M}begChr', '('), _val(e, f'{M}dPr/{M}endChr', ')')
        separator = _val(e, f'{M}dPr/{M}sepChr', '|')
        inner = f' {DELIMITERS.get(separator, separator)} '.join(''.join(latex(c) for c in x) for x in e.findall(M + 'e'))
        return f'\\left{DELIMITERS.get(begin, begin)} {inner} \\right{DELIMITERS.get(end, end)}'
    if name == 'func':
        function = part('fName').strip()
        if function in FUNCTIONS:
            function = '\\' + function
        return f"{function} {part('e')}"
    if name in ('limLow', 'limUpp'):
        base = part('e').strip()
        base = '\\' + base if base in FUNCTIONS else _group(base)
        return f"{base}{'_' if name == 'limLow' else '^'}{{{part('lim')}}}"
    if name == 'acc':
        char = _val(e, f'{M}accPr/{M}chr', chr(0x302))
        if char in ACCENTS:
            return f"{ACCENTS[char]}{{{part('e')}}}"
        return f"\\overset{{{_math_text(char).strip()}}}{{{part('e')}}}"
    if name == 'bar':
        command = '\\overline' if _val(e, f'{M}barPr/{M}pos', 'bot') == 'top' else '\\underline'
        return f"{command}{{{part('e')}}}"
    if name == 'groupChr':
        char = _val(e, f'{M}groupChrPr/{M}chr', '⏟')
        if char in '⏟︸':
            return f"\\underbrace{{{part('e')}}}"
        if char in '⏞︷':
            return f"\\overbrace{{{part('e')}}}"
        command = r'\overset' if _val(e, f'{M}groupChrPr/{M}pos', 'bot') == 'top' else r'\underset'
        return f"{command}{{{_math_text(char).strip()}}}{{{part('e')}}}"
    if name == 'borderBox':
        return f"\\boxed{{{part('e')}}}"
    if name == 'm':
        rows = [' & '.join(''.join(latex(c) for c in x) for x in row.findall(M + 'e')) for row in e.findall(M + 'mr')]
        return '\\begin{matrix} ' + r' \\ '.join(rows) + r' \end{matrix}'
    if name == 'eqArr':
        rows = [''.join(latex(c) for c in x) for x in e.findall(M + 'e')]
        return '\\begin{aligned} ' + r' \\ '.join(rows) + r' \end{aligned}'
    return ''.join(latex(c) for c in e)  # oMath, e, num, sub, box, phant and others


def plain_math(text):
    """Equation LaTeX turned back into the characters Word stores, for text comparison."""
    return re.sub(r'\\mathbb\{[A-Z]\}|\\[A-Za-z]+', lambda m: INVERSE.get(m.group(), ''), text)


def math_bars(latex_text):
    '''LaTeX with its bars written as commands, so it can stand in a Markdown table.'''
    return latex_text.replace('\\|', '\\Vert ').replace('|', '\\vert ')


# ----- Markdown text

def escape(text):
    """Escape characters that would otherwise turn ordinary text into Markdown."""
    text = re.sub(r'\\(?=[!-/:-@\[-`{-~]|$)', r'\\\\', text)  # also at the end: a marker may follow
    text = re.sub(r'&(?=#?[A-Za-z0-9]+;)', r'\\&', text)
    text = re.sub(r'([*`$])', r'\\\1', text)
    text = re.sub(r'(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])', r'\\_', text)
    text = re.sub(r'\[(?=\^)', r'\\[', text)
    text = re.sub(r'\](?=[(\[:])', r'\\]', text)
    text = re.sub(r'<(?=[A-Za-z/!?])', r'\\<', text)
    return re.sub(r'~(?=~)', r'\\~', text)


def escape_lines(text):
    """Escape what would start a heading, list, quote or rule at the start of a line."""
    out = []
    for line in text.split('\n'):
        line = line.lstrip()
        if re.match(r'(#{1,6}|[-+])(\s|$)|(-+|=+)\s*$|>', line):
            line = '\\' + line
        else:
            line = re.sub(r'^(\d{1,9})([.)])(?=\s|$)', r'\1\\\2', line)
        out.append(line)
    return '\n'.join(out)


# Characters of the old Symbol and Wingdings fonts that Word stores as w:sym codes.
SYMBOL_FONT = dict(zip(range(0x41, 0x5B), 'ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ'))
SYMBOL_FONT.update(zip(range(0x61, 0x7B), 'αβχδεφγηιϕκλμνοπθρστυϖωξψζ'))
SYMBOL_FONT.update({0x22: '∀', 0x24: '∃', 0x27: '∋', 0x2A: '∗', 0x2D: '−', 0x40: '≅', 0x5C: '∴', 0x5E: '⊥',
                    0xA2: '′', 0xA3: '≤', 0xA5: '∞', 0xA7: '♣', 0xA8: '♦', 0xA9: '♥', 0xAA: '♠', 0xAB: '↔',
                    0xAC: '←', 0xAD: '↑', 0xAE: '→', 0xAF: '↓', 0xB0: '°', 0xB1: '±', 0xB2: '″', 0xB3: '≥',
                    0xB4: '×', 0xB5: '∝', 0xB6: '∂', 0xB7: '•', 0xB8: '÷', 0xB9: '≠', 0xBA: '≡', 0xBB: '≈',
                    0xBC: '…', 0xC4: '⊗', 0xC5: '⊕', 0xC6: '∅', 0xC7: '∩', 0xC8: '∪', 0xC9: '⊃', 0xCA: '⊇',
                    0xCB: '⊄', 0xCC: '⊂', 0xCD: '⊆', 0xCE: '∈', 0xCF: '∉', 0xD0: '∠', 0xD1: '∇', 0xD6: '√',
                    0xD7: '⋅', 0xD8: '¬', 0xD9: '∧', 0xDA: '∨', 0xDB: '⇔', 0xDC: '⇐', 0xDE: '⇒', 0xE5: '∑',
                    0xF2: '∫'})
SYMBOL_FONT.update({c: chr(c) for c in range(0x20, 0x7F) if c not in SYMBOL_FONT})
WINGDINGS = {0xFC: '✓', 0xFB: '✗', 0xFD: '☒', 0xFE: '☑', 0x6F: '☐', 0xA8: '☐', 0x6C: '●', 0x6E: '■', 0xA7: '▪',
             0x9F: '•', 0xD8: '➢', 0xE0: '→', 0xE8: '➔'}


def symbol_text(font, code):
    """Unicode for a w:sym character, or None when it cannot be identified."""
    if not 0xE000 <= code <= 0xF8FF:
        return chr(code)
    low = code & 0xFF
    font = (font or '').lower()
    if font == 'symbol':
        return SYMBOL_FONT.get(low)
    if font.startswith('wingdings') and font in ('wingdings', 'wingdings 1'):
        return WINGDINGS.get(low)
    return None


def link_address(target):
    return target.replace(' ', '%20').replace('(', '%28').replace(')', '%29')


def hyperlink_target(instruction):
    """Address of a HYPERLINK field instruction, or None."""
    parts = re.findall(r'\\[A-Za-z]\s+"[^"]*"|"[^"]*"|\\[A-Za-z]|\S+', instruction.strip())
    if not parts or parts[0].upper() != 'HYPERLINK':
        return None
    address, anchor = '', ''
    for item in parts[1:]:
        if item.startswith('\\l'):
            anchor = item[2:].strip().strip('"')
        elif not item.startswith('\\') and not address:
            address = item.strip('"')
    return (address + ('#' + anchor if anchor else '')) or None


def number_text(number, kind):
    if kind in ('lowerLetter', 'upperLetter'):
        letter = chr(ord('a') + (number - 1) % 26) * ((number - 1) // 26 + 1) if number > 0 else str(number)
        return letter.upper() if kind == 'upperLetter' else letter
    if kind in ('lowerRoman', 'upperRoman') and 0 < number < 4000:
        out = ''
        for value, numeral in ((1000, 'm'), (900, 'cm'), (500, 'd'), (400, 'cd'), (100, 'c'), (90, 'xc'),
                               (50, 'l'), (40, 'xl'), (10, 'x'), (9, 'ix'), (5, 'v'), (4, 'iv'), (1, 'i')):
            while number >= value:
                out, number = out + numeral, number - value
        return out.upper() if kind == 'upperRoman' else out
    if kind == 'decimalZero':
        return f'{number:02d}'
    return str(number)


# ----- Document parts

def _read(z, name):
    try:
        return ElementTree.fromstring(z.read(name))
    except KeyError:
        return None


def _relationships(z, part):
    folder, base = posixpath.split(part)
    root = _read(z, posixpath.join(folder, '_rels', base + '.rels'))
    found = {}
    for rel in (root if root is not None else []):
        target, external = rel.get('Target', ''), rel.get('TargetMode') == 'External'
        if not external:
            target = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(folder, target))
        found[rel.get('Id')] = (rel.get('Type', '').rsplit('/', 1)[-1], target)
    return found


def _on_off(element):
    return element is not None and element.get(W + 'val', 'true').lower() not in ('0', 'false', 'off', 'none')


def _wval(element, path, default=None):
    if element is None:
        return default
    found = element.find(path)
    return default if found is None else found.get(W + 'val', default)


class Styles:
    def __init__(self, root):
        self.by_id = {s.get(W + 'styleId'): s for s in (root.iter(W + 'style') if root is not None else [])}

    def chain(self, style):
        seen = set()
        while style in self.by_id and style not in seen:
            seen.add(style)
            yield self.by_id[style]
            style = _wval(self.by_id[style], W + 'basedOn')

    def heading(self, style):
        for s in self.chain(style):
            name = (_wval(s, W + 'name') or s.get(W + 'styleId') or '').lower()
            if name == 'title':
                return 1
            found = re.fullmatch(r'heading ?([1-9])', name)
            if found:
                return int(found.group(1))
        level = next((_wval(s, f'{W}pPr/{W}outlineLvl') for s in self.chain(style)
                      if s.find(f'{W}pPr/{W}outlineLvl') is not None), None)
        return int(level) + 1 if level is not None and level.isdigit() and int(level) < 9 else None

    def numbering(self, style):
        return next((s.find(f'{W}pPr/{W}numPr') for s in self.chain(style)
                     if s.find(f'{W}pPr/{W}numPr') is not None), None)

    def run_property(self, style, tag):
        return next((s.find(f'{W}rPr/{W}{tag}') for s in self.chain(style)
                     if s.find(f'{W}rPr/{W}{tag}') is not None), None)


class Numbering:
    """List definitions and running counters, giving each item the label Word shows."""

    def __init__(self, root):
        self.abstract, self.nums, self.counters, self.started = {}, {}, {}, set()
        self.linked = {}
        if root is None:
            return
        owners, users = {}, {}
        for definition in root.iter(W + 'abstractNum'):
            number = definition.get(W + 'abstractNumId')
            self.abstract[number] = {
                int(level.get(W + 'ilvl', '0')): self._level(level) for level in definition.findall(W + 'lvl')}
            if _wval(definition, W + 'styleLink'):
                owners[_wval(definition, W + 'styleLink')] = number
            if _wval(definition, W + 'numStyleLink'):
                users[number] = _wval(definition, W + 'numStyleLink')
        # A list that uses a list style takes its levels from the definition that owns the style.
        self.linked = {number: owners[name] for number, name in users.items() if name in owners}
        for num in root.iter(W + 'num'):
            overrides = {}
            for override in num.findall(W + 'lvlOverride'):
                entry = {}
                if override.find(W + 'startOverride') is not None:
                    entry['start'] = int(_wval(override, W + 'startOverride', '1'))
                if override.find(W + 'lvl') is not None:
                    entry['level'] = self._level(override.find(W + 'lvl'))
                overrides[int(override.get(W + 'ilvl', '0'))] = entry
            self.nums[num.get(W + 'numId')] = (_wval(num, W + 'abstractNumId'), overrides)

    @staticmethod
    def _level(level):
        start = _wval(level, W + 'start', '1')
        return {'format': _wval(level, W + 'numFmt', 'decimal'), 'text': _wval(level, W + 'lvlText', ''),
                'start': int(start) if start.lstrip('-').isdigit() else 1}

    def label(self, num_id, depth):
        """Advance the counter; return ('ordered', '3.'), ('bullet', ''), ('labelled', 'a)'),
        ('plain', '') or None when this is not a list."""
        if num_id not in self.nums:
            return None
        abstract, overrides = self.nums[num_id]
        abstract = self.linked.get(abstract, abstract)
        levels = dict(self.abstract.get(abstract, {}))
        levels.update({d: o['level'] for d, o in overrides.items() if 'level' in o})
        if depth not in levels:
            return None
        start = lambda d: overrides.get(d, {}).get('start', levels.get(d, {'start': 1})['start'])
        counts = self.counters.setdefault(abstract, {})
        if num_id not in self.started:
            self.started.add(num_id)
            if any('start' in o for o in overrides.values()):
                counts.clear()
        counts[depth] = counts[depth] + 1 if depth in counts else start(depth)
        for deeper in [d for d in counts if d > depth]:
            del counts[deeper]
        level = levels[depth]
        if level['format'] == 'none':
            return ('plain', '')
        if level['format'] == 'bullet':
            return ('bullet', '')
        if level['format'] == 'decimal' and re.fullmatch(rf'%{depth + 1}[.)]', level['text']):
            return ('ordered', f"{counts[depth]}{level['text'][-1]}")

        def number(match):
            d = int(match.group(1)) - 1
            return number_text(counts.get(d, start(d)), levels.get(d, {'format': 'decimal'})['format'])
        return ('labelled', re.sub(r'%([1-9])', number, level['text']).strip())


def _find(element, tags, stop=(W + 'txbxContent', MC + 'Fallback')):
    """Matching descendants, not looking inside text boxes or fallback copies."""
    for child in element:
        if child.tag in tags:
            yield child
        elif child.tag not in stop:
            yield from _find(child, tags, stop)


class Reader:
    def __init__(self, z, part):
        self.z, self.rels, self.unknown_symbols, self.chunks = z, _relationships(z, part), {}, 0
        related = lambda kind: next((_read(z, target) for t, target in self.rels.values() if t == kind), None)
        self.styles = Styles(related('styles'))
        self.numbering = Numbering(related('numbering'))
        self.notes, self.note_rels = {}, {}
        for kind in ('footnote', 'endnote'):
            target = next((t for k, t in self.rels.values() if k == kind + 's'), None)
            self.note_rels[kind] = _relationships(z, target) if target else {}
            root = related(kind + 's')
            for note in (root.iter(W + kind) if root is not None else []):
                if note.get(W + 'type', 'normal') == 'normal':
                    self.notes[(kind, note.get(W + 'id'))] = note
        self.note_numbers = {}
        self.fields = []

    # Block level: paragraphs, tables and their containers.
    def body(self, elements, out):
        for child in elements:
            tag = child.tag
            if tag == W + 'p':
                self.paragraph(child, out)
            elif tag == W + 'tbl':
                out.append(('table', self.table(child)))
            elif tag == W + 'sdt':
                self.body(child.findall(W + 'sdtContent'), out)
            elif tag in (W + 'sdtContent', W + 'customXml', W + 'ins', W + 'moveTo', W + 'smartTag'):
                self.body(child, out)
            elif tag == MC + 'AlternateContent':
                self.body(child.findall(MC + 'Choice')[:1], out)
            elif tag == MC + 'Choice':
                self.body(child, out)
            elif tag == W + 'altChunk':
                self.chunk(child, out)

    def chunk(self, element, out):
        """Content imported into the document as a separate file (HTML, text or Word)."""
        self.chunks += 1
        target = self.rels.get(element.get(R + 'id'), (None, ''))[1]
        try:
            data = self.z.read(target)
        except KeyError:
            return
        suffix = posixpath.splitext(target)[1].lower()
        if suffix in ('.docx', '.docm', '.dotx'):
            import io
            with zipfile.ZipFile(io.BytesIO(data)) as inner:
                top = _read(inner, '_rels/.rels')
                part = next((r.get('Target', '').lstrip('/') for r in (top if top is not None else [])
                             if r.get('Type', '').endswith('/officeDocument')), 'word/document.xml')
                document = _read(inner, part)
                if document is not None and document.find(W + 'body') is not None:
                    Reader(inner, part).body(document.find(W + 'body'), out)
            return
        if suffix in ('.htm', '.html', '.xhtml'):
            from bs4 import BeautifulSoup
            text = BeautifulSoup(data, 'html.parser').get_text('\n')
        elif suffix == '.txt':
            text = data.decode('utf-8', 'replace')
        else:
            return
        for line in text.splitlines():
            segments = [('text', line.strip(), (False,) * 6, None)]
            if line.strip():
                out.append(('para', render(segments)))
    def paragraph(self, p, out):
        props = p.find(W + 'pPr')
        style = _wval(props, W + 'pStyle')
        numbered = props.find(W + 'numPr') if props is not None else None
        if numbered is None:
            numbered = self.styles.numbering(style)
        boxes, segments = [], []
        self.inline(p, segments, boxes, None)
        heading = self.styles.heading(style)
        level = _wval(props, W + 'outlineLvl')
        if heading is None and level and level.isdigit() and int(level) < 9:
            heading = int(level) + 1
        text = render(segments, bold=heading is None).strip()
        label = None
        num_id = _wval(numbered, W + 'numId')
        removed = props is not None and props.find(f'{W}rPr/{W}del') is not None and not text
        if num_id and num_id != '0' and not removed:  # a deleted list item takes no number
            label = self.numbering.label(num_id, int(_wval(numbered, W + 'ilvl', '0') or 0))
        if text:
            if heading:
                prefix = label[1] + ' ' if label and label[0] in ('ordered', 'labelled') else ''
                out.append(('heading', heading, prefix + text))
            elif num_id and num_id != '0' and (label is None or label[0] == 'plain'):
                out.append(('cont', text))  # list paragraph Word shows without a number
            elif label:
                depth = int(_wval(numbered, W + 'ilvl', '0') or 0)
                kind, marker = label
                if kind == 'labelled':
                    text, marker = f'{marker} {text}' if marker else text, '-'
                out.append(('list', depth, marker or '-', text))
            else:
                out.append(('para', text))
        out.extend(boxes)

    # Run level.
    def inline(self, element, segments, boxes, link):
        for child in element:
            tag = child.tag
            if tag == W + 'r':
                self.run(child, child, segments, boxes, link)
            elif tag == W + 'hyperlink':
                target = self.rels.get(child.get(R + 'id'), (None, ''))[1]
                if child.get(W + 'anchor'):
                    target += '#' + child.get(W + 'anchor')
                self.inline(child, segments, boxes, target or link)
            elif tag == W + 'fldSimple':
                self.inline(child, segments, boxes, hyperlink_target(child.get(W + 'instr', '')) or link)
            elif tag in (W + 'ins', W + 'moveTo', W + 'smartTag', W + 'customXml', W + 'dir', W + 'bdo', W + 'sdtContent'):
                self.inline(child, segments, boxes, link)
            elif tag == W + 'sdt':
                self.inline(child.findall(W + 'sdtContent'), segments, boxes, link)
            elif tag == MC + 'AlternateContent':
                self.inline(child.findall(MC + 'Choice')[:1], segments, boxes, link)
            elif tag == MC + 'Choice':
                self.inline(child, segments, boxes, link)
            elif tag in (M + 'oMath', M + 'oMathPara'):
                self.math(child, segments, link)

    def math(self, element, segments, link):
        if element.tag == M + 'oMathPara':
            for equation in element.iter(M + 'oMath'):
                code = latex(equation).strip()
                if code:
                    segments.append(('raw', f'$${code}$$', None, link))
        else:
            code = latex(element).strip()
            if code:
                segments.append(('raw', f'${code}$', None, link))

    def run_format(self, props):
        style = _wval(props, W + 'rStyle')

        def get(tag):
            found = props.find(W + tag) if props is not None else None
            return found if found is not None or not style else self.styles.run_property(style, tag)
        position = get('vertAlign').get(W + 'val') if get('vertAlign') is not None else None
        return (_on_off(get('b')), _on_off(get('i')), _on_off(get('strike')) or _on_off(get('dstrike')),
                position == 'superscript', position == 'subscript',
                get('u') is not None and get('u').get(W + 'val', 'single') != 'none')

    def run(self, run, items, segments, boxes, link):
        props = run.find(W + 'rPr')
        hidden = props is not None and _on_off(props.find(W + 'vanish'))
        style = self.run_format(props)
        for child in items:
            tag = child.tag
            if tag == W + 'fldChar':
                kind = child.get(W + 'fldCharType')
                if kind == 'begin':
                    shown = not hidden and all(f['shown'] for f in self.fields)
                    form = child.find(W + 'ffData')
                    if form is not None and shown:
                        box = form.find(W + 'checkBox')
                        choices = form.find(W + 'ddList')
                        if box is not None:
                            state = box.find(W + 'checked')
                            state = state if state is not None else box.find(W + 'default')
                            segments.append(('text', '☒' if _on_off(state) else '☐', style, link))
                        elif choices is not None:
                            entries = [_wval(e, '.', '') or e.get(W + 'val', '') for e in choices.findall(W + 'listEntry')]
                            chosen = int(_wval(choices, W + 'result', _wval(choices, W + 'default', '0')) or 0)
                            if 0 <= chosen < len(entries):
                                segments.append(('text', entries[chosen], style, link))
                    self.fields.append({'code': '', 'shown': False})
                elif kind == 'separate' and self.fields:
                    self.fields[-1]['shown'] = True
                elif kind == 'end' and self.fields:
                    self.fields.pop()
                continue
            if tag == W + 'instrText':
                if self.fields:
                    self.fields[-1]['code'] += child.text or ''
                continue
            if tag == MC + 'AlternateContent':
                for choice in child.findall(MC + 'Choice')[:1]:
                    self.run(run, choice, segments, boxes, link)
                continue
            if hidden or not all(f['shown'] for f in self.fields):
                continue
            target = link or next((t for t in (hyperlink_target(f['code']) for f in reversed(self.fields)) if t), None)
            text = None
            if tag == W + 't':
                text = child.text or ''
            elif tag in (W + 'tab', W + 'ptab'):
                text = ' '
            elif tag in (W + 'br', W + 'cr'):
                text = '' if child.get(W + 'type') in ('page', 'column') else '\n'
            elif tag == W + 'noBreakHyphen':
                text = '-'
            elif tag == W + 'sym':
                font, code = child.get(W + 'font', ''), int(child.get(W + 'char', '0') or '0', 16)
                text = symbol_text(font, code)
                if text is None:
                    text = f'[symbol {font} {code:04X}]'
                    self.unknown_symbols[font] = self.unknown_symbols.get(font, 0) + 1
            elif tag == W + 'ruby':
                base = child.find(W + 'rubyBase')
                if base is not None:
                    self.inline(base, segments, boxes, target)
                guide = ''.join(t.text or '' for t in child.iter(W + 't') if base is None or t not in list(base.iter()))
                text = f'({guide})' if guide else None
            elif tag in (W + 'footnoteReference', W + 'endnoteReference'):
                key = (tag[len(W):-len('Reference')], child.get(W + 'id'))
                if key in self.notes:
                    number = self.note_numbers.setdefault(key, len(self.note_numbers) + 1)
                    segments.append(('raw', f'[^{number}]', None, target))
            elif tag in (W + 'drawing', W + 'pict', W + 'object'):
                self.drawing(child, segments, boxes, target)
            if text:
                segments.append(('text', text, style, target))

    def drawing(self, element, segments, boxes, link):
        names = next(_find(element, {WP + 'docPr'}), None)
        for picture in _find(element, {A + 'blip', V + 'imagedata'}):
            alt = ''
            if names is not None:
                alt = names.get('descr') or names.get('title') or ''
            alt = alt or picture.get(O + 'title', '')
            segments.append(('raw', f"![{escape(' '.join(alt.split())) or 'picture with no description'}](picture)", None, link))
        for box in _find(element, {W + 'txbxContent'}, stop=(MC + 'Fallback',)):
            self.body(box, boxes)

    # Tables.
    def table(self, element):
        rows, header = [], False
        for row in _find(element, {W + 'tr'}, stop=(W + 'tbl', MC + 'Fallback')):
            props = row.find(W + 'trPr')
            cells, column = [], 0
            before = int(_wval(props, W + 'gridBefore', '0') or 0)
            if before:
                cells.append({'column': 0, 'span': before, 'merge': None, 'html': ''})
                column = before
            for cell in _find(row, {W + 'tc'}, stop=(W + 'tbl', MC + 'Fallback')):
                cprops = cell.find(W + 'tcPr')
                span = max(1, int(_wval(cprops, W + 'gridSpan', '1') or 1))
                vertical = cprops.find(W + 'vMerge') if cprops is not None else None
                merge = None if vertical is None else ('restart' if vertical.get(W + 'val') == 'restart' else 'continue')
                if _wval(cprops, W + 'hMerge') == 'continue' and cells:
                    cells[-1]['span'] += span
                    column += span
                    continue
                blocks = []
                self.body(cell, blocks)
                cells.append({'column': column, 'span': span, 'merge': merge, 'html': cell_html(blocks)})
                column += span
            after = int(_wval(props, W + 'gridAfter', '0') or 0)
            if after:
                cells.append({'column': column, 'span': after, 'merge': None, 'html': ''})
            if not rows:
                header = _on_off(props.find(W + 'tblHeader')) if props is not None else False
            rows.append(cells)
        look = element.find(f'{W}tblPr/{W}tblLook')
        if look is not None:
            header = header or rows_header_set(look)
        for number, cells in enumerate(rows):
            for cell in cells:
                if cell['merge'] != 'restart':
                    continue
                cell['rows'] = 1
                for later in rows[number + 1:]:
                    below = next((c for c in later if c['column'] == cell['column'] and c['merge'] == 'continue'), None)
                    if below is None:
                        break
                    below['covered'] = True
                    cell['rows'] += 1
        out = ['<table>']
        for number, cells in enumerate(rows):
            tag = 'th' if header and number == 0 else 'td'
            out.append('<tr>')
            for cell in cells:
                if not cell.get('covered'):
                    spans = (f' colspan="{cell["span"]}"' if cell['span'] > 1 else '') + \
                            (f' rowspan="{cell["rows"]}"' if cell.get('rows', 1) > 1 else '')
                    out.append(f'<{tag}{spans}>{cell["html"]}</{tag}>')
            out.append('</tr>')
        return ''.join(out) + '</table>'

    def note_text(self, key):
        blocks = []
        self.fields = []
        saved, self.rels = self.rels, self.note_rels.get(key[0], {})  # links in notes use the notes' own list
        try:
            self.body(self.notes[key], blocks)
        finally:
            self.rels = saved
        parts = []
        for block in blocks:
            if block[0] == 'table':
                from bs4 import BeautifulSoup
                parts.append(' / '.join(' '.join(c.get_text(' ', strip=True) for c in row.find_all('td'))
                                        for row in BeautifulSoup(block[1], 'html.parser').find_all('tr')))
            else:
                parts.append(block_text(block))
        return ' '.join(' '.join(parts).split())


def block_text(block):
    """A block as plain text, with its list label, for use inside a table cell or note."""
    if block[0] == 'list':
        return f'{block[2]} {block[3]}'
    return block[-1]


def rows_header_set(look):
    """Whether a table's look settings give the first row header formatting."""
    value = look.get(W + 'firstRow')
    if value is not None:
        return value.lower() in ('1', 'true', 'on')
    try:
        return bool(int(look.get(W + 'val', '0'), 16) & 0x20)
    except ValueError:
        return False


def cell_html(blocks):
    parts = []
    for block in blocks:
        parts.append(block[1] if block[0] == 'table' else html.escape(block_text(block)).replace('\n', '<br/>'))
    return '<br/>'.join(parts)


def render(segments, bold=True):
    """Join run segments, merging equal formatting and links."""
    out, index = [], 0
    while index < len(segments):
        link = segments[index][3]
        group = []
        while index < len(segments) and segments[index][3] == link:
            group.append(segments[index])
            index += 1
        inner = _formatted(group, bold)
        if link and link.startswith('#'):
            link = None  # a bookmark inside the document: Markdown has no matching anchor
        if link and inner.strip():
            if out and out[-1].endswith('!') and not out[-1].endswith('\\!'):
                out[-1] = out[-1][:-1] + '\\!'  # '!' followed by a link would make it a picture
            out.append(f'[{inner}]({link_address(link)})')
        else:
            out.append(inner)
    return ''.join(out)


def _formatted(segments, bold):
    pieces, index = [], 0
    while index < len(segments):
        kind, value, style, _ = segments[index]
        index += 1
        if kind == 'raw':
            pieces.append((value, None))
            continue
        while index < len(segments) and segments[index][0] == 'text' and segments[index][2] == style:
            value += segments[index][1]
            index += 1
        pieces.append((escape(value), style))
    out = []
    for number, (text, style) in enumerate(pieces):
        if style is None:
            out.append(text)
            continue
        before = out[-1][-1:] if out and out[-1] else ''
        after = pieces[number + 1][0][:1] if number + 1 < len(pieces) else ''
        out.append(_wrap(text, style, bold, before, after))
    return ''.join(out)


def _wrap(text, style, bold, before='', after=''):
    core = text.strip()
    if not core:
        return text
    lead, trail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
    strong, italic, struck, sup, sub, under = style
    # Markdown markers between punctuation and a letter are not read as formatting; use tags there.
    tags = (not trail and after.isalnum() and not core[-1].isalnum()) or \
           (not lead and before.isalnum() and not core[0].isalnum())
    if sup:
        core = f'<sup>{core}</sup>'
    elif sub:
        core = f'<sub>{core}</sub>'
    if under:
        core = f'<u>{core}</u>'
    if struck:
        core = f'<del>{core}</del>' if tags else f'~~{core}~~'
    if italic:
        core = f'<em>{core}</em>' if tags else f'*{core}*'
    if strong and bold:
        core = f'<strong>{core}</strong>' if tags else f'**{core}**'
    return lead + core + trail


def pipe_table(table):
    """A squared-up HTML table as a Markdown pipe table; the first row is the header."""
    rows = [r for r in table.find_all('tr') if r.find_parent('table') is table]
    grid = [[_cell_markdown(c) for c in r.find_all(['td', 'th'], recursive=False)] for r in rows]
    width = max((len(r) for r in grid), default=0)
    if not width:
        return ''
    grid = [r + [''] * (width - len(r)) for r in grid]
    # Markdown tables need a header row; it stays empty unless Word marks the first row as one.
    if not all(c.name == 'th' for c in rows[0].find_all(['td', 'th'], recursive=False)):
        grid.insert(0, [''] * width)
    lines = ['| ' + ' | '.join(grid[0]) + ' |', '|' + ' --- |' * width]
    return '\n'.join(lines + ['| ' + ' | '.join(r) + ' |' for r in grid[1:]])


def _cell_markdown(cell):
    parts = []
    for child in cell.children:
        if isinstance(child, str):
            parts.append(str(child))
        elif child.name == 'br':
            parts.append('<br>')
        elif child.name == 'table':
            rows = [r for r in child.find_all('tr') if r.find_parent('table') is child]
            parts.append(' / '.join('; '.join(_cell_markdown(c) for c in r.find_all(['td', 'th'], recursive=False))
                                    for r in rows))
        else:
            parts.append(child.get_text())
    # Prose dollars are escaped, so an unescaped pair is an equation. Its bars are
    # written as commands: an escaped bar there would mean a double bar.
    text = re.sub(r'(?<!\\)\$.*?(?<!\\)\$', lambda m: math_bars(m.group()), ''.join(parts))
    return text.replace('\n', '<br>').replace('|', '\\|').strip()


STRICT = ((b'http://purl.oclc.org/ooxml/wordprocessingml/', b'http://schemas.openxmlformats.org/wordprocessingml/2006/'),
          (b'http://purl.oclc.org/ooxml/officeDocument/', b'http://schemas.openxmlformats.org/officeDocument/2006/'),
          (b'http://purl.oclc.org/ooxml/drawingml/', b'http://schemas.openxmlformats.org/drawingml/2006/'))


def transitional_copy(path, folder):
    """For a file saved as Strict Open XML, write a copy using the usual (transitional) names
    and return its path; return None for an ordinary file."""
    with zipfile.ZipFile(path) as z:
        if STRICT[0][0] not in z.read('_rels/.rels') + b''.join(
                z.read(n)[:2000] for n in z.namelist() if n.endswith('document.xml')):
            return None
        copy = Path(folder) / Path(path).name
        with zipfile.ZipFile(copy, 'w', zipfile.ZIP_DEFLATED) as out:
            for item in z.infolist():
                data = z.read(item)
                if item.filename.endswith(('.xml', '.rels')):
                    for strict, usual in STRICT:
                        data = data.replace(strict, usual)
                out.writestr(item, data)
    return copy


def to_markdown(path, flags, grid):
    with zipfile.ZipFile(path) as z:
        top = _read(z, '_rels/.rels')
        part = next((rel.get('Target', '').lstrip('/') for rel in (top if top is not None else [])
                     if rel.get('Type', '').endswith('/officeDocument')), 'word/document.xml')
        reader = Reader(z, part)
        document = _read(z, part)
        if document is None:
            raise ValueError('This Word file has no main document part.')
        blocks = []
        body = document.find(W + 'body')
        reader.body(body if body is not None else [], blocks)
        notes = [(n, reader.note_text(key)) for key, n in sorted(reader.note_numbers.items(), key=lambda i: i[1])]
    for font, count in reader.unknown_symbols.items():
        flags.append({'where': 'Document', 'view': 'rendered',
                      'reason': coded('other', f'{count} symbol(s) from the {font or "unnamed"} font could not be identified; '
                                'shown as [symbol ...]')})
    if reader.chunks:
        flags.append({'where': 'Document', 'view': 'rendered',
                      'reason': coded('other', f'{reader.chunks} imported part(s) (altChunk) read as plain text or not at all; '
                                'the safety net does not cover them')})

    tables = [block[1] for block in blocks if block[0] == 'table']
    markdown_tables = []
    if tables:
        from bs4 import BeautifulSoup
        squared = grid(''.join(f'<div data-table="{n}">{t}</div>' for n, t in enumerate(tables)), flags)
        soup = BeautifulSoup(squared, 'html.parser')
        markdown_tables = [pipe_table(soup.find('div', attrs={'data-table': str(n)}).find('table'))
                           for n in range(len(tables))]

    out, previous, depth, table_number = [], None, -1, 0
    for block in blocks:
        kind = block[0]
        if kind == 'list':
            depth = min(block[1], depth + 1)
            text = ' ' * 4 * depth + f'{block[2]} ' + escape_lines(block[3]).replace('\n', '\n' + ' ' * (4 * depth + 4))
        elif kind == 'cont' and depth >= 0:  # stays inside the list item above it
            indent = ' ' * 4 * (depth + 1)
            text = indent + escape_lines(block[1]).replace('\n', '\n' + indent)
        else:
            depth = -1
            if kind == 'heading':
                heading = re.sub(r'(?<=\s)(#+)\s*$', r'\\\1', escape_lines(block[2]).replace('\n', ' '))
                text = '#' * min(block[1], 6) + ' ' + heading
            elif kind == 'table':
                text = markdown_tables[table_number]
                table_number += 1
            else:
                text = escape_lines(block[1])
        if not text.strip():
            continue
        if out:
            out.append('\n' if kind == 'list' and previous == 'list' else '\n\n')
        out.append(text)
        previous = kind
    if notes:
        out.append('\n\n' + '\n\n'.join(f'[^{n}]: {text}' for n, text in notes))
    return ''.join(out) + '\n'
