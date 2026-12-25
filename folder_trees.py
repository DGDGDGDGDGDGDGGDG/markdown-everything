"""Folder trees: kept with their indentation, as a fenced block.

A tree is either drawn with branch signs (├── └──) or is a list of file and folder names set in at several depths.
"""
import re

BRANCH = re.compile(r'^[\s│|]*(?:[├└]|[|+`\\]--)')
# one file or folder name, with an optional comment
NAME = re.compile(r'^[\w.@~$-]+(?:/|\.[A-Za-z]\w{0,4})(?:\s+(?:#|//|←|<-).*)?$')


def is_tree(lines):
    """True for the lines of a folder tree; each line keeps whatever indentation shows its depth."""
    lines = [line for line in lines if line.strip()]
    if len(lines) < 3:
        return False
    if sum(bool(BRANCH.match(line)) for line in lines) >= 2:
        return True
    names = [line.strip() for line in lines]
    return (all(NAME.match(name) for name in names) and any('/' in name.split()[0] for name in names)
            and len({len(line) - len(line.lstrip()) for line in lines}) > 1)


def _page_lines(page):
    """(left edge of the first visible character, baseline, size, text) of each horizontal line."""
    for block in page.get_text('rawdict')['blocks']:
        for line in block.get('lines', []):
            if abs(line['dir'][0] - 1) > .001 or abs(line['dir'][1]) > .001:
                continue
            chars = [(c, span['size']) for span in line['spans'] for c in span.get('chars', [])]
            text = ''.join(c['c'] for c, _ in chars).strip()
            if text:
                first, size = next(item for item in chars if item[0]['c'].strip())
                yield first['origin'][0], first['origin'][1], size, text


def _member(text):
    return bool(BRANCH.match(text) or NAME.match(text) or text in ('│', '|'))


def page_trees(page):
    """The folder trees of a PDF page, each a list of indented lines."""
    runs, run = [], []
    for line in sorted(_page_lines(page), key=lambda line: (line[1], line[0])):
        if not _member(line[3]):
            continue  # text beside the tree, at other heights or in another column, does not break it
        if run and not (0 < line[1] - run[-1][1] <= 2.4 * line[2] and abs(line[0] - run[-1][0]) < 14 * line[2]):
            runs.append(run)
            run = []
        run.append(line)
    runs.append(run)
    trees = []
    for run in runs:
        if not run:
            continue
        left = min(line[0] for line in run)
        steps = [line[0] - left for line in run if line[0] - left > .4 * line[2]]
        step = min(steps, default=1)
        lines = [' ' * (4 * round((x - left) / step)) + text for x, _, _, text in run]
        if is_tree(lines):
            trees.append(lines)
    return trees


def _flat(line):
    return ''.join(line.replace('\\', '').split())


def fence(content, page):
    """content with each folder tree of the page, where its lines stand one after another, written as a fenced block."""
    for tree in page_trees(page):
        wanted = [_flat(line) for line in tree]
        lines = content.split('\n')
        filled = [(number, _flat(line.lstrip('#'))) for number, line in enumerate(lines) if line.strip()]
        for at in range(len(filled) - len(wanted) + 1):
            if [text for _, text in filled[at:at + len(wanted)]] != wanted:
                continue
            first, last = filled[at][0], filled[at + len(wanted) - 1][0]
            if sum(line.startswith('```') for line in lines[:first]) % 2 == 0:
                content = '\n'.join(lines[:first] + ['```', *tree, '```'] + lines[last + 1:])
            break
    return content
