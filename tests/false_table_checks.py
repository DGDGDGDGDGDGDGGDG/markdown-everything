"""Inline highlighted prose must stay sentences, while real grids stay tables."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf

repo = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=600)
    page.insert_text((50, 50), 'Finding classes from sentences', fontsize=20)
    for y, subject, verb, target in ((120, 'Student', 'submits an', 'Assignment'),
                                      (170, 'Clerk', 'creates an', 'Order'),
                                      (220, 'Order', 'contains many', 'Items')):
        page.draw_rect((68, y-17, 133, y+5), fill=(.9, .9, .9), color=None)
        page.draw_rect((220, y-17, 310, y+5), fill=(.9, .9, .9), color=None)
        page.insert_text((50, y), 'A')
        page.insert_text((72, y), subject)
        page.insert_text((140, y), verb)
        page.insert_text((225, y), target)
        page.insert_text((225 + pymupdf.get_text_length(target) + 8, y), 'for a Course.')
    assert structure.highlighted_prose(page)
    tables, _ = structure.checked_tables(page)
    assert not tables
    doc.save(root / 'prose.pdf')
    subprocess.run([sys.executable, str(repo/'pdf_pipeline.py'), str(root/'prose.pdf'), str(root/'out')],
                   check=True, capture_output=True)
    record = json.loads((root/'out/pages.json').read_text())[0]
    for sentence in ('A Student submits an Assignment for a Course.',
                     'A Clerk creates an Order for a Course.',
                     'A Order contains many Items for a Course.'):
        assert sentence in record['text'], record['text']
        assert sentence in record['markdown'], record['markdown']
    assert not record['tables']
    assert not any(line.strip().startswith('|') for line in record['markdown'].splitlines())

    page = doc.new_page()
    for r, row in enumerate((('Field', 'Value'), ('Name', 'Order'), ('Actor', 'Buyer'))):
        for c, text in enumerate(row):
            box = pymupdf.Rect(50+c*150, 50+r*35, 200+c*150, 85+r*35)
            page.draw_rect(box, fill=(.9, .9, .9))
            page.insert_text((box.x0+6, box.y0+22), text)
    assert not structure.highlighted_prose(page)
    tables, _ = structure.checked_tables(page)
    assert len(tables) == 1 and tables[0]['rows'] == [['Name', 'Order'], ['Actor', 'Buyer']]
print('pass highlighted sentences and genuine shaded table')
