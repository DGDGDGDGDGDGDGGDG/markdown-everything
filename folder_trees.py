"""Folder trees: kept with their indentation, as a fenced block.

A tree is either drawn with branch signs (├── └──) or is a list of file and folder names set in at several depths.
"""
import re

BRANCH = re.compile(r'^[\s│|]*(?:[├└]|[|+`\\]--)')
# one file or folder name, with an optional comment: a folder, a file with its ending or one known to have none
COMMENT = r'(?:\s+(?:#|//|←|<-).*)?$'
NAME = re.compile(r'^([\w.@~$-]+(?:/|\.[A-Za-z]\w{0,4})|(?:[\w.@~$-]+ ){1,3}[\w.@~$-]+/'
                  r'|(?:Makefile|Dockerfile|Procfile|Gemfile|Rakefile|Vagrantfile|Jenkinsfile|Pipfile|Brewfile|Justfile'
                  r'|LICENSE|LICENCE|README|CHANGELOG|COPYING|AUTHORS|NOTICE|CODEOWNERS))' + COMMENT)
# any other name in one word, taken for an entry only where it is set in under a folder
WORD = re.compile(r'^([\w.@~$-]*\w)' + COMMENT)


def is_tree(lines):
    """True for the lines of a folder tree; each line keeps whatever indentation shows its depth."""
    lines = [line for line in lines if line.strip()]
    if len(lines) < 3:
        return False
    if sum(bool(BRANCH.match(line)) for line in lines) >= 2:
        return True
    depths = [len(line) - len(line.lstrip()) for line in lines]
    found = [NAME.match(line.strip()) or depth > min(depths) and WORD.match(line.strip())
             for line, depth in zip(lines, depths)]
    if not all(found):
        return False
    folders = [name[1].endswith('/') for name in found]
    # without a file, only folders all the way down: "Settings/" over "General" is a list, "km/" over "h" a unit
    files = any(not folder and NAME.match(line.strip()) for folder, line in zip(folders, lines))
    return (any(folders) and (files or all(folders)) and len(set(depths)) > 1
            and 2 * sum(bool(NAME.match(line.strip())) for line in lines) >= len(lines))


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
    runs = []  # trees set side by side are each gathered apart
    for line in sorted(_page_lines(page), key=lambda line: (line[1], line[0])):
        x, y, size, text = line
        strong = _member(text)
        if not strong and not WORD.match(text):
            continue  # text beside the tree, at other heights or in another column, does not break it
        near = [run for run in runs if .3 * size < y - run[-1][1] <= 2.4 * size and abs(x - run[-1][0]) < 14 * size
                and (strong or x > min(other[0] for other in run) + .4 * size)]
        if near:
            min(near, key=lambda run: abs(x - run[-1][0])).append(line)
        elif strong:
            runs.append([line])
    trees = []
    for run in runs:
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
