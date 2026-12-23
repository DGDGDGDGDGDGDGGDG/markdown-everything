"""Score the converter on a held-out set of real pages.

usage: python tests/heldout_score.py <set folder> [label] [--reuse]
(--reuse scores the output of the last run instead of converting again)

The set folder holds (all kept local, never committed):
  truth.json     [{name, source, page, category, expected: [facts]}]
  manifest.json  {source: {file: 'sel/s00.pdf', pages: [page, ...]}}
  sel/*.pdf      the chosen pages of each source, in page order

The facts in truth.json must be written from the page pictures BEFORE the
converter output is looked at, and the set must not be used to tune rules;
score it only at milestones. A fact is a string (spaces and markup ignored) or,
in a 'table' case, 'cell|cell|cell' that must sit in order on one row.

Reports recall per category and, separately, the facts that were missed on
pages the converter did NOT flag for review: those are silent losses. Also
reports how many neighbouring lines of the text layer the output splits apart,
since a fact can be found on a page whose columns are mixed, and how many lines it does not hold at all.
"""
import json
import re
import shutil
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import pypdfium2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_pipeline import extract_pdf  # noqa: E402
from structure import KEEP_HYPHEN  # noqa: E402

LATEX = {
    'cap': '∩', 'cup': '∪', 'emptyset': '∅', 'varnothing': '∅', 'infty': '∞', 'le': '≤', 'leq': '≤',
    'ge': '≥', 'geq': '≥', 'neq': '≠', 'ne': '≠', 'approx': '≈', 'sim': '~', 'in': '∈', 'sum': '∑',
    'mu': 'μ', 'sigma': 'σ', 'theta': 'θ', 'lambda': 'λ', 'alpha': 'α', 'Phi': 'Φ', 'phi': 'ϕ',
    'pi': 'π', 'cdot': '·', 'pm': '±', 'sqrt': '√', 'Leftrightarrow': '⇔', 'perp': '⊥', 'ldots': '…',
    'cdots': '⋯', 'times': '×', 'to': '→', 'prime': "'", 'bar': '', 'overline': '', 'left': '',
    'right': '', 'big': '', 'Big': '', 'mathrm': '', 'text': '', 'mathbf': '', 'mathit': '',
    'operatorname': '', 'displaystyle': '', 'quad': '', 'qquad': '',
}


