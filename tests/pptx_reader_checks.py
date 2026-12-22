"""Known-answer checks for the project's own PowerPoint reader (pptx_reader).

Fixture decks are built with python-pptx (a test-only tool) and small XML edits.
"""
import io
import sys
import tempfile
import zipfile
from pathlib import Path

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import office
import pptx_reader

tmp = Path(tempfile.mkdtemp())
failures = []
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'


def check(condition, message, shown=''):
    print(('pass ' if condition else 'FAIL ') + message)
    if not condition:
        failures.append(message)
        print('    ' + shown.replace('\n', '\n    '))


def convert(deck, name):
    path = tmp / name
    deck.save(path)
    flags = []
    return pptx_reader.to_markdown(path, flags), flags, path


def png():
    data = io.BytesIO()
    Image.new('RGB', (120, 80), 'white').save(data, 'PNG')
    data.seek(0)
    return data


def numbered(paragraph, scheme='arabicPeriod'):
    pPr = paragraph._p.get_or_add_pPr()
    etree.SubElement(pPr, f'{{{A_NS}}}buAutoNum').set('type', scheme)


# ----- Title and body placeholders, bullet levels, numbering, links, notes, reading order
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[1])  # title and content, placeholders without own places
slide.shapes.title.text = 'Plan for TITLE11'
body = slide.placeholders[1].text_frame
body.text = 'Top point'
for text, level in (('Sub point', 1), ('Deeper point', 2), ('Back to top', 0)):
    paragraph = body.add_paragraph()
    paragraph.text, paragraph.level = text, level
run = body.add_paragraph().add_run()
run.text = 'the site'
run.hyperlink.address = 'https://example.com/a b'
slide.shapes.add_textbox(Inches(1), Inches(0.05), Inches(4), Inches(.3)).text_frame.text = 'ABOVE the title'
slide.shapes.add_textbox(Inches(1), Inches(7), Inches(4), Inches(.3)).text_frame.text = 'FOOTNOTE text\vsecond line'
slide.notes_slide.notes_text_frame.text = 'Say NOTE22 first\nthen the rest'

slide = deck.slides.add_slide(deck.slide_layouts[1])
slide.shapes.title.text = 'Steps'
body = slide.placeholders[1].text_frame
body.text = 'Open'
numbered(body.paragraphs[0])
for text, level, scheme in (('Choose', 0, 'arabicPeriod'), ('Option a', 1, 'alphaLcParenR'),
                            ('Option b', 1, 'alphaLcParenR'), ('Save', 0, 'arabicPeriod')):
    paragraph = body.add_paragraph()
    paragraph.text, paragraph.level = text, level
    numbered(paragraph, scheme)
none = body.add_paragraph()
none.text = 'Plain closing line'
etree.SubElement(none._p.get_or_add_pPr(), f'{{{A_NS}}}buNone')

hidden = deck.slides.add_slide(deck.slide_layouts[5])
hidden.shapes.title.text = 'HIDDEN33 backup'
hidden._element.set('show', '0')

md, flags, path = convert(deck, 'text.pptx')
check(md.startswith('<!-- Slide number: 1 -->\nABOVE the title\n# Plan for TITLE11\n'),
      'slide marker, then shapes top to bottom; placeholders take their place from the layout', md)
check('- Top point\n    - Sub point\n        - Deeper point\n- Back to top\n' in md,
      'body placeholder paragraphs are bullets at their outline levels', md)
check('- [the site](https://example.com/a%20b)' in md, 'a link keeps its address', md)
check('FOOTNOTE text\nsecond line\n\n### Speaker notes:\nSay NOTE22 first\nthen the rest' in md,
      'line break kept; speaker notes follow the slide', md)
check('1. Open\n2. Choose\n    a) Option a\n    b) Option b\n3. Save\nPlain closing line' in md,
      'numbered paragraphs count per level; buNone stops a bullet', md)
check('<!-- Slide number: 3 -->\n# HIDDEN33 backup' in md, 'hidden slide is kept in its place', md)
check(flags == [], 'nothing here is flagged by the reader', str(flags))
missing = office.missing_text(path, md)
check(missing == [], 'missing-text check finds nothing left out', str(missing))

# ----- Text boxes are not bullets; Markdown is not escaped in plain text (as before)
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text_frame.text = 'Box one\n\nBox *three*'
md, _, _ = convert(deck, 'boxes.pptx')
check(md == '<!-- Slide number: 1 -->\nBox one\n\nBox *three*', 'text box paragraphs and empty lines kept', md)

# ----- Bullets that start below the top level stay siblings
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
frame = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text_frame
frame.text = 'Heading line'
for text in ('Second level one', 'Second level two'):
    paragraph = frame.add_paragraph()
    paragraph.text, paragraph.level = text, 1
    etree.SubElement(paragraph._p.get_or_add_pPr(), f'{{{A_NS}}}buChar').set('char', '\u2022')
md, _, _ = convert(deck, 'siblings.pptx')
check(md.endswith('Heading line\n- Second level one\n- Second level two'), 'explicit bullets on a text box; siblings stay level', md)

