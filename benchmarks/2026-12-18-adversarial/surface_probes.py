"""Reproduce fallback, literal-merge and malformed-metadata probes.

Run with the project's configured Python. Each run keeps a fresh directory under
tmp/ and writes a ledger; findings do not make this diagnostic script fail.
No model or network access is requested.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import merge

FILES = {
    'plain.txt': b'ALPHA\n\nBETA\n',
    'utf16.txt': 'ALPHA Ω 中文'.encode('utf-16'),
    'latin1.txt': 'café £ 20'.encode('cp1252'),
    'sample.json': b'{"amount": 123, "nested": {"token": "OMEGA"}}',
    'sample.xml': b'<root><item>OMEGA</item></root>',
    'sample.html': b'<h1>ALPHA</h1><p>Visible</p><script>SECRET_SCRIPT</script><p hidden>SECRET_HIDDEN</p><table><tr><td>A</td><td>B</td></tr></table><math><mfrac><mi>x</mi><mn>2</mn></mfrac></math>',
    'empty.html': b'',
    'sample.md': b'# ALPHA\n\n[local](missing.txt)\n',
    'sample.eml': b'From: a@example.com\nTo: b@example.com\nSubject: ALPHA\nContent-Type: text/plain\n\nOMEGA',
    'sample.ics': b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:ALPHA\nEND:VEVENT\nEND:VCALENDAR',
    'bad.epub': b'not a zip',
    'empty.zip': None,
    'unsupported.bin': b'\x00\xff\x01',
    'bad.docx': b'broken', 'bad.pptx': b'broken', 'bad.xlsx': b'broken',
}
EXPECTED = {
    'plain.txt': ['ALPHA', 'BETA'], 'utf16.txt': ['ALPHA Ω 中文'],
    'latin1.txt': ['café £ 20'], 'sample.json': ['123', 'OMEGA'],
    'sample.xml': ['OMEGA'], 'sample.html': ['ALPHA', 'Visible', 'x/2'],
    'sample.md': ['ALPHA', 'missing.txt'], 'sample.eml': ['OMEGA', 'Subject: ALPHA'],
    'sample.ics': ['SUMMARY:ALPHA'],
}
MERGES = {
    'indented_list_code': '    - [label](asset.txt)\n',
    'escaped_link': '\\[literal](asset.txt)\n',
    'html_comment': '<!-- [literal](asset.txt) -->\n',
    'inline_code': '`[literal](asset.txt)`\n',
    'fenced_code': '```md\n[label](asset.txt)\n```\n',
    'html_pre': '<pre>\n[label](asset.txt)\n</pre>\n',
    'html_script': '<script>const x="[label](asset.txt)";</script>\n',
    'footnote_inline_code': '[^n]: `[literal](asset.txt)`\n',
}


def command(script, args, folder):
    cmd = [sys.executable, str(ROOT / script), *map(str, args)]
    start = time.monotonic()
    try:
        result = subprocess.run(cmd, cwd=folder, capture_output=True, timeout=90,
                                env={**os.environ, 'PYTHONUTF8': '1'})
        code = result.returncode
        log = (result.stdout + result.stderr).decode('utf-8', 'replace')
    except subprocess.TimeoutExpired:
        code, log = 124, 'TIMEOUT after 90 seconds'
    (folder / 'command.log').write_text(log, encoding='utf-8')
    return {'command': cmd, 'exit': code, 'seconds': round(time.monotonic() - start, 3),
            'traceback': 'Traceback (most recent call last)' in log}


def main():
    (ROOT / 'tmp').mkdir(exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix='surface-probes-', dir=ROOT / 'tmp'))
    ledger = []

    def save():
        (base / 'ledger.json').write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding='utf-8')

    for name, data in FILES.items():
        folder = base / 'convert' / name.replace('.', '_')
        folder.mkdir(parents=True)
        source = folder / name
        if data is None:
            with zipfile.ZipFile(source, 'w'):
                pass
        else:
            source.write_bytes(data)
        record = command('convert.py', [source], folder)
        outputs = [p for p in folder.glob('*.md') if p != source]
        text = '\n'.join(p.read_text(encoding='utf-8') for p in outputs)
        record.update(id=name, surface='convert', native_attempted=True,
                      native_completed=bool(outputs), furthest_attempted='native',
                      ocr_attempted=False, decoration_attempted=False, vlm_attempted=False,
                      expected_exit=1 if name in ('unsupported.bin', 'bad.docx', 'bad.pptx', 'bad.xlsx') else 0,
                      expected_tokens=EXPECTED.get(name, []), output_text=text,
                      missing_expected_tokens=[s for s in EXPECTED.get(name, []) if s not in text])
        ledger.append(record)
        save()
        print(name, record['exit'], flush=True)

    for name, content in MERGES.items():
        folder = base / 'merge' / name
        folder.mkdir(parents=True)
        (folder / 'asset.txt').write_text('asset', encoding='utf-8')
        (folder / 'a.md').write_text(content, encoding='utf-8')
        (folder / 'b.md').write_text('other', encoding='utf-8')
        nested = folder / 'nested'
        nested.mkdir()
        merge.merge([folder / 'a.md', folder / 'b.md'], nested / 'result.md')
        text = (nested / 'result.md').read_text(encoding='utf-8')
        ledger.append({'id': name, 'surface': 'merge', 'stage': 'outside extraction waterfall',
                       'input': content, 'output': text,
                       'literal_changed': '[label](../asset.txt)' in text or '[literal](../asset.txt)' in text})
        save()

    # Output files are locally constructed metadata, never a personal document.
    malformed = {'missing': None, 'invalid_json': '{', 'wrong_root': '[]',
                 'wrong_pages': '{"pages": [null]}'}
    for name, data in malformed.items():
        for script, filename in [('pages.py', 'report.json'), ('vlm.py', 'conversion.json')]:
            folder = base / 'metadata' / (Path(script).stem + '_' + name)
            folder.mkdir(parents=True)
            if data is not None:
                (folder / filename).write_text(data, encoding='utf-8')
            (folder / 'pages.json').write_text('[]', encoding='utf-8')
            record = command(script, [folder], folder)
            record.update(id=folder.name, surface='metadata rejection',
                          stage='outside extraction waterfall', expected='nonzero exit, useful error, no model')
            ledger.append(record)
            save()
    print(f'Ledger: {base / "ledger.json"}')


if __name__ == '__main__':
    main()