def normalise(s, keep_sub=True, keep_sup=True, strict=False, names=False):
    # strict: leave out the rules that only relax the spelling of a formula (reorder, product brackets, dot);
    # names: keep the underscore inside an identifier (batch_norm) when subscript marks are dropped
    # typesetting variants of one sign: the superscript digits, the Greek capitals for sum and product, the transpose sign
    s = s.replace('²', '^2').replace('³', '^3').replace('¹', '^1').replace('⊤', 'T')
    s = unicodedata.normalize('NFKC', s)
    # the Greek capitals are the sum and product signs only when a lower limit with '=' follows (Σ_{i=1}); a bare Σ is a covariance
    s = re.sub(r'Σ(?=_?\{?[\w,]+\s*=)', '∑', s)
    s = re.sub(r'Π(?=_?\{?[\w,]+\s*=)', '∏', s)
    s = re.sub(r'<br\s*/?>', ' ', s)
    s = re.sub(r'</?(?:u|b|i|em|strong)>', '', s)
    s = re.sub(r'<sup>(.*?)</sup>', r'^\1', s)
    s = re.sub(r'<sub>(.*?)</sub>', r'_\1', s)
    for _ in range(3):
        s = re.sub(r'\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}', r'(\1)/(\2)', s)
    s = re.sub(r'\\([A-Za-z]+)', lambda m: LATEX.get(m.group(1), m.group(0)), s)
    s = re.sub(r'([\^_])\{\(([^(){}]*)\)\}', r'\1(\2)', s)  # x^{(t)} and x^(t): one spelling of a bracketed script
    s = re.sub(r'\^\(([^()]*)\)', r'^\1', s)
    s = re.sub(r'_\(([^()]*)\)', r'_\1', s)
    s = s.replace('∆', 'Δ').replace('∗', '*')  # increment sign and asterisk operator: the Greek capital and the star
    # typesetting variants of one expression: the prime before the scripts or inside the raised one, and a raised
    # script written before a lowered one
    s = re.sub(r'(_(?:\{[^{}]*\}|[^{}\s^_]))\^\{([′\'])([^{}]*)\}', r"\2\1^{\3}", s)
    s = re.sub(r'\^(\{[^{}]*\}|[^{}\s^_])_(\{[^{}]*\}|[^{}\s^_])', r'_\2^\1', s)
    if not strict:
        s = re.sub(r'\^([a-z]{2,})_([\w,]+)', r'_\2^\1', s)  # a multi-letter raised label before a lowered one (m^nev_g,t,δ)
    s = re.sub(r'\^\{?\*\}?', '', s)
    # a prime written after the scripts (θ_0^′) is the prime before them (θ′_0)
    s = re.sub(r"(_(?:\{[^{}]*\}|[^{}\s^_]))\^\{?([′'])\}?", r"\2\1", s)
    s = re.sub(r"\^\{?([′'])\}?", r"\1", s)  # a prime is raised anyway
    # (1)/(√d_k) and 1/√d_k are one fraction: brackets round a side that is a single term carry no meaning, unless they
    # belong to a call (f(x)/y), are raised ((a/b)^2) or multiplied ((1/2)x), which would change the formula
    term = r"[\w√_^']+"
    s = re.sub(r'(?<![\w)\]}])\((' + term + r')\)(?=/)', r'\1', s)  # p_{data}(x) is a call too: its brace ends a name
    # a numerator that is a product of single-level brackets and terms (p_g(X)(1-D)(1-G)) needs no brackets of its own
    atoms = r"(?:[^()+\-−–—‐‑±∓≤≥≠,/=<>_^{}]|[_^]\{[^{}]*\}|[_^]\w)*"
    product = atoms + r"(?:\([^()]*\)" + atoms + r")+"
    if not strict:
        s = re.sub(r'(?<![\w)\]])\((' + product + r')\)(?=/)', r'\1', s)
    s = re.sub(r'(?<![\w)\]])\((' + term + '/' + term + r')\)(?![\w^_(\[√])', r'\1', s)  # (J/2) and J/2: a bracketed fraction of single terms
    s = re.sub(r'(?<=/)\((' + term + r')\)(?![\w^_(\[√])', r'\1', s)
    if not strict:
        s = re.sub(r'(?<=[)\]])\s*·\s*(?=[\w(\[])', '', s)  # a dot between two bracketed factors is a product sign that the page may not print
    if names and not keep_sub:
        s = re.sub(r'(?<![\w^_])([a-z]{2,}(?:_[a-z]{2,})+)(?![\w])', lambda m: m.group(1).replace('_', '‗'), s)
    s = re.sub(r'[−–—‐‑]', '-', s)
    s = re.sub(r'[′’‘`]', "'", s).replace('∼', '~')
    s = re.sub(r'[“”]', '"', s)
    s = re.sub(r'[\ue000-\uf8ff]', '', s)  # private-use bullet glyphs
    s = re.sub(r'[{}$\\\s*]', '', s).replace('()', '')
    s = s if keep_sub else s.replace('_', '')
    return s if keep_sup else s.replace('^', '')


MIXED_MATCHES = []  # facts met only by the mixed-notation rule, reported in the summary


