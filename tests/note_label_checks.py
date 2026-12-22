"""Speaker notes and other notes carry a fixed kind; tables carry an id."""
from pathlib import Path
import sys
import tempfile

from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import office  # noqa: E402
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
print('note and table label checks passed')
