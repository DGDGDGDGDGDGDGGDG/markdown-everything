"""Convert everything dropped into a folder and keep a list for later review.

Usage:
  inbox.py [folder]              convert new or changed files once
  inbox.py [folder] --watch      keep converting as files arrive (Ctrl+C to stop)
  inbox.py [folder] --done 3 4   mark list items as checked

The folder defaults to "Convert Inbox" on the Desktop. The list is "To check.md" inside it.
A password-protected PDF is listed, not converted: convert it with `convert --password-env NAME`
and check the item off, or drop an unlocked copy in.
A file that fails to convert is tried again: on every one-off run, and by the watcher after the
RETRY_DELAYS. Marking its list item as checked stops the retries until the file changes.
"""
import argparse
import contextlib
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # bundled Python does not add this
import convert
import pdfengine

LIST = 'To check.md'
STATE = 'inbox-state.json'
TYPES = ('.pdf', *convert.STRUCTURED, '.html', '.htm', '.epub')
LOCK = '.inbox.lock'
FAILED = 'could not be converted: '
RETRY_DELAYS = (30, 120, 600)  # seconds; the watcher gives up after the last retry


@contextlib.contextmanager
def locked(folder):
    """Keep other inbox processes from changing the list. The system frees the lock if a process dies."""
    with open(folder / LOCK, 'a+b') as handle:
        deadline = time.monotonic() + 30
        while True:
            try:
                if os.name == 'nt':
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
        try:
            yield
        finally:
            if os.name == 'nt':  # elsewhere closing the file releases the lock
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def load(folder):
    path = folder / STATE
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'files': {}, 'items': [], 'next': 1}


def save(folder, state):
    temporary = folder / f'{STATE}.tmp'
    temporary.write_text(json.dumps(state, indent=1), encoding='utf-8')
    temporary.replace(folder / STATE)
    open_items = [i for i in state['items'] if not i['done']]
    lines = ['# To check when convenient', '',
             f'{len(open_items)} open items. Each was flagged because code could not fully read it.']
    for name in dict.fromkeys(i['file'] for i in open_items):
        group = [i for i in open_items if i['file'] == name]
        lines += ['', f'## {name}', f"Text: {group[0]['output']}  ", f"Folder: {group[0]['folder']}", '']
        lines += [f"- [{i['id']}] {i['where']}: {i['reason']}" + (f" (view: {i['view']})" if i['view'] else '')
                  for i in group]
    (folder / LIST).write_text('\n'.join(lines) + '\n', encoding='utf-8')


def failure(state, name):
    """The list item saying that this file could not be converted, if there is one."""
    return next((i for i in state['items']
                 if i['file'] == name and i['output'] == '-' and i['reason'].startswith(FAILED)), None)


def record(folder, name, digest, output, check, flags):
    """Add one conversion result to the list as it is now, which may have changed during the conversion."""
    with locked(folder):
        state = load(folder)
        previous = failure(state, name) if state['files'].get(name) == digest else None
        state['items'] = [i for i in state['items'] if i['file'] != name]
        if previous and not output:  # the same file failed again: keep its number and checked mark
            state['items'].append({**previous, 'reason': flags[0]['reason']})
        else:
            for item in flags:
                state['items'].append({'id': state['next'], 'file': name, 'done': False,
                                       'output': output.name if output else '-',
                                       'folder': check.name if check else '-', **item})
                state['next'] += 1
        state['files'][name] = digest
        save(folder, state)


def scan(folder, wait=False, retries=None):
    """Convert new, changed and failed files. The watcher passes retries to space out repeated attempts."""
    for source in sorted(folder.iterdir()):
        if not source.is_file() or source.suffix.casefold() not in TYPES or source.name.startswith(('~$', '.')):
            continue
        try:
            size = source.stat().st_size
            if wait:  # leave files that are still being copied for the next round
                time.sleep(1)
                if source.stat().st_size != size:
                    continue
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
        except OSError:
            continue
        with locked(folder):
            state = load(folder)
        attempts = 0
        if state['files'].get(source.name) == digest:
            item = failure(state, source.name)
            if not item or item['done']:
                continue
            if retries is not None and source.name in retries:
                tried, attempts, due = retries[source.name]
                if tried != digest:
                    attempts = 0
                elif attempts > len(RETRY_DELAYS) or time.monotonic() < due:
                    continue
        print(f'Converting {source.name} ...', flush=True)
        protected = False
        try:
            output, check, flags = convert.convert_file(source, jobs=0)
        except Exception as exc:
            output, check = None, None
            protected = isinstance(exc, pdfengine.PasswordError)
            flags = [{'where': 'File', 'reason': f'{FAILED}{exc}', 'view': None}]
        record(folder, source.name, digest, output, check, flags)
        print(f'  {len(flags)} item(s) to check later', flush=True)
        if retries is not None:
            if output:
                retries.pop(source.name, None)
            elif protected:  # trying again cannot help until the file is replaced
                retries[source.name] = (digest, len(RETRY_DELAYS) + 1, 0)
            else:
                delay = RETRY_DELAYS[attempts] if attempts < len(RETRY_DELAYS) else 0
                retries[source.name] = (digest, attempts + 1, time.monotonic() + delay)
    with locked(folder):
        save(folder, load(folder))


def main(argv=None):
    sys.stdout.reconfigure(errors='replace')
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', nargs='?', type=Path, default=Path.home() / 'Desktop/Convert Inbox')
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--done', nargs='+', type=int)
    import ocr_guard
    ocr_guard.add_gpu_option(parser)
    args = parser.parse_args(argv)
    if args.gpu:
        ocr_guard.use_gpu()
    folder = args.folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if args.done:
        with locked(folder):
            state = load(folder)
            unknown = set(args.done) - {i['id'] for i in state['items']}
            if unknown:
                sys.exit(f'No such item: {sorted(unknown)}')
            for item in state['items']:
                item['done'] = item['done'] or item['id'] in args.done
            save(folder, state)
    elif args.watch:
        print(f'Watching {folder}. Drop files in; press Ctrl+C or close this window to stop.', flush=True)
        retries = {}
        while True:
            scan(folder, wait=True, retries=retries)
            time.sleep(4)
    else:
        scan(folder)
        print(f'List: {folder / LIST}')


if __name__ == '__main__':
    main()
