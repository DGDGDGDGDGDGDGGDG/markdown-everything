"""Checks for pages.json: reading order, clean text, tables, flags, and Word/PowerPoint output."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.util import Inches

repo = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp())


def run(script, source, out):
    subprocess.run([sys.executable, str(repo / script), str(source), str(out)], check=True, capture_output=True)
    return json.loads((out / 'pages.json').read_text(encoding='utf-8'))


doc = pymupdf.open()
page = doc.new_page(width=800, height=600)
page.insert_text((40, 40), 'Prioritising requirements for the release', fontsize=20)
for x, name in zip((40, 230, 420, 610), ('Must', 'Should', 'Could', 'Wont')):
    page.insert_text((x, 100), name)
    page.insert_text((x, 130), f'{name.lower()}first line')
    page.insert_text((x, 146), f'{name.lower()}second line')
page = doc.new_page()
for r, row in enumerate((('State', 'Action'), ('HighTemp', 'Alert'), ('Normal', 'Log'))):
    for c, cell in enumerate(row):
        rect = pymupdf.Rect(72 + c * 150, 72 + r * 30, 222 + c * 150, 102 + r * 30)
        page.draw_rect(rect)
        page.insert_text((rect.x0 + 6, rect.y0 + 20), cell)
page = doc.new_page()
page.insert_text((72, 72), 'Plain words with a ', fontsize=12)
page.insert_text((180, 72), 'redword', fontsize=12, color=(1, 0, 0))
doc.save(tmp / 'a.pdf')
pdf = run('pdf_pipeline.py', tmp / 'a.pdf', tmp / 'a')

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = 'SlideTitle'
table = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
for (r, c), value in zip(((0, 0), (0, 1), (1, 0), (1, 1)), ('H1', 'H2', 'V1', 'V2')):
    table.cell(r, c).text = value
slide.notes_slide.notes_text_frame.text = 'SpokenNote'
deck.save(tmp / 'd.pptx')
slides = run('office.py', tmp / 'd.pptx', tmp / 'd')

order = pdf[0]['text']
positions = [order.find(w) for w in ('Prioritising', 'Must', 'mustsecond', 'Should', 'shouldsecond', 'Could', 'Wont', 'wontsecond')]
checks = {
    'four columns read one at a time': positions == sorted(positions) and -1 not in positions and 'order' in pdf[0]['flags'],
    'table header and rows': pdf[1]['tables'] == [{'id': 'p2-t1', 'header': ['State', 'Action'], 'rows': [['HighTemp', 'Alert'], ['Normal', 'Log']]}],
    'table flag code': 'table' in pdf[1]['flags'],
    'colour note kept out of text': 'colour' not in pdf[2]['text'] and any('redword' in n for n in pdf[2]['notes']),
    'markdown field matches extracted.md': all(p['markdown'].strip() in (tmp / 'a/extracted.md').read_text(encoding='utf-8') for p in pdf),
    'slide record': slides[0]['tables'] == [{'id': 'p1-t1', 'header': ['H1', 'H2'], 'rows': [['V1', 'V2']]}] and 'SlideTitle' in slides[0]['text']
                    and 'SpokenNote' not in slides[0]['text'] and 'speaker notes: SpokenNote' in slides[0]['notes'],
    'slide PDF copy': (tmp / 'd/d.pdf').exists(),
}


def grid(page):
    for r, row in enumerate((('Field', 'Value'), ('Name', 'Order'), ('Actor', 'Buyer'))):
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(72 + c * 180, 72 + r * 60, 252 + c * 180, 132 + r * 60)
            page.draw_rect(rect, color=(.5, .5, .5), fill=(1, 1, 1))
            page.insert_text((rect.x0 + 6, rect.y0 + 20), cell)


doc = pymupdf.open()
page = doc.new_page(width=800, height=600)
page.insert_text((40, 176), 'Footer words that run right across the slide and past the table edges, all of it')
grid(page)
page.draw_oval(pymupdf.Rect(340, 80, 600, 130), fill=(.4, .4, .4))
page.insert_text((400, 122), 'Popup', color=(1, 1, 1))
page.draw_oval(pymupdf.Rect(70, 195, 280, 215), color=None, fill=(.5, .5, .6), fill_opacity=.1)  # faint highlight
page.insert_text((40, 250), 'Second footer that runs across the whole width of this slide, well past the table on both sides')
page = doc.new_page()
page.set_rotation(90)  # written so that it looks upright on screen, like a landscape sheet
for text, top in (('Heading first', 72), ('Body second', 300)):
    page.insert_text(pymupdf.Point(72, top) * page.derotation_matrix, text, rotate=90)
page = doc.new_page(width=800, height=600)
for side, label in ((40, 'z'), (480, 'k')):
    for r in range(8):
        for c, value in enumerate((f'{label}{r}', '.1', '.2', '.3', '.4')):
            page.insert_text((side + c * 45, 80 + r * 20), value if c else str(r))
doc.save(tmp / 'b.pdf')
hard = run('pdf_pipeline.py', tmp / 'b.pdf', tmp / 'b')


def numbered(word, out):
    deck = Presentation()
    for i, title in enumerate((word, 'SECOND', 'THIRD')):
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = title
        if i == 1:
            slide._element.set('show', '0')
    group = slide.shapes.add_group_shape()
    for text, top in (('GroupTop', 2), ('GroupBottom', 4)):
        group.shapes.add_textbox(Inches(1), Inches(top), Inches(3), Inches(1)).text_frame.text = text
    xfrm = group._element.grpSpPr.xfrm  # members keep coordinates that are flipped against the slide
    xfrm.find('{http://schemas.openxmlformats.org/drawingml/2006/main}chOff').set('y', str(Inches(2)))
    slide.shapes.add_textbox(Inches(1), Inches(3), Inches(3), Inches(.5)).text_frame.text = 'Between'
    xfrm.find('{http://schemas.openxmlformats.org/drawingml/2006/main}off').set('y', str(Inches(3.6)))
    deck.save(tmp / 'n.pptx')
    return run('office.py', tmp / 'n.pptx', out)


numbered('OLDVALUE', tmp / 'n')
again = numbered('NEWVALUE', tmp / 'n')
copy = pymupdf.open(tmp / 'n/n.pdf')
moved = again[2]['text']
checks.update({
    'pop-up words kept out of cells': hard[0]['tables'] == [{'id': 'p1-t1', 'header': ['Field', 'Value'], 'rows': [['Name', 'Order'], ['Actor', 'Buyer']]}]
                                      and 'Popup' in hard[0]['text'] and 'Footer words' in hard[0]['text'],
    'rotated page reads top down': 0 <= hard[1]['text'].find('Heading') < hard[1]['text'].find('Body'),
    'side by side figure tables stay apart': '0 .1 .2 .3 .4\n1 .1' in hard[2]['text'],
    'PDF copy is remade': 'NEWVALUE' in copy[0].get_text(),
    'hidden slide keeps its page': len(copy) == 3 and 'THIRD' in copy[2].get_text(),
    'grouped shapes placed on the slide': 0 <= moved.find('Between') < moved.find('GroupTop') < moved.find('GroupBottom'),
})
for name, ok in checks.items():
    print('pass' if ok else 'FAIL', name)
if not all(checks.values()):
    print(json.dumps([{k: p[k] for k in ('text', 'tables', 'flags', 'notes')} for p in pdf + slides + hard + again], indent=1))
sys.exit(0 if all(checks.values()) else 1)