def found(expected, text, table, category=''):
    if table and '|' in expected:
        up = '^' in normalise(expected)  # a flat cell ("10-4") is met by a raised figure in the output
        pattern = '.*?'.join(re.escape(normalise(c, True, up)) for c in expected.split('|'))
        return any(re.search(pattern, normalise(line, True, up)) for line in text.splitlines())
    # a fact written with a subscript mark (x_i) needs the mark in the output; a fact written flat (xi, as read off the
    # page) is also met by output that marks the subscript
    # (and likewise a raised figure: a fact "10-4" is met by output "10<sup>-4</sup>")
    keep = '_' in normalise(expected)
    keep_up = '^' in normalise(expected)
    norm_text = normalise(text, keep, keep_up)
    # line by line as well: in the whole text, a bullet dot after a line ending in ")" reads as a product and is dropped
    if normalise(expected, keep, keep_up) in norm_text or (expected.startswith('·') and any(
            normalise(expected, keep, keep_up) in normalise(line, keep, keep_up) for line in text.splitlines())):
        # met only because the spelling of the formula was relaxed (reorder, product brackets, dot): counted separately
        if normalise(expected, keep, keep_up, strict=True) not in normalise(text, keep, keep_up, strict=True):
            MIXED_MATCHES.append(expected)
        return True
    # a fact typed with some subscript marks (ATT^nev_ipw) and some flat letters (Gg, pg) mixes two notations; the
    # subscript marks are then dropped on both sides, as they already are for a fact typed flat throughout
    # (an underscore inside a name, batch_norm, is not a subscript mark and stays)
    if keep and normalise(expected, False, keep_up, names=True) in normalise(text, False, keep_up, names=True):
        MIXED_MATCHES.append(expected)
        return True
    # a fact for a continued line of a displayed equation names the left side the page leaves out (K = ... for "= ...");
    # only a formula fact, and only an output line that itself starts with "="
    lead = re.match(r'\s*[A-Za-z]\s*=(?!=)', expected)
    if lead and category == 'formula':
        rest = normalise(expected[lead.end() - 1:], False, keep_up)
        for line in text.splitlines():
            line = re.sub(r'^\s*(?:[-*]\s+)?\$?\s*', '', line)  # a list marker or a math sign before the line
            if line.startswith('=') and rest in normalise(line, False, keep_up):
                MIXED_MATCHES.append(expected)
                return True
    # A fact copied from a page that ends in a line-end hyphen ('combi-') is
    # satisfied when the converter joined the word ('combination').
    # The next letter must be lower case, and a stem that ends in a compound prefix ('self-')
    # is not accepted, since 'selfattention' is a wrong join, not a joined word.
    if re.search(r'[A-Za-z]-\s*$', expected):
        stem = re.sub(r'-\s*$', '', expected)
        last = re.search(r'[A-Za-z]+$', stem).group().casefold()
        if last in KEEP_HYPHEN:
            return False
        return re.search(re.escape(normalise(stem)) + r'[a-z]', norm_text) is not None
    return False


