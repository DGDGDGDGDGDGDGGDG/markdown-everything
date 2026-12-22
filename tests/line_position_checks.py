"""Line boxes, table row boxes, picture text and diagram arrows. The OCR engine is a stand-in: no model runs."""
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pymupdf
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Inches

import office
import pdf_pipeline
import positions
from ocr_guard import OcrNotInstalled


class Stub:
    flipped = None

    def __call__(self, image, *args, **kwargs):
        return [([[10, 10], [110, 10], [110, 30], [10, 30]], 'WORDS IN PICTURE', .99)], None


def missing():
    raise OcrNotInstalled()


def picture():
    data = io.BytesIO()
    Image.new('RGB', (120, 60), (180, 180, 180)).save(data, 'PNG')
    return data.getvalue()


def near(box, wanted, slack=6):
    assert all(abs(a - b) <= slack for a, b in zip(box, wanted)), (box, wanted)


def pdf(folder, engine):
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((60, 60), 'Quarterly report of the river survey team')
    page.insert_text((60, 90), 'The team counted fish at four stations and recorded water temperature each day.')
    for y in (120, 140, 160, 180):
        page.draw_line((60, y), (420, y))
    for x in (60, 200, 300, 420):
        page.draw_line((x, 120), (x, 180))
    for r, row in enumerate([('Station', 'Fish', 'Temp'), ('North', '41', '12.5'), ('South', '17', '13.0')]):
        for c, value in enumerate(row):
            page.insert_text((66 + (0, 140, 240)[c], 134 + 20 * r), value)
    for x, name in ((60, 'Collect'), (250, 'Analyse'), (440, 'Publish')):
        page.draw_rect((x, 300, x + 100, 340))
        page.insert_text((x + 25, 325), name)
    for x in (160, 350):
        page.draw_line((x, 320), (x + 90, 320))
        page.draw_polyline([(x + 90, 320), (x + 82, 316), (x + 82, 324), (x + 90, 320)], fill=(0, 0, 0))
    page.insert_image((60, 400, 300, 520), stream=picture())
    document.save(folder / 'a.pdf')
    pdf_pipeline.load_engine = engine
    return pdf_pipeline.extract_pdf(folder / 'a.pdf', folder / engine.__name__)[0]


def check_pdf(folder):
    record = pdf(folder, missing)
    boxes = {line['text']: line['bbox'] for line in record['lines']}
    assert record['page_size'] == [600, 800]
    near(boxes['Quarterly report of the river survey team'], (60, 48, 255, 63))
    north = next(box for text, box in boxes.items() if text.startswith('| North'))
    near(north, (66, 142, 327, 157))
    near(record['table_row_boxes']['p1-t1'][2], (66, 162, 327, 177))
    assert [item['text'] for item in record['picture_text']] == ['Collect -> Analyse', 'Analyse -> Publish']
    assert 'picture_text_left_out' in record['flags']
    assert all(record['markdown'].split('\n')[line['line']] == line['text'] for line in record['lines'])

    record = pdf(folder, Stub)
    read = next(item for item in record['picture_text'] if item['kind'] == 'ocr')
    assert read['text'] == 'WORDS IN PICTURE' and read['bbox'] == [60, 400, 300, 520]
    assert 'picture_text_left_out' not in record['flags']
    near(next(l for l in record['lines'] if l['text'] == 'WORDS IN PICTURE')['bbox'], (65, 405, 115, 415))


def check_sideways(folder):
    for turn in (90, 270):
        document = pymupdf.open()
        page = document.new_page(width=600, height=800)
        for i in range(6):
            at = (100 + 30 * i, 700) if turn == 90 else (500 - 30 * i, 100)
            page.insert_text(at, f'Sideways line number {i} about the river survey results', rotate=turn)
        document.save(folder / f'{turn}.pdf')
        record = pdf_pipeline.extract_pdf(folder / f'{turn}.pdf', folder / f'turn-{turn}')[0]
        near(record['lines'][0]['bbox'], (88, 439, 103, 700) if turn == 90 else (497, 100, 512, 361))


def check_slides(folder):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = 'Survey plan'
    first = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(2), Inches(2), Inches(1))
    second = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(5), Inches(2), Inches(2), Inches(1))
    first.text, second.text = 'Collect', 'Analyse'
    link = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
    link.begin_connect(first, 3)
    link.end_connect(second, 1)
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
    for r, row in enumerate([('Station', 'Fish'), ('North', '41')]):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    slide.shapes.add_picture(io.BytesIO(picture()), Inches(6), Inches(4), Inches(2), Inches(1))
    slide.notes_slide.notes_text_frame.text = 'Say hello first'
    deck.save(folder / 'd.pptx')
    office._engine = Stub()
    record = office.slide_records(folder / 'd.pptx', folder, [])[0]
    lines = {line['text']: line for line in record['lines']}
    assert lines['Collect']['bbox'] == [72, 144, 216, 216] and lines['Collect']['precision'] == 'shape'
    assert lines['North | 41']['bbox'] == [72, 324, 360, 360] and lines['North | 41']['precision'] == 'row'
    assert record['table_row_boxes']['p1-t1'] == [[72, 288, 360, 324], [72, 324, 360, 360]]
    assert not any('hello' in text for text in lines)  # speaker notes are not on the slide
    kinds = {item['kind']: item for item in record['picture_text']}
    assert kinds['ocr']['text'] == 'WORDS IN PICTURE' and kinds['ocr']['bbox'] == [432, 288, 576, 360]
    assert kinds['diagram']['text'].startswith('line from "Collect" to "Analyse"')
    assert 'WORDS IN PICTURE' in record['markdown'] and 'line from "Collect"' in record['markdown']


def check_no_wrong_box():
    words = [(10, 10, 40, 20, 'alpha'), (50, 10, 80, 20, 'beta')]
    assert positions.locate('gamma delta epsilon', words) == []
    assert positions.locate('alpha beta', words)[0]['bbox'] == [10, 10, 80, 20]


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as name:
        check_pdf(Path(name))
        check_sideways(Path(name))
        check_slides(Path(name))
    check_no_wrong_box()
    print('line position checks passed')
