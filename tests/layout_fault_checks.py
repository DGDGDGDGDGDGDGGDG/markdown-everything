"""A fraction inside a line stays in its line, side-by-side panels are read one at a time, formula letters in
mathematical italic are written plain, and a panel's labels are not listed twice.
Pages are constructed here; none is a held-out page."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import structure  # noqa: E402
import textlayer  # noqa: E402
from pdf_pipeline import extract_pdf  # noqa: E402

with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)

    def converted(name, document):
        document.save(folder / f'{name}.pdf')
        (folder / name).mkdir()
        extract_pdf(folder / f'{name}.pdf', folder / name)
        return (folder / name / 'extracted.md').read_text(encoding='utf-8')

    # 1. A stacked fraction in a sentence: written where it stands, and the lines keep their order.
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((50, 80), 'A worked example comes first.', fontsize=12)
    page.insert_text((50, 120), 'We have z =', fontsize=12)
    page.insert_text((132, 112), '497 - 500', fontsize=12)
    page.draw_line((130, 116), (186, 116))
    page.insert_text((152, 129), '12', fontsize=12)
    page.insert_text((190, 120), 'for this sample.', fontsize=12)
    page.insert_text((50, 160), 'The answer follows from it.', fontsize=12)
    text = converted('fraction', document)
    assert 'We have z = (497 - 500)/(12) for this sample.' in text, text
    assert text.index('worked example') < text.index('We have') < text.index('answer follows'), text

    # 2. Underlined words with words under them are not a fraction: the rule is not level with any word beside it.
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((50, 100), 'Please read', fontsize=12)
    page.insert_text((125, 100), 'the terms', fontsize=12)
    page.draw_line((125, 102), (178, 102))
    page.insert_text((125, 116), 'below', fontsize=12)
    assert structure.inline_fractions(document[0]) == []

    # 3. Three screens of a wireframe, drawn row by row, are read one screen after another.
    screens = [['Login', 'Student number', 'Password', 'Sign in'], ['Home', 'Search rooms', 'My bookings', 'Log out'],
               ['Booking', 'Date chosen', 'Time chosen', 'Confirm']]
    document = pymupdf.open()
    page = document.new_page(width=720, height=420)
    page.insert_text((40, 30), 'Booking app wireframe', fontsize=16)
    for k in range(3):
        page.draw_rect(pymupdf.Rect(40 + k * 150, 60, 160 + k * 150, 330))
    for row in range(4):
        for k in range(3):
            page.insert_text((50 + k * 150, 90 + row * 50), screens[k][row], fontsize=11)
    page.insert_text((152, 193), 'on success', fontsize=8)
    text = converted('panels', document)
    for screen in screens:
        assert '\n'.join(screen) in text, text
    assert 'Between Login and Home: on success' in text, text
    assert text.count('Student number') == 1, text

# 4. Italic formula letters are plain; bold and double-struck letters keep their meaning.
assert textlayer.plain_italics('\U0001d465 + \u210e = \U0001d707, \U0001d431 \u211d') == 'x + h = \u03bc, \U0001d431 \u211d'
print('layout fault checks passed')