def lost_lines(pdf, markdowns):
    """(lost, checked): prose lines of the PDF's text layer of which neither half is anywhere in the output.

    broken_neighbours leaves these out: it judges only pairs whose two lines are both there. A line that the
    converter joins, hyphenates differently or writes around a symbol still has one of its halves.
    """
    def bare(s):
        return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKC', re.sub(r'<[^>]+>', '', s)).lower())

    lost = checked = 0
    for page, markdown in zip(pypdfium2.PdfDocument(str(pdf)), markdowns):
        text = bare(markdown)
        for line in page.get_textpage().get_text_range().replace('\ufffe', '-').replace('\x02', '-').splitlines():
            if len(re.findall('[A-Za-z]{2,}', line)) >= 3:
                half = bare(line)
                half = half[:len(half) // 2], half[len(half) // 2:]
                checked += 1
                lost += not any(h in text for h in half)
    return lost, checked


# How the notes and blocks the converter adds below a page's text begin. Text that merely starts with "[" ("[FR Doc.")
# is part of the page.
ADDED_BELOW = re.compile(r'^\[(?:Arrows between|Chart |Connector lines|Displayed equations|Embedded text layer|Equations with|'
                         r'Large brace|Local OCR|MathML|Numbers the figure|PDF |Pie chart|Positions on|Rotated/|Sideways |'
                         r'Stacked fractions|Styled text|Sums, products|Supplemental |Table rows kept|Text inside|Tick labels|'
                         r'View the whole|Words in this image)', re.M)


def broken_neighbours(pdf, markdowns):
    """(broken, checked): neighbouring prose lines of the PDF's text layer that are no longer neighbours in the output.

    A reading-order measure that needs no facts: columns written line by line across the page break such pairs.
    Lines missing from the output are not counted here (see lost_lines). The text layer's order is not always the reading order, so
    a page with many broken pairs is to be looked at, not taken as wrong. markdowns: one text per page of the PDF.
    """
    def bare(s):
        return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKC', re.sub(r'<[^>]+>', '', s)).lower())

    broken = checked = 0
    document = pypdfium2.PdfDocument(str(pdf))
    for page, markdown in zip(document, markdowns):
        lines = page.get_textpage().get_text_range().replace('\ufffe', '-').replace('\x02', '-').splitlines()
        text = bare(ADDED_BELOW.split(markdown)[0])  # the notes and blocks added below the text repeat parts of it
        for a, b in zip(lines, lines[1:]):
            if len(re.findall('[A-Za-z]{2,}', a)) >= 3 and len(re.findall('[A-Za-z]{2,}', b)) >= 3:
                a, b = bare(a)[-14:], bare(b)[:14]
                if a in text and b in text:
                    checked += 1
                    broken += a + b not in text
    return broken, checked


def main():
    root = Path(sys.argv[1])
    reuse = '--reuse' in sys.argv
    args = [a for a in sys.argv[2:] if a != '--reuse']
    label = args[0] if args else ''
    truth = json.loads((root / 'truth.json').read_text(encoding='utf-8'))
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    out = root / 'out'
    if not reuse:
        shutil.rmtree(out, ignore_errors=True)
    pages = {}
    broken = checked = lost = lines = 0
    for source, entry in manifest.items():
        folder = out / Path(entry['file']).stem
        if reuse:
            records = json.loads((folder / 'pages.json').read_text(encoding='utf-8'))
        else:
            folder.mkdir(parents=True)
            records = extract_pdf(root / entry['file'], folder)
        for page, record in zip(entry['pages'], records):
            pages[(source, page)] = record
        b, c = broken_neighbours(root / entry['file'], [r['markdown'] for r in records])
        broken, checked = broken + b, checked + c
        b, c = lost_lines(root / entry['file'], [r['markdown'] for r in records])
        lost, lines = lost + b, lines + c
    tally = defaultdict(lambda: [0, 0])
    missed, silent = [], []
    for case in truth:
        record = pages[(case['source'], case['page'])]
        text = record['markdown']
        flagged = bool(record['reasons'])
        for fact in case['expected']:
            ok = found(fact, text, case['category'] == 'table', case['category'])
            tally[case['category']][0] += ok
            tally[case['category']][1] += 1
            if not ok:
                missed.append((case['name'], flagged, fact))
                if not flagged:
                    silent.append((case['name'], fact))
    for category, (ok, n) in sorted(tally.items()):
        print(f'{label} {category}: {ok}/{n}')
    ok, n = map(sum, zip(*tally.values()))
    print(f'{label} TOTAL: {ok}/{n} = {100 * ok / n:.0f}%   '
          f'missed {len(missed)}, of which on unflagged pages {len(silent)}')
    if MIXED_MATCHES:
        print(f'{label} met only by the relaxed rules (mixed notation, left side left out, reorder, product brackets, dot): {len(MIXED_MATCHES)}')
    print(f'{label} reading order: {broken} of {checked} neighbouring lines of the text layer split apart')
    print(f'{label} lost lines: {lost} of {lines} prose lines of the text layer not in the output')
    (out / 'missed.json').write_text(json.dumps(
        [{'case': c, 'page_flagged': f, 'fact': x} for c, f, x in missed], ensure_ascii=False, indent=1),
        encoding='utf-8')
    for name, fact in silent:
        print(f'  SILENT {name}: {fact}')


if __name__ == '__main__':
    main()
