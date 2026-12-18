"""Known cases: does each file get flagged when it should, and is the hidden text recovered?"""
import io
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import openpyxl
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import PatternFill
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import convert
import office

tmp = Path(tempfile.mkdtemp())
cases = []  # (file, should be flagged, strings that must appear in the text)


def png():
    image = Image.new('RGB', (200, 120), 'white')
    ImageDraw.Draw(image).rectangle((20, 20, 180, 100), outline='black', width=4)
    data = io.BytesIO()
    image.save(data, 'PNG')
    data.seek(0)
    return data


def case(name, flagged, *must):
    cases.append((tmp / name, flagged, must))
    return tmp / name


# ----- PowerPoint
def deck(name, flagged, build, *must):
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = 'Title'
    build(presentation, slide)
    presentation.save(case(name, flagged, *must))


def textbox(slide, text, x, y):
    slide.shapes.add_textbox(Inches(x), Inches(y), Inches(2), Inches(.4)).text_frame.text = text


def box(slide, x, y, kind=MSO_SHAPE.RECTANGLE):
    return slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(1.5), Inches(.6))


def hidden_and_notes(presentation, slide):
    slide.notes_slide.notes_text_frame.text = 'NOTE77'
    other = presentation.slides.add_slide(presentation.slide_layouts[5])
    other.shapes.title.text = 'HIDDEN88'
    other._element.set('show', '0')


def with_chart(presentation, slide):
    data = CategoryChartData()
    data.categories = ['CAT55']
    data.add_series('s', (5,))
    slide.shapes.add_chart(XL_CHART_TYPE.PIE, Inches(1), Inches(2), Inches(4), Inches(3), data)


def connected(presentation, slide):
    a, b = box(slide, 1, 2), box(slide, 5, 2)
    line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
    line.begin_connect(a, 3)
    line.end_connect(b, 1)


def table(presentation, slide):
    slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table.cell(1, 1).text = 'CELL22'


deck('p-plain.pptx', False, lambda p, s: textbox(s, 'BOX11', 1, 2), 'BOX11')
deck('p-hidden-notes.pptx', False, hidden_and_notes, 'NOTE77', 'HIDDEN88')
deck('p-one-box.pptx', False, lambda p, s: setattr(box(s, 1, 2), 'text', 'LABEL33'), 'LABEL33')
deck('p-table.pptx', False, table, 'CELL22')
deck('p-picture.pptx', True, lambda p, s: s.shapes.add_picture(png(), Inches(1), Inches(2)))
deck('p-chart.pptx', True, with_chart, 'CAT55')
deck('p-connector.pptx', True, connected)
deck('p-two-shapes.pptx', True, lambda p, s: (box(s, 1, 2), box(s, 4, 2)))
deck('p-one-arrow.pptx', True, lambda p, s: (textbox(s, 'Login', 1, 2), textbox(s, 'Home', 6, 2),
                                             box(s, 3.5, 2, MSO_SHAPE.RIGHT_ARROW)))
def line_outline(presentation, slide):
    shape = box(slide, 1, 2)
    shape._element.spPr.prstGeom.set('prst', 'line')
    textbox(slide, 'KEPT44', 4, 2)


deck('p-line-outline.pptx', True, line_outline, 'KEPT44')
deck('p-grid.pptx', True, lambda p, s: [textbox(s, t, x, y) for t, x, y in
                                        (('Urgent', 1, 2), ('Later', 5, 2), ('Drop', 1, 4), ('Delegate', 5, 4))])

def underline_and_break(presentation, slide):
    slide.shapes.title.text = 'FIRST\vSECOND'
    frame = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(.4)).text_frame
    paragraph = frame.paragraphs[0]
    for text, under in (('TAKE(', False), ('Key_ID', True), (', Grade)', False)):
        run = paragraph.add_run()
        run.text, run.font.underline = text, under


deck('p-underline.pptx', False, underline_and_break, 'TAKE(<u>Key_ID</u>, Grade)', 'FIRST\nSECOND')

# ----- Word
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
NS = (W + ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
      ' xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
      ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
      ' xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'
      ' xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"')
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.'


def p(text, props=''):
    return f'<w:p><w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def document(name, flagged, body, *must, extra=None):
    extra = extra or {}
    with zipfile.ZipFile(case(name, flagged, *must), 'w') as z:
        overrides = f'<Override PartName="/word/document.xml" ContentType="{TYPE}document.main+xml"/>'
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                   + overrides + '</Types>')
        relationships = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
        z.writestr('_rels/.rels', f'<Relationships {relationships}><Relationship Id="d" Type="{REL}officeDocument" '
                   'Target="word/document.xml"/></Relationships>')
        z.writestr('word/_rels/document.xml.rels', f'<Relationships {relationships}><Relationship Id="img" '
                   f'Type="{REL}image" Target="media/a.png"/></Relationships>')
        z.writestr('word/document.xml', f'<w:document {NS}><w:body>{body}</w:body></w:document>')
        for part, data in extra.items():
            z.writestr(part, data)


