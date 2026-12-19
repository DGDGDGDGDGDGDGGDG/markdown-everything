"""Strict table check on a held-out set (report only; it does not change how any score is computed).

usage: python tests/table_quality.py <set folder> [label] [--convert] [--detail]

heldout_score.py counts a table fact as found when its cells sit in order on one row, so a table can score
full marks while its heading is a dozen nearly empty rows, a word is cut in two cells or two values share a cell.
This script reads the pipe tables of the pages written by the last heldout_score.py run (<set>/out/*/pages.json;
--convert converts the set again first) and counts, per table:

  empty rows   rows with no text at all, and sparse rows (a wide table row with one cell or a third or fewer of its cells filled)
  split words  a word cut over two neighbouring cells ("sex and a" | "ge"), a cell with an unclosed bracket or brace
  merged cells a cell holding two or more numbers where most of the column's cells hold one ("65.8 66.7")

The counts are heuristics for spotting faults; a count above zero asks for a look at the page, it is not a verdict.
"""
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

COMMON = {'and', 'the', 'new', 'big', 'few', 'of', 'to', 'in', 'on', 'for', 'or', 'by', 'at', 'is', 'as', 'an', 'no', 'not', 'all', 'but', 'per', 'any', 'one', 'two', 'yes'}
NUMBER = re.compile(r'^[-+−]?\(?\d[\d,]*(?:\.\d+)?%?\)?$')


def split_row(line):
    """The cells of one pipe row; an escaped bar stays inside its cell."""
    body = line.strip()
    body = body[1:] if body.startswith('|') else body
    body = body[:-1] if body.endswith('|') and not body.endswith('\\|') else body
    return [c.strip() for c in re.split(r'(?<!\\)\|', body)]


def tables_in(markdown):
    """Every pipe table of a page as a list of rows (the separator row left out)."""
    found, current = [], []
    for line in markdown.splitlines() + ['']:
        if line.lstrip().startswith('|'):
            current.append(line)
            continue
        if len(current) >= 2 and re.fullmatch(r'\s*\|?(?:\s*:?-{3,}:?\s*\|?)+', current[1]):
            found.append([split_row(r) for i, r in enumerate(current) if i != 1])
        current = []
    return found


def unclosed(cell):
    """A brace or square bracket opened in the cell and not closed in it (set text and ranges cut over two cells)."""
    return any(cell.count(a) != cell.count(b) for a, b in (('{', '}'), ('[', ']')))


def faults(rows):
    width = max(map(len, rows))
    rows = [r + [''] * (width - len(r)) for r in rows]
    filled = [sum(bool(c) for c in r) for r in rows]
    empty = sum(1 for n in filled if n == 0)
    sparse = sum(1 for n in filled if 0 < n and width >= 5 and n <= max(1, width // 3)) if len(rows) > 1 else 0
    split = []
    for r, row in enumerate(rows):
        for c in range(width):
            cell = row[c].replace('\\', '')
            if cell and unclosed(cell):
                split.append((r, c, cell))
            if c + 1 < width and cell and row[c + 1]:
                nxt = row[c + 1].replace('\\', '')
                tail = cell.split()[-1]
                # a one or two letter tail ("a") then a short lower-case head ("ge"): one word cut at a column edge
                if re.fullmatch(r'[A-Za-z]{1,2}', tail) and re.fullmatch(r'[a-z]{2,4}', nxt) \
                        and nxt not in COMMON and not (len(tail) == 2 and tail.islower() and tail in COMMON):
                    split.append((r, c, f'{cell} | {nxt}'))
    merged = []
    for c in range(width):
        column = [(r, rows[r][c]) for r in range(len(rows)) if rows[r][c]]
        counts = [(r, [t for t in v.replace('<br>', ' ').split() if NUMBER.match(t)], v) for r, v in column]
        single = sum(1 for _, nums, v in counts if len(nums) == 1 and len(v.split()) == 1)
        if len(column) >= 3 and single >= 2 and single * 10 >= len(column) * 4:
            for r, nums, v in counts:
                if len(nums) >= 2 and len(v.replace('<br>', ' ').split()) == len(nums):
                    merged.append((r, c, v))
    return {'rows': len(rows), 'cols': width, 'empty': empty, 'sparse': sparse, 'split': split, 'merged': merged}


def page_records(root, convert):
    from pdf_pipeline import extract_pdf
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    out = root / 'out'
    if convert:
        shutil.rmtree(out, ignore_errors=True)
    for source, entry in manifest.items():
        folder = out / Path(entry['file']).stem
        if convert:
            folder.mkdir(parents=True)
            records = extract_pdf(root / entry['file'], folder)
        else:
            records = json.loads((folder / 'pages.json').read_text(encoding='utf-8'))
        for page, record in zip(entry['pages'], records):
            yield source, page, record


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    root = Path(args[0])
    label = args[1] if len(args) > 1 else ''
    detail = '--detail' in sys.argv
    totals = dict(tables=0, empty=0, sparse=0, split=0, merged=0, faulty=0)
    for source, page, record in page_records(root, '--convert' in sys.argv):
        for number, rows in enumerate(tables_in(record['markdown']), 1):
            result = faults(rows)
            totals['tables'] += 1
            for key in ('empty', 'sparse'):
                totals[key] += result[key]
            totals['split'] += len(result['split'])
            totals['merged'] += len(result['merged'])
            if result['empty'] or result['sparse'] or result['split'] or result['merged']:
                totals['faulty'] += 1
                print(f"{label} {source} p{page} table {number} ({result['rows']}x{result['cols']}): empty {result['empty']}, "
                      f"sparse {result['sparse']}, split {len(result['split'])}, merged {len(result['merged'])}")
                if detail:
                    for kind in ('split', 'merged'):
                        for r, c, text in result[kind][:6]:
                            print(f'    {kind} row {r} col {c}: {text}')
    print(f"{label} TABLES: {totals['tables']}, with faults {totals['faulty']}; empty rows {totals['empty']}, "
          f"sparse rows {totals['sparse']}, split words {totals['split']}, merged cells {totals['merged']}")


if __name__ == '__main__':
    main()
