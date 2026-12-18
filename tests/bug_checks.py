"""Checks for page boundaries, page ranges and the converter's exit status."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

repo = Path(__file__).resolve().parent.parent


def run(script, *args):
    return subprocess.run([sys.executable, str(repo / script), *map(str, args)], capture_output=True, text=True, errors='replace')


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), '## Page 2')
    doc[0].insert_text((72, 100), 'Still page one')
    page = doc.new_page()
    page.insert_text((72, 72), 'Flagged second page')
    page.draw_rect(pymupdf.Rect(72, 100, 300, 200))
    doc.save(tmp / 'two.pdf')
    assert run('pdf_pipeline.py', tmp / 'two.pdf', tmp / 'out').returncode == 0
    flags = [bool(p['reasons']) for p in json.loads((tmp / 'out/report.json').read_text(encoding='utf-8'))['pages']]
    shown = run('pages.py', tmp / 'out').stdout
    results = {
        'page one keeps text after a fake heading': flags == [False, True] and 'Still page one' in shown,
        'flagged page text is not shown': 'Flagged second page' not in shown,
        'backwards range is refused': run('pages.py', tmp / 'out', '2-1').returncode != 0,
        'range past the end is refused': run('pages.py', tmp / 'out', '9').returncode != 0,
        'valid range works': run('pages.py', tmp / 'out', '1').returncode == 0,
        'failed conversion exits nonzero': run('convert.py', tmp / 'missing.pdf').returncode != 0,
    }
for name, ok in results.items():
    print('pass' if ok else 'FAIL', name)
sys.exit(0 if all(results.values()) else 1)
