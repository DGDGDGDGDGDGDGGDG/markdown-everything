"""Print page-by-page text and review instructions from pipeline output.

Usage: pages.py <output folder> [page numbers or ranges, e.g. 3 8-12]

Prints the flagged page numbers, the Markdown of unflagged pages, and the content
of flagged pages that their picture does not show: annotation, form value and link
blocks, speaker notes, comments, slide links and hidden-slide marks.
"""
import argparse
import json
import re
import sys
from pathlib import Path

MARKER = '[PDF annotations, form values and links'
SAVED = ('speaker notes: ', 'comment: ', 'link: ', 'hidden slide')  # Office notes a page picture lacks


def parse_pages(items, numbers):
    """Page numbers chosen by words such as "3", "8-12", "3,5" or "all"; ValueError if invalid."""
    wanted = set()
    for item in (part for word in items for part in str(word).split(',') if part):
        if item.casefold() == 'all':
            wanted.update(numbers)
            continue
        match = re.fullmatch(r'(\d+)(?:-(\d+))?', item)
        first, last = (int(match[1]), int(match[2] or match[1])) if match else (0, 0)
        if not match or first > last or first not in numbers or last not in numbers:
            raise ValueError(f'Invalid page or range "{item}"; this document has pages 1-{len(numbers)}')
        wanted.update(range(first, last + 1))
    return wanted


def page_block(record, content):
    """What to print for one page: its Markdown, or only its saved extras if flagged ('' when none)."""
    section = content['markdown'].strip()
    if not record['reasons']:
        return section
    extras = section[section.index(MARKER):] if MARKER in section else ''
    notes = [f'[{note}]' for note in content.get('notes', []) if note.startswith(SAVED)]
    blocks = [extras] if extras else []
    blocks += [note for note in notes if note not in extras]
    return f"## Page {record['page']} (saved extras only)\n\n" + '\n\n'.join(blocks) if blocks else ''


def _main(argv=None):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('pages', nargs='*', help='page numbers or ranges, e.g. 3 8-12')
    parser.add_argument('--decorations', action='store_true', help='list repeated margin-image candidates once each')
    args = parser.parse_args(argv)
    folder = args.folder
    report = json.loads((folder / 'report.json').read_text(encoding='utf-8'))
    if not isinstance(report, dict) or not isinstance(report.get('pages'), list):
        raise ValueError('report.json must contain a pages list')
    records = report['pages']
    if any(not isinstance(r, dict) or type(r.get('page')) is not int or not isinstance(r.get('reasons'), list) or any(not isinstance(v, str) for v in r['reasons']) for r in records):
        raise ValueError('report.json has invalid page records')
    if [r['page'] for r in records] != list(range(1, len(records) + 1)):
        raise ValueError('report.json page numbers must be consecutive from 1')
    if args.decorations:
        candidates = report.get('decorations', [])
        print(f'{len(candidates)} repeated margin-image candidate(s). Repetition does not establish meaning.')
        for item in candidates:
            print(f"\nID: {item['id']}\nPages: {', '.join(map(str, item['pages']))}\n"
                  f"Preview: {folder / item['preview']}\n"
                  f"Status: {'explicitly ignored' if item['ignored'] else 'review required'}")
        print('\nReview the preview and an original page in context before using --ignore-decoration ID. '
              'Every candidate remains flagged by default.')
        return
    contents = json.loads((folder / 'pages.json').read_text(encoding='utf-8'))
    if not isinstance(contents, list) or any(not isinstance(c, dict) or not isinstance(c.get('markdown'), str) or not isinstance(c.get('notes', []), list) or any(not isinstance(n, str) for n in c.get('notes', [])) for c in contents):
        raise ValueError('pages.json must contain page objects with Markdown text')
    if len(contents) != len(records):
        raise SystemExit('pages.json and report.json disagree; convert the PDF again')

    if any(c.get('page', r['page']) != r['page'] for r, c in zip(records, contents)):
        raise ValueError('pages.json and report.json page numbers disagree')
    numbers = {record['page'] for record in records}
    try:
        wanted = parse_pages(args.pages, numbers)
    except ValueError as exc:
        raise SystemExit(str(exc))

    chosen = [(r, c) for r, c in zip(records, contents) if not wanted or r['page'] in wanted]
    flagged = [str(r['page']) for r, _ in chosen if r['reasons']]
    print(f"Pages in scope: {len(chosen)}. Flagged, view the original page: {', '.join(flagged) or 'none'}")
    if report.get('decorations'):
        print('Repeated margin-image candidates are listed by: pages.py <output folder> --decorations')
    ignored = {d for r, _ in chosen for d in r.get('ignored_decorations', [])}
    if ignored:
        print(f'{len(ignored)} reviewed decoration(s) explicitly ignored in this scope; other review flags still apply.')

    for record, content in chosen:
        block = page_block(record, content)
        if block:
            print('\n' + block)


def main(argv=None):
    try:
        return _main(argv)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f'Cannot read page output: {exc}. Convert the original again.') from None


if __name__ == '__main__':
    main()
