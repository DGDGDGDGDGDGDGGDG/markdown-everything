"""Bookmarks become a contents list and a section name on each page; PowerPoint sections and titles do the same."""
from pathlib import Path
import json
import sys
import tempfile
import zipfile

import pymupdf
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import office  # noqa: E402
import pdf_pipeline  # noqa: E402
import pptx_reader  # noqa: E402


def convert(toc):
    folder = Path(tempfile.mkdtemp())
    doc = pymupdf.open()
    for n in range(1, 5):
        doc.new_page().insert_text((72, 90), f'Words of page {n}.')
    if toc:
        doc.set_toc(toc)
    doc.save(folder / 'in.pdf')
    records = pdf_pipeline.extract_pdf(folder / 'in.pdf', folder / 'out')
    report = json.loads((folder / 'out' / 'report.json').read_text(encoding='utf-8'))
    return records, report, (folder / 'out' / 'extracted.md').read_text(encoding='utf-8')


records, report, markdown = convert([[1, 'Methods', 2], [2, 'Données', 3], [1, 'Results', 4]])
assert [r['section'] for r in records] == [[], ['Methods'], ['Methods', 'Données'], ['Results']]
assert [p['section'] for p in report['pages']] == [r['section'] for r in records]
assert report['outline'][1] == {'level': 1, 'title': 'Données', 'page': 3}
assert markdown.startswith('## Contents\n\n- Methods (page 2)\n  - Données (page 3)\n- Results (page 4)\n\n## Page 1')

records, report, markdown = convert([])
assert all(r['section'] == [] for r in records) and report['outline'] == []
assert markdown.startswith('## Page 1') and '## Contents' not in markdown

folder = Path(tempfile.mkdtemp())
deck = Presentation()
for title in ('First title', 'Second title'):
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = title
deck.save(folder / 'plain.pptx')
ids = [item.get('id') for item in deck.slides._sldIdLst]
section = ('<p:extLst><p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}">'
           '<p14:sectionLst xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main">'
           '<p14:section name="Part A" id="{00000000-0000-0000-0000-000000000001}"><p14:sldIdLst>'
           f'<p14:sldId id="{ids[1]}"/></p14:sldIdLst></p14:section></p14:sectionLst></p:ext></p:extLst>')
with zipfile.ZipFile(folder / 'plain.pptx') as old, zipfile.ZipFile(folder / 'deck.pptx', 'w') as new:
    for name in old.namelist():
        data = old.read(name)
        if name == 'ppt/presentation.xml':
            data = data.replace(b'</p:presentation>', section.encode() + b'</p:presentation>')
        new.writestr(name, data)
with pptx_reader.Deck(folder / 'deck.pptx') as read:
    assert [s.section for s in read.slides] == ['', 'Part A']
slides = office.slide_records(folder / 'deck.pptx', folder, [])
assert [r['section'] for r in slides] == [['First title'], ['Part A', 'Second title']], slides
print('outline and section checks passed')