# ----- Tables: escaping, cell paragraphs, merged cells, a table placed in a content placeholder
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = 'Table'
table = slide.shapes.add_table(3, 3, Inches(1), Inches(2), Inches(6), Inches(2)).table
values = [['Key_ID', '*x*', 'a|b'], ['two\nlines', 'Wide', ''], ['Tall', '', 'z']]
for r, row in enumerate(values):
    for c, text in enumerate(row):
        table.cell(r, c).text = text
table.cell(1, 1).merge(table.cell(1, 2))
table.cell(2, 0)._tc.set('rowSpan', '1')
md, flags, path = convert(deck, 'table.pptx')
check('| Key\\_ID | \\*x\\* | a\\|b |\n| --- | --- | --- |\n| two<br>lines | Wide |  |\n| Tall |  | z |' in md,
      'table cells escaped, paragraphs joined by <br>, covered cell blank', md)
check([f['reason'] for f in flags] == ['merged table cells: covered positions are blank; check the table layout'],
      'merged cells are flagged', str(flags))
check(office.missing_text(path, md) == [], 'table text counts as present', md)

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[1])
slide.shapes.title.text = 'Placeholder table'
frame = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1))
frame.table.cell(0, 0).text, frame.table.cell(1, 1).text = 'PH44', 'CELL55'
nv = frame._element.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}nvPr')
etree.SubElement(nv, '{http://schemas.openxmlformats.org/presentationml/2006/main}ph').set('idx', '1')
slide.shapes._spTree.remove(slide.placeholders[1]._element)
md, _, _ = convert(deck, 'placeholder-table.pptx')
check('| PH44 |  |\n| --- | --- |\n|  | CELL55 |' in md, 'a table in a content placeholder is written', md)

# ----- Groups keep their members together, in their own order
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
slide.shapes.add_textbox(Inches(1), Inches(4), Inches(3), Inches(.5)).text_frame.text = 'After group'
group = slide.shapes.add_group_shape()
group.shapes.add_textbox(Inches(5), Inches(2), Inches(2), Inches(.5)).text_frame.text = 'Group second'
group.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(.5)).text_frame.text = 'Group first'
slide.shapes.add_textbox(Inches(1), Inches(.2), Inches(3), Inches(.5)).text_frame.text = 'Before group'
md, _, _ = convert(deck, 'group.pptx')
check(md == '<!-- Slide number: 1 -->\nBefore group\nGroup first\nGroup second\nAfter group',
      'grouped shapes are read as a unit, top to bottom', md)

# ----- Charts: categories, several series, gaps, titles, multi-level categories, XY data
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[5])
slide.shapes.title.text = 'Charts'
data = CategoryChartData()
data.categories = ['North', 'South', 'East']
data.add_series('Sales', (10, 12.5, None))
data.add_series('Costs', (7, 8, 9))
chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1.5), Inches(4), Inches(3), data).chart
chart.has_title = True
chart.chart_title.text_frame.text = 'Results 2026'
chart.value_axis.has_title = True
chart.value_axis.axis_title.text_frame.text = 'EUR'
xy = XyChartData()
series = xy.add_series('Trial')
series.add_data_point(1, 2.5)
series.add_data_point(3, 4)
slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, Inches(5), Inches(1.5), Inches(4), Inches(3), xy)
data = CategoryChartData()
europe = data.add_category('Europe')
europe.add_sub_category('France')
europe.add_sub_category('Spain')
asia = data.add_category('Asia')
asia.add_sub_category('Japan')
data.add_series('Units', (1, 2, 3))
slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(1), Inches(5), Inches(4), Inches(2), data)
slide.shapes.add_textbox(Inches(1), Inches(7.2), Inches(4), Inches(.3)).text_frame.text = 'After charts'
md, flags, _ = convert(deck, 'charts.pptx')
check('### Chart: Results 2026\n\n| Category | Sales | Costs |\n|---|---|---|\n| North | 10.0 | 7.0 |\n'
      '| South | 12.5 | 8.0 |\n| East |  | 9.0 |\n\nAxis titles: EUR' in md,
      'chart title, series, values, a gap and the axis title', md)
check('| Series | X | Y |\n|---|---|---|\n| Trial | 1.0 | 2.5 |\n| Trial | 3.0 | 4.0 |' in md,
      'XY chart keeps its X values', md)
check('| Europe / France | 1.0 |' in md and '| Asia / Japan | 3.0 |' in md, 'multi-level category labels', md)
check('|\nAfter charts' in md, 'text after a chart starts on its own line', md)

# ----- Pictures: alternative text, else the shape name
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
picture = slide.shapes.add_picture(png(), Inches(1), Inches(1))
picture._element.nvPicPr.cNvPr.set('descr', 'Lab [photo]\nof bench')
slide.shapes.add_picture(png(), Inches(1), Inches(4))._element.nvPicPr.cNvPr.set('descr', '')
md, _, _ = convert(deck, 'pictures.pptx')
check('![Lab photo of bench](Picture1.jpg)' in md and '![Picture 2](Picture2.jpg)' in md,
      'pictures keep alternative text or name', md)

