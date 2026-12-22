"""Speaker notes and other notes carry a fixed kind; tables carry an id."""
from pathlib import Path
import json
import sys
import tempfile

import pymupdf
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import office  # noqa: E402
import pdf_pipeline  # noqa: E402
import pptx_reader  # noqa: E402

folder = Path(tempfile.mkdtemp())
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = 'Title'
slide.notes_slide.notes_text_frame.text = 'Say this aloud'
for row in (1, 4):
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(row), Inches(4), Inches(1)).table
    for r in range(2):
        for c in range(2):
            table.cell(r, c).text = f'{row}{r}{c}'
deck.save(folder / 'deck.pptx')
record = office.slide_records(folder / 'deck.pptx', folder, [])[0]
assert {'kind': 'speaker_notes', 'text': 'Say this aloud'} in record['note_items'], record['note_items']
assert len(record['note_items']) == len(record['notes'])
assert [t['id'] for t in record['tables']] == ['p1-t1', 'p1-t2']
assert '### Speaker notes:\nSay this aloud' in pptx_reader.to_markdown(folder / 'deck.pptx', [])
doc = pymupdf.open()
page = doc.new_page()
page.insert_text((72, 90), 'A page with a link and a comment.')
page.insert_link({'kind': pymupdf.LINK_URI, 'from': pymupdf.Rect(72, 80, 200, 95), 'uri': 'https://example.com/a'})
page.add_text_annot((300, 100), 'Check this\nfigure')
doc.save(folder / 'in.pdf')
pdf_pipeline.extract_pdf(folder / 'in.pdf', folder / 'out')[0]
record = json.loads((folder / 'out' / 'pages.json').read_text(encoding='utf-8'))[0]
assert {'kind': 'link', 'text': 'https://example.com/a'} in record['note_items'], record['note_items']
assert {'kind': 'comment', 'text': 'Check this\nfigure'} in [
    {**i, 'text': i['text'].replace('\r', '\n')} for i in record['note_items']], record['note_items']
print('note and table label checks passed')
