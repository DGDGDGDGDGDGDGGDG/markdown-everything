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
import pdfengine
import picture_text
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


def check_turned_pages(folder):
    """Pages with a rotation setting, showing their text upright or sideways: boxes and pictures match the page shown."""
    for rotation in (0, 90, 180, 270):
        for written in (0, 90):
            document = pymupdf.open()
            page = document.new_page(width=600, height=800)
            for i in range(8):
                at = (72, 100 + 30 * i) if not written else (100 + 30 * i, 700)
                page.insert_text(at, f'Turned page line number {i} about the river survey', rotate=written)
            page.set_rotation(rotation)
            name = f'turned-{rotation}-{written}'
            document.save(folder / f'{name}.pdf')
            shown = document[0]
            record = pdf_pipeline.extract_pdf(folder / f'{name}.pdf', folder / name, page_images='all')[0]
            assert record['page_size'] == [shown.rect.width, shown.rect.height], name
            picture = Image.open(folder / name / 'page-1.png').convert('L')
            assert picture.size == tuple(round(v * 1.5) for v in record['page_size']), (name, picture.size)
            found = [line for line in record['lines'] if 'line number' in line['text']]
            assert len(found) == 8, (name, record['lines'])
            for line in found:
                i = int(line['text'].split('number ')[1].split()[0])
                word = [w for w in shown.get_text('words') if w[4] == str(i)][0]
                middle = pymupdf.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2) * shown.rotation_matrix
                box = pymupdf.Rect(line['bbox'])
                assert box.contains(middle) and min(box.width, box.height) < 30, (name, line, middle)
                ink = picture.crop(tuple(round(v * 1.5) for v in box)).getextrema()
                assert ink[0] < 128, (name, 'no ink where the box is', line)


def check_charts_give_no_arrows(folder):
    """Plot frames, legends, bars, plotted lines and point markers must not be read as a diagram."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    arrow = lambda a, b: (page.draw_line(a, b), page.draw_polyline(
        [b, (b[0] - 8, b[1] - 4), (b[0] - 8, b[1] + 4), b], fill=(0, 0, 0)))
    # a legend box with sample strokes, and a plot frame holding a curve, joined by a pointed axis line
    page.draw_rect((60, 100, 160, 160))
    page.draw_line((70, 120), (90, 120))
    page.insert_text((95, 124), 'Baseline')
    page.draw_rect((250, 80, 450, 200))
    page.draw_polyline([(260, 190), (300, 150), (350, 130), (440, 90)])
    page.insert_text((300, 180), 'Test loss')
    arrow((160, 140), (250, 140))
    # two bars with their values, and two named boxes joined by a plotted run of segments
    for x, value in ((60, '41.5'), (200, '17.0')):
        page.draw_rect((x, 300, x + 80, 360), color=(0, 0, 0), fill=(.6, .6, .9))
        page.insert_text((x + 25, 320), value)
    arrow((140, 330), (200, 330))
    for x, name in ((60, 'Alpha'), (400, 'Omega')):
        page.draw_rect((x, 450, x + 100, 490))
        page.insert_text((x + 30, 475), name)
    page.draw_polyline([(160, 470), (250, 455), (320, 480), (400, 470)])
    page.draw_polyline([(400, 470), (392, 466), (392, 474), (400, 470)], fill=(0, 0, 0))
    # two named boxes joined by a line that ends in a square marker
    for x, name in ((60, 'North'), (400, 'South')):
        page.draw_rect((x, 550, x + 100, 590))
        page.insert_text((x + 30, 575), name)
    page.draw_line((160, 570), (400, 570))
    page.draw_rect((394, 567, 400, 573), fill=(0, 0, 0))
    document.save(folder / 'chart.pdf')
    with pdfengine.open(folder / 'chart.pdf') as opened:
        assert picture_text.arrows(opened[0]) == [], picture_text.arrows(opened[0])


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
        check_turned_pages(Path(name))
        check_charts_give_no_arrows(Path(name))
        check_slides(Path(name))
    check_no_wrong_box()
    print('line position checks passed')