# ----- An equation kept for new and old readers is read once, as LaTeX
deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
box.text_frame.text = 'placeholder'
deck.save(tmp / 'math-base.pptx')
with zipfile.ZipFile(tmp / 'math-base.pptx') as src, zipfile.ZipFile(tmp / 'math.pptx', 'w') as out:
    for entry in src.infolist():
        data = src.read(entry)
        if entry.filename == 'ppt/slides/slide1.xml':
            text = data.decode('utf-8')
            start, end = text.index('<p:sp>'), text.index('</p:sp>') + len('</p:sp>')
            shape = text[start:end]
            math = ('<a14:m xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main">'
                    '<m:oMathPara xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:oMath>'
                    '<m:sSup><m:e><m:r><m:t>E</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup>'
                    '</m:oMath></m:oMathPara></a14:m>')
            choice = shape.replace('<a:r><a:t>placeholder</a:t></a:r>', math)
            fallback = shape.replace('placeholder', 'OLD READER COPY')
            text = text[:start] + ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
                                   f'<mc:Choice Requires="a14">{choice}</mc:Choice><mc:Fallback>{fallback}</mc:Fallback>'
                                   '</mc:AlternateContent>') + text[end:]
            data = text.encode('utf-8')
        out.writestr(entry, data)
flags = []
md = pptx_reader.to_markdown(tmp / 'math.pptx', flags)
check('$$E^{2}$$' in md and 'OLD READER COPY' not in md, 'equation read once from the newer copy', md)
check(office.missing_text(tmp / 'math.pptx', md) == [], 'equation counts as present', md)

# ----- Shape kinds and positions used by the extra checks and page records
with pptx_reader.Deck(tmp / 'group.pptx') as opened:
    shapes = list(opened.slides[0].walk())
    kinds = [s.kind for s in shapes]
    check(kinds.count('group') == 1 and kinds.count('textbox') == 4, 'shape kinds read', str(kinds))
with pptx_reader.Deck(tmp / 'text.pptx') as opened:
    title = opened.slides[0].title
    check(title is not None and title.xfrm()[1] is None and title.position()[1] is not None,
          'a placeholder without its own place takes the layout place', str(title and title.position()))

# ----- A missing slide part is reported, not silently skipped
with zipfile.ZipFile(tmp / 'boxes.pptx') as src, zipfile.ZipFile(tmp / 'broken.pptx', 'w') as out:
    for entry in src.infolist():
        if entry.filename != 'ppt/slides/slide1.xml':
            out.writestr(entry, src.read(entry))
flags = []
md = pptx_reader.to_markdown(tmp / 'broken.pptx', flags)
check(any('could not be found' in f['reason'] for f in flags), 'missing slide part is flagged', str(flags))

# ----- Unusual but valid packages
def rewritten(source, name, changes):
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(tmp / name, 'w') as out:
        for entry in src.infolist():
            data = src.read(entry)
            for old, new in changes.get(entry.filename, []):
                assert old in data, old
                data = data.replace(old, new)
            out.writestr(entry, data)
    flags = []
    return pptx_reader.to_markdown(tmp / name, flags), flags


for name, target in (('dots.pptx', b'/ppt/slides/../slides/slide1.xml'), ('case.pptx', b'slides/Slide1.xml')):
    md, flags = rewritten(tmp / 'boxes.pptx', name,
                          {'ppt/_rels/presentation.xml.rels': [(b'slides/slide1.xml', target)]})
    check(not any('could not be found' in f['reason'] for f in flags), 'slide target resolved: ' + name, str(flags))

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
table = slide.shapes.add_table(1, 2, Inches(1), Inches(1), Inches(4), Inches(1)).table
run = table.cell(0, 0).text_frame.paragraphs[0].add_run()
run.text = 'LINK'
run.hyperlink.address = 'https://example.com/?a=1|2'
table.cell(0, 1).text = 'CELL'
md, _, _ = convert(deck, 'pipe.pptx')
check('| [LINK](https://example.com/?a=1%7C2) | CELL |' in md, 'a link with a bar stays in its cell', md)

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
data = CategoryChartData()
data.categories = ['A', 'B']
data.add_series('BARS', (1, 2))
frame = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(6), Inches(4), data)
C_NS = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
scatter = etree.fromstring(
    f'<c:scatterChart xmlns:c="{C_NS}"><c:ser><c:order val="1"/><c:tx><c:v>SCATSER</c:v></c:tx>'
    '<c:yVal><c:numLit><c:ptCount val="2"/><c:pt idx="0"><c:v>77</c:v></c:pt>'
    '<c:pt idx="1"><c:v>88</c:v></c:pt></c:numLit></c:yVal></c:ser></c:scatterChart>')
next(frame.chart._chartSpace.iter(f'{{{C_NS}}}barChart')).addnext(scatter)
md, _, _ = convert(deck, 'combo.pptx')
check(all(word in md for word in ('BARS', 'SCATSER', '77.0', '88.0')), 'a combined chart keeps both plots', md)

print(f'{len(failures)} failed' if failures else 'all PowerPoint reader checks passed')
sys.exit(1 if failures else 0)
