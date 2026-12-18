"""Merge Markdown files, in the order given, into one document.

Usage: markdown-converter merge INPUT.md INPUT.md [...] --output MERGED.md [--title TITLE] [--no-source-headings]

Any Markdown works: first extractions, VLM-enriched files, or a mixture. Merging never runs a
VLM and never swaps in another version of a file; the content of each input is kept as it is.
Local images are copied into a companion folder beside the output, other relative links are
rebased, external links are kept, and each document's anchors, reference definitions and
footnotes are given a per-document prefix so they cannot collide. Missing files are reported.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import urllib.parse

IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.svg', '.webp', '.tif', '.tiff'}
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')
CODE_SPAN = re.compile(r'(`+)(?:(?!\1).)+?\1')
HEADING = re.compile(r'^( {0,3})(#{1,6})([ \t]+)(.*?)[ \t]*(?:\{#([^}\s]+)\})?[ \t]*$')
REFERENCE_DEFINITION = re.compile(r'^( {0,3})\[([^\]^][^\]]*)\]:[ \t]*(<[^>]*>|\S+)(.*)$')
FOOTNOTE = re.compile(r'\[\^([^\]\s]+)\]')
# [text](destination "title") and ![alt](destination "title"); nested brackets one level deep.
INLINE = re.compile(r'(!?)\[((?:[^\[\]\\]|\\.|\[[^\[\]]*\])*)\]\(\s*(<[^>]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)'
                    r'((?:\s+(?:"[^"]*"|\'[^\']*\'|\([^)]*\)))?)\s*\)')
REFERENCE_USE = re.compile(r'(!?)\[((?:[^\[\]\\]|\\.|\[[^\[\]]*\])*)\](?:\[([^\]]*)\])?(?![(:\[])')
HTML_ATTRIBUTE = re.compile(r'(<(?:img|a|source|video|audio)\b[^>]*?\b)(src|href)(\s*=\s*)(["\'])(.*?)\4', re.IGNORECASE)
HTML_ID = re.compile(r'(<[a-z][^>]*?\s)(id|name)(\s*=\s*)(["\'])(.*?)\4', re.IGNORECASE)


class MergeError(Exception):
    pass


def slug(text, used):
    """The anchor most Markdown renderers (GitHub style) give a heading."""
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    value = re.sub(r'[^\w\- ]', '', text.strip().casefold()).replace(' ', '-')
    base, count = value, used.get(value, 0)
    if count:
        value = f'{base}-{count}'
    used[base] = count + 1
    return value


def external(destination):
    return bool(re.match(r'^[a-z][a-z0-9+.\-]*:', destination, re.IGNORECASE)) or destination.startswith('//')


def label_key(label):
    return ' '.join(label.split()).casefold()


class Document:
    def __init__(self, path, number):
        self.path, self.number = path, number
        self.prefix = f'd{number}-'
        self.text = path.read_text(encoding='utf-8-sig')
        self.anchors = {}  # original anchor -> namespaced anchor
        self.labels = set()
        self.footnotes = set()
        self.scan()

    def lines(self):
        """(line, in_code) pairs; fenced code is never rewritten."""
        fence = None
        html_end = None
        list_content = None
        for line in self.text.split('\n'):
            if html_end is not None:
                if re.search(html_end, line, re.I):
                    html_end = None
                yield line, True
                continue
            opening = re.search(r'^ {0,3}(?:<!--|<(pre|script|style|textarea)(?:\s|>))', line, re.I) if fence is None else None
            if opening:
                end = r'-->' if opening[0].lstrip() == '<!--' else r'</' + opening[1] + r'\s*>'
                if not re.search(end, line[opening.end():], re.I):
                    html_end = end
                yield line, True
                continue
            match = FENCE.match(line)
            if fence is None and match:
                fence = match[1]
                yield line, True
            elif fence is not None:
                if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) and not line.strip()[len(match[1]):]:
                    fence = None
                yield line, True
            else:
                expanded = line.expandtabs(4)
                indent = len(expanded) - len(expanded.lstrip())
                marker = re.match(r' *(?:[-+*]|\d+[.)]) +', expanded)
                code = indent >= 4 and (list_content is None or indent >= list_content + 4)
                if line.strip() and not code:
                    if marker:
                        list_content = marker.end()
                    elif indent == 0:
                        list_content = None
                yield line, code

    def scan(self):
        used = {}
        for line, code in self.lines():
            if code:
                continue
            heading = HEADING.match(line)
            if heading:
                explicit = heading[5]
                anchor = explicit or slug(heading[4], used)
                if explicit:
                    used[explicit] = used.get(explicit, 0) + 1
                self.anchors.setdefault(anchor, self.prefix + anchor)
            for match in HTML_ID.finditer(line):
                self.anchors.setdefault(match[5], self.prefix + match[5])
            definition = REFERENCE_DEFINITION.match(line)
            if definition:
                self.labels.add(label_key(definition[2]))
            for note in FOOTNOTE.finditer(line):
                self.footnotes.add(note[1])


class Merger:
    def __init__(self, inputs, output, assets):
        self.inputs, self.output, self.assets = inputs, output, assets
        self.documents = []
        self.copied = {}  # (source path) -> asset name
        self.names = set()
        self.missing = {}  # report line -> number of links
        self.by_path = {}

    def asset_name(self, source):
        key = os.path.normcase(str(source.resolve()))
        if key in self.copied:
            return self.copied[key]
        stem, suffix = source.stem, source.suffix
        name, number = source.name, 2
        while name.casefold() in self.names:
            name = f'{stem}-{number}{suffix}'
            number += 1
        self.names.add(name.casefold())
        self.copied[key] = name
        self.assets.mkdir(exist_ok=True)
        shutil.copy2(source, self.assets / name)
        return name

    def note_missing(self, document, value, target):
        key = f'{document.path.name}: {value} (looked for {target})'
        self.missing[key] = self.missing.get(key, 0) + 1

    def destination(self, document, raw, image):
        """Rewrite one link destination for the merged file's location."""
        wrapped = raw.startswith('<') and raw.endswith('>')
        value = raw[1:-1] if wrapped else raw
        if not value or external(value):
            return raw
        if value.startswith('#'):
            fragment = urllib.parse.unquote(value[1:])
            return '#' + document.anchors.get(fragment, document.prefix + fragment)
        path_part, hash_mark, fragment = value.partition('#')
        path_part, query_mark, query = path_part.partition('?')
        target = (document.path.parent / urllib.parse.unquote(path_part)).resolve()
        other = self.by_path.get(os.path.normcase(str(target)))
        if other is not None:  # a link to another merged input points inside the merged file
            if hash_mark and fragment:
                return '#' + other.anchors.get(urllib.parse.unquote(fragment), other.prefix + fragment)
            return '#' + other.prefix.rstrip('-')
        if image or (target.suffix.casefold() in IMAGE_SUFFIXES and target.is_file()):
            if target.is_file():
                name = self.asset_name(target)
                new = f'{self.assets.name}/{name}'
            else:
                self.note_missing(document, value, target)
                new = os.path.relpath(target, self.output.parent).replace(os.sep, '/')
        else:
            if not target.exists():
                self.note_missing(document, value, target)
            new = os.path.relpath(target, self.output.parent).replace(os.sep, '/')
        new += (query_mark + query) + (hash_mark + fragment)
        if wrapped or re.search(r'[\s()<>]', new):
            return f'<{new}>'
        return new

    def rewrite_inline(self, document, segment):
        def inline(match):
            bang, text, raw, title = match.groups()
            text = INLINE.sub(inline, text) if not bang else text
            return f'{bang}[{text}]({self.destination(document, raw, bool(bang))}{title})'

        def html(match):
            image = match[0].lower().startswith(('<img', '<source', '<video', '<audio')) and match[2].lower() == 'src'
            raw = match[5]
            new = self.destination(document, raw, image)
            return f'{match[1]}{match[2]}{match[3]}{match[4]}{new.strip("<>") if new != raw else raw}{match[4]}'

        def html_id(match):
            return f'{match[1]}{match[2]}{match[3]}{match[4]}{document.anchors.get(match[5], document.prefix + match[5])}{match[4]}'

        def reference(match):
            bang, text, label = match.groups()
            key = label_key(label if label else text)
            if key not in document.labels or text.startswith('^'):
                return match[0]
            if label is None:  # shortcut [label]
                return f'{bang}[{text}][{document.prefix}{label_key(text)}]'
            return f'{bang}[{text}][{document.prefix}{key}]'

        def unescaped(pattern, replace, text):
            def guarded(match):
                before = text[:match.start()]
                escapes = len(before) - len(before.rstrip('\\'))
                return match[0] if escapes % 2 else replace(match)
            return pattern.sub(guarded, text)

        segment = unescaped(INLINE, inline, segment)
        segment = HTML_ATTRIBUTE.sub(html, segment)
        segment = HTML_ID.sub(html_id, segment)
        segment = unescaped(REFERENCE_USE, reference, segment)
        segment = unescaped(FOOTNOTE, lambda m: f'[^{document.prefix}{m[1]}]', segment)
        return segment

    def rewrite_line(self, document, line):
        definition = REFERENCE_DEFINITION.match(line)
        if definition:
            indent, label, raw, rest = definition.groups()
            image = Path(urllib.parse.unquote(raw.strip('<>').partition('#')[0])).suffix.casefold() in IMAGE_SUFFIXES
            return f'{indent}[{document.prefix}{label_key(label)}]: {self.destination(document, raw, image)}{rest}'
        prefix = ''
        heading = HEADING.match(line)
        if heading:
            anchor = heading[5] or None
            if anchor:
                line = line.replace('{#' + anchor + '}', '{#' + document.prefix + anchor + '}')
        # Leave inline code untouched.
        pieces, last = [], 0
        for code in CODE_SPAN.finditer(line):
            pieces.append(self.rewrite_inline(document, line[last:code.start()]))
            pieces.append(code[0])
            last = code.end()
        pieces.append(self.rewrite_inline(document, line[last:]))
        return prefix + ''.join(pieces)

    def render(self, document):
        used, out = {}, []
        for line, code in document.lines():
            if code:
                out.append(line)
                continue
            heading = HEADING.match(line)
            if heading:
                anchor = heading[5] or slug(heading[4], used)
                if heading[5]:
                    used[heading[5]] = used.get(heading[5], 0) + 1
                out.append(f'<a id="{document.anchors[anchor]}"></a>')
            out.append(self.rewrite_line(document, line))
        return '\n'.join(out).strip('\n')

    def merge(self, title=None, source_headings=True):
        for number, path in enumerate(self.inputs, 1):
            document = Document(path, number)
            self.documents.append(document)
            self.by_path.setdefault(os.path.normcase(str(path.resolve())), document)
        parts = []
        if title:
            parts.append(f'# {title}')
        for document in self.documents:
            relative = os.path.relpath(document.path, self.output.parent).replace(os.sep, '/')
            header = f'<!-- merged-source {document.number}: {relative} -->\n<a id="{document.prefix.rstrip("-")}"></a>'
            if source_headings:
                header += f'\n\n# Source {document.number}: {document.path.name}'
            parts.append(header + '\n\n' + self.render(document))
        return '\n\n'.join(parts) + '\n'


