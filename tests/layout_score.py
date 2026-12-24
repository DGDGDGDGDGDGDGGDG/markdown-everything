"""Score how well tables and headings keep their shape in the Markdown.

usage: python tests/layout_score.py <set folder> [label] [--reuse]

The set folder holds (kept local, never committed) truth.json, {name: {headings: [[level, title]],
tables: [[[cell, ...], ...]]}}, and one PDF a page named <name>.pdf. Write the truth from the page pictures before
looking at any output. A table may list only some of its rows; an empty cell is ''.

Tables: each truth table is matched to the Markdown table that holds most of its cells.
  cells    truth cells that are a cell of their own in that table
  rows     truth rows whose cells all stand in one Markdown row, in order
  columns  pairs of cells one above the other (in successive listed rows) that stay in one Markdown column
  extra    Markdown tables matched to no truth table
Headings: a title counts when a Markdown heading below the page heading holds it.
  found    truth titles marked as headings
  right    Markdown headings that are truth titles
  levels   pairs of found titles on one page whose relative level is kept
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from heldout_score import normalise  # noqa: E402
from pdf_pipeline import extract_pdf  # noqa: E402


def key(text):
    text = re.sub(r'(?:\.\s?){3,}|…+', '', text.replace('\\|', '|').replace('\\*', '*'))
    return re.sub(r'[\s*`{}]|(?<![\w])_|_(?![\w])|[_^]', '', normalise(text).replace('−', '-').replace('–', '-')).casefold()


def markdown_tables(text):
    """[[[cell key, ...], ...], ...] for every run of pipe rows."""
    tables, run = [], []
    for line in text.split('\n') + ['']:
        line = line.strip()
        if line.startswith('|') and line.endswith('|') and len(line) > 1:
            if not re.fullmatch(r'[|\s:-]+', line):
                run.append([key(c) for c in re.split(r'(?<!\\)\|', line[1:-1])])
        elif run:
            tables.append(run)
            run = []
    return tables


def in_order(cells, row):
    """The columns of row that hold cells one for one, left to right, or None."""
    at, columns = 0, []
    for cell in cells:
        while at < len(row) and row[at] != cell:
            at += 1
        if at == len(row):
            return None
        columns.append(at)
        at += 1
    return columns


def score_table(truth, table):
    """(cells, rows, columns) as (hit, of) pairs."""
    truth = [[key(c) for c in row] for row in truth]
    wanted = [c for row in truth for c in row if c]
    have = Counter(c for row in table for c in row if c)
    cells = sum((Counter(wanted) & have).values())
    used, places, rows, of_rows = set(), [], 0, 0
    for row in truth:
        filled = [(i, c) for i, c in enumerate(row) if c]
        best, where = None, {}
        for number, line in enumerate(table):
            if number in used:
                continue
            columns = in_order([c for _, c in filled], line)
            if columns is not None:
                best, where = number, {i: k for (i, _), k in zip(filled, columns)}
                break
        if best is None:  # the row is broken: place each cell by the row that holds most of it, for the column score
            held = [(sum((Counter(c for _, c in filled) & Counter(line)).values()), -n) for n, line in enumerate(table)]
            if held and max(held)[0]:
                line = table[-max(held)[1]]
                where = {i: line.index(c) for i, c in filled if c in line}
        else:
            used.add(best)
        places.append(where)
        if len(filled) > 1:
            of_rows += 1
            rows += best is not None
    columns, of_columns = 0, 0
    for i in range(max(map(len, truth), default=0)):
        stack = [(row[i], where.get(i)) for row, where in zip(truth, places) if i < len(row) and row[i]]
        for (_, above), (_, below) in zip(stack, stack[1:]):
            of_columns += 1
            columns += above is not None and above == below
    return (cells, len(wanted)), (rows, of_rows), (columns, of_columns)


def score_page(truth, text):
    total = Counter()
    tables = markdown_tables(text)
    matched = set()
    for wanted in truth.get('tables', []):
        cells = Counter(key(c) for row in wanted for c in row if c)
        overlap = [(sum((cells & Counter(c for row in t for c in row if c)).values()), -n)
                   for n, t in enumerate(tables) if n not in matched]
        best = max(overlap, default=(0, 0))
        table = []
        if best[0] * 4 >= sum(cells.values()):
            matched.add(-best[1])
            table = tables[-best[1]]
        for name, (hit, of) in zip(('cells', 'rows', 'columns'), score_table(wanted, table)):
            total[name] += hit
            total[name + ' of'] += of
    total['extra'] = len(tables) - len(matched)
    marked = [(len(m[1]), key(m[2])) for m in re.finditer(r'^(#{2,6}) +(.+)$', text, re.MULTILINE)
              if not re.fullmatch(r'Page \d+|Contents', m[2])]
    found, taken = [], set()
    for level, title in truth.get('headings', []):
        wanted = key(title).rstrip('.:')
        for n, (depth, heading) in enumerate(marked):
            if n not in taken and wanted in heading and len(wanted) * 2 >= len(heading):
                taken.add(n)
                found.append((level, depth))
                break
    total['found'] = len(found)
    total['found of'] = len(truth.get('headings', []))
    total['right'] = len(taken)
    total['right of'] = len(marked)
    for n, (level, depth) in enumerate(found):
        for other, other_depth in found[n + 1:]:
            total['levels of'] += 1
            total['levels'] += (level > other) - (level < other) == (depth > other_depth) - (depth < other_depth)
    return total


def main():
    folder = Path(sys.argv[1])
    label = next((a for a in sys.argv[2:] if a != '--reuse'), folder.name)
    truth = json.loads((folder / 'truth.json').read_text(encoding='utf-8'))
    out = folder / 'out'
    out.mkdir(exist_ok=True)
    total, pages = Counter(), {}
    for name, wanted in sorted(truth.items()):
        saved = out / f'{name}.md'
        if '--reuse' not in sys.argv:
            extract_pdf(folder / f'{name}.pdf', out / name)
            saved.write_text((out / name / 'extracted.md').read_text(encoding='utf-8'), encoding='utf-8')
        pages[name] = score_page(wanted, saved.read_text(encoding='utf-8'))
        total += pages[name]
    (out / 'layout.json').write_text(json.dumps(pages, indent=1), encoding='utf-8')
    share = lambda name: f"{name} {total[name]}/{total[name + ' of']} ({100 * total[name] / max(total[name + ' of'], 1):.0f}%)"
    print(f"{label}: tables: {share('cells')}, {share('rows')}, {share('columns')}, extra {total['extra']}")
    print(f"{label}: headings: {share('found')}, {share('right')}, {share('levels')}")


if __name__ == '__main__':
    main()