shape = ('<w:p><w:r><w:drawing><wp:inline><wp:extent cx="900000" cy="300000"/><wp:docPr id="{0}" name="s{0}"/>'
         '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
         '<wps:cNvSpPr/><wps:spPr><a:prstGeom prst="rightArrow"/></wps:spPr>{1}<wps:bodyPr/></wps:wsp></a:graphicData>'
         '</a:graphic></wp:inline></w:drawing></w:r></w:p>')
image = ('<w:p><w:r><w:drawing><wp:inline><wp:extent cx="900000" cy="600000"/><wp:docPr id="9" name="i"/><a:graphic>'
         '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr>'
         '<pic:cNvPr id="9" name="i"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="img"/></pic:blipFill>'
         '<pic:spPr/></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')

document('w-plain.docx', False, p('BODY11'), 'BODY11')
document('w-extras.docx', False, p('BODY11') + p('MARK22', '<w:highlight w:val="yellow"/>')
         + '<w:p><w:del><w:r><w:delText>GONE33</w:delText></w:r></w:del></w:p>', 'MARK22', 'GONE33',
         'highlighted yellow', extra={'word/header1.xml': f'<w:hdr {W}>{p("HEAD44")}</w:hdr>',
                                      'word/comments.xml': f'<w:comments {W}><w:comment w:id="0">{p("COMM55")}</w:comment></w:comments>'})
document('w-underline.docx', False, p('UNDER77', '<w:u w:val="single"/>'), '<u>UNDER77</u>')
document('w-textbox.docx', False, p('a') + shape.format(1, '<wps:txbx><w:txbxContent>' + p('INBOX66') + '</w:txbxContent></wps:txbx>'),
         'INBOX66')
document('w-picture.docx', True, p('a') + image, extra={'word/media/a.png': png().getvalue()})
document('w-shapes.docx', True, p('a') + shape.format(1, '') + shape.format(2, ''))
document('w-one-arrow.docx', True, p('Login') + shape.format(1, '') + p('Home'))


# ----- Spreadsheets
def recalculate(path):
    """Have LibreOffice save the file so formulas get saved results, as Excel would."""
    out = tmp / 'recalculated'
    subprocess.run([str(office.find_libreoffice()), f'-env:UserInstallation={(tmp / "profile").as_uri()}', '--headless',
                    '--convert-to', 'xlsx', '--outdir', str(out), str(path)], check=True, capture_output=True, timeout=300)
    (out / path.name).replace(path)


def book(name, flagged, build, *must, saved_results=False):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(['item', 'cost'])
    sheet.append(['ITEM11', 0.075])
    build(workbook, sheet)
    path = case(name, flagged, *must)
    workbook.save(path)
    if saved_results:
        recalculate(path)


def hidden_things(workbook, sheet):
    secret = workbook.create_sheet('Secret')
    secret['A1'] = 'HIDE22'
    secret.sheet_state = 'hidden'
    sheet['A3'] = 'ROW33'
    sheet.row_dimensions[3].hidden = True
    sheet['B2'].number_format = '0.0%'
    sheet['A2'].comment = Comment('NOTE44', 'x')
    sheet['A2'].fill = PatternFill('solid', fgColor='FFFF0000')


def bar_chart(workbook, sheet):
    chart = BarChart()
    chart.title = 'CHART66'
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=2), titles_from_data=True)
    sheet.add_chart(chart, 'D2')


book('s-plain.xlsx', False, lambda w, s: None, 'ITEM11')
book('s-hidden.xlsx', False, hidden_things, 'HIDE22', 'HIDDEN sheet', 'ROW33', 'NOTE44', '7.5%', 'fill FFFF0000')
book('s-formula.xlsx', False, lambda w, s: s.__setitem__('C2', '=B2*1000'), '75 {=B2*1000}', saved_results=True)
book('s-unsaved-formula.xlsx', True, lambda w, s: s.__setitem__('C2', '=B2*1000'), '=B2*1000')
book('s-chart.xlsx', True, bar_chart, 'CHART66')
book('s-conditional.xlsx', True, lambda w, s: s.conditional_formatting.add(
    'B2:B9', ColorScaleRule(start_type='min', start_color='FFFFFF', end_type='max', end_color='FF0000')))
book('s-picture.xlsx', True, lambda w, s: s.add_image(openpyxl.drawing.image.Image(png()), 'D2'))
case('s-plain.csv', False, 'CSV77').write_text('a;b\nCSV77;"two\nlines"\n', encoding='utf-8')

# ----- run
wrong = 0
for path, expected, must in cases:
    try:
        output, folder, flags = convert.convert_file(path)
        text = output.read_text(encoding='utf-8')
        absent = [s for s in must if s not in text]
        ok = bool(flags) == expected and not absent
        detail = f"flagged={bool(flags)} expected={expected}" + (f' missing={absent}' if absent else '')
    except Exception as exc:
        ok, detail = False, f'{type(exc).__name__}: {exc}'
    wrong += not ok
    print('pass' if ok else 'FAIL', path.name, detail)
print(f'{len(cases) - wrong}/{len(cases)} cases right')
sys.exit(1 if wrong else 0)