def merge(inputs, output, title=None, source_headings=True):
    inputs = [Path(i).resolve() for i in inputs]
    output = Path(output).resolve()
    for path in inputs:
        if not path.is_file():
            raise MergeError(f'input not found: {path}')
    if any(os.path.normcase(str(output)) == os.path.normcase(str(p)) for p in inputs):
        raise MergeError(f'the output {output} is one of the inputs; choose a new file name')
    if output.exists():
        raise MergeError(f'{output} already exists; choose a new file name (existing files are never overwritten)')
    if not output.parent.is_dir():
        raise MergeError(f'the output folder {output.parent} does not exist')
    assets = output.with_name(f'{output.stem}_assets')
    if assets.exists():
        raise MergeError(f'the asset folder {assets} already exists; choose another output name')
    merger = Merger(inputs, output, assets)
    try:
        text = merger.merge(title, source_headings)
        with output.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(text)
    except BaseException:
        if assets.exists() and not output.exists():
            shutil.rmtree(assets)  # only the folder this call created
        raise
    return merger


def main(argv=None):
    sys.stdout.reconfigure(errors='replace')
    parser = argparse.ArgumentParser(prog='markdown-converter merge', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('inputs', nargs='+', type=Path, metavar='INPUT.md', help='Markdown files, in merge order')
    parser.add_argument('--output', '-o', type=Path, required=True, metavar='MERGED.md',
                        help='new Markdown file to write (never overwritten)')
    parser.add_argument('--title', help='a title heading for the merged document')
    parser.add_argument('--no-source-headings', action='store_true',
                        help='do not add a heading naming each source file')
    args = parser.parse_args(argv)
    if len(args.inputs) < 2:
        parser.error('give at least two input files')
    try:
        merger = merge(args.inputs, args.output, args.title, not args.no_source_headings)
    except (MergeError, OSError, UnicodeDecodeError) as exc:
        print(f'Could not merge: {exc}')
        return 2
    print(f'Merged {len(args.inputs)} files into {args.output.resolve()}')
    if merger.copied:
        print(f'Copied {len(merger.copied)} image(s) into {merger.assets}')
    if merger.missing:
        total = sum(merger.missing.values())
        print(f'Missing linked files ({len(merger.missing)} distinct, {total} links); '
              'their links were kept and rebased, but will not resolve:')
        for item, count in merger.missing.items():
            print(f'  - {item}' + (f' [{count} links]' if count > 1 else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
