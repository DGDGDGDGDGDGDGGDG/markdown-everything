"""Score how well the converter keeps the reading order of whole pages.

usage: python tests/reading_order_score.py <set folder> [label] [--reuse]
(--reuse scores the output of the last run instead of converting again)

The set folder holds (all kept local, never committed):
  manifest.json  {name: {file: 'sel/s00.pdf', ...}}  one page per file
  truth.json     {name: {main: [snippets], float: [[snippets], ...], alt: [[snippets], ...]}}
  sel/*.pdf

Snippets are short phrases from one printed line, written from the page picture before the converter output is
looked at. 'main' is the page's reading order. A 'float' is a sidebar, caption, table or footnote: its snippets have
an order of their own, and it may sit anywhere among the main text without cost as long as it stays in one piece.
'alt' lists other orders of the main text that are equally right (two columns of a comparison read row by row).

Every pair of snippets that was found counts once: right order or not. Pairs between two floats are not judged.
Snippets the output does not hold are counted as missing, apart from the pairs. A page is fully correct when
nothing is missing and no pair is wrong. Only letters and digits are compared.
"""
import json
import re
import shutil
import sys
import unicodedata
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from heldout_score import ADDED_BELOW  # noqa: E402


def bare(s):
    s = re.sub(r'</?(?:sup|sub|u|b|i|br)\b[^>]*>', '', s)
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKC', s).lower())


def positions(snippets, body, whole):
    """Where each snippet first stands: in the page's text, else in the blocks added below it, else None."""
    out = []
    for snippet in snippets:
        key = bare(snippet)
        at = body.find(key)
        if at < 0:
            at = whole.find(key)
        out.append(None if at < 0 else at)
    return out


def ordered(found):
    """(right, pairs) among positions that should rise."""
    pairs = list(combinations([p for p in found if p is not None], 2))
    return sum(a < b for a, b in pairs), len(pairs)


def score_page(case, markdown):
    """(right pairs, judged pairs, missing snippets) for one page."""
    body, whole = bare(ADDED_BELOW.split(markdown)[0]), bare(markdown)
    best = None
    for order in [case['main'], *case.get('alt', [])]:
        main = positions(order, body, whole)
        right, pairs = ordered(main)
        missing = main.count(None)
        placed = [p for p in main if p is not None]
        for block in case.get('float', []):
            inside = positions(block, body, whole)
            r, n = ordered(inside)
            right, pairs, missing = right + r, pairs + n, missing + inside.count(None)
            inside = [p for p in inside if p is not None]
            # the float's best place in the main text: before the first main snippet, after the last, or between two
            right += max(sum((p > m) for p in inside for m in placed[:cut]) +
                         sum((p < m) for p in inside for m in placed[cut:]) for cut in range(len(placed) + 1))
            pairs += len(inside) * len(placed)
        if best is None or right * best[1] > best[0] * pairs:
            best = right, pairs, missing
    return best


def main():
    root = Path(sys.argv[1])
    reuse = '--reuse' in sys.argv
    label = next((a for a in sys.argv[2:] if a != '--reuse'), '')
    truth = json.loads((root / 'truth.json').read_text(encoding='utf-8'))
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    out = root / 'out'
    if not reuse:
        shutil.rmtree(out, ignore_errors=True)
        from pdf_pipeline import extract_pdf
    right = pairs = missing = snippets = full = 0
    worst = []
    for name, case in truth.items():
        folder = out / name
        if reuse:
            records = json.loads((folder / 'pages.json').read_text(encoding='utf-8'))
        else:
            folder.mkdir(parents=True)
            records = extract_pdf(root / manifest[name]['file'], folder)
        r, n, m = score_page(case, records[0]['markdown'])
        total = len(case['main']) + sum(map(len, case.get('float', [])))
        right, pairs, missing, snippets = right + r, pairs + n, missing + m, snippets + total
        full += r == n and not m
        if r != n or m:
            worst.append((n - r, m, name, n))
    print(f'{label} pairs in order: {right}/{pairs} = {100 * right / max(pairs, 1):.1f}%')
    print(f'{label} snippets missing: {missing}/{snippets}')
    print(f'{label} pages fully correct: {full}/{len(truth)}')
    for wrong, m, name, n in sorted(worst, reverse=True):
        print(f'  {name}: {wrong}/{n} pairs wrong, {m} missing')


if __name__ == '__main__':
    main()
