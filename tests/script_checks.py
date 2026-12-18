"""Word and PowerPoint subscripts and superscripts must reach the Markdown."""
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import office

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def run(text, position=None, style=None):
    props = f'<w:rStyle w:val="{style}"/>' if style else ''
    props += f'<w:vertAlign w:val="{position}"/>' if position else ''
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def paragraph(*parts):
    return '<w:p>' + ''.join(parts) + '</w:p>'


def make(folder, body, styles='', header=''):
    source = folder / 'math.docx'
    types = 'application/vnd.openxmlformats-officedocument.wordprocessingml'
    with zipfile.ZipFile(source, 'w') as z:
        z.writestr('[Content_Types].xml',
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/word/document.xml" ContentType="{types}.document.main+xml"/></Types>')
        z.writestr('_rels/.rels',
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="d" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                   'relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml',
                   f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
        if styles:
            z.writestr('word/styles.xml', f'<w:styles xmlns:w="{W}">{styles}</w:styles>')
            z.writestr('word/_rels/document.xml.rels',
                       '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="s" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                       'relationships/styles" Target="styles.xml"/></Relationships>')
        if header:
            z.writestr('word/header1.xml', f'<w:hdr xmlns:w="{W}">{header}</w:hdr>')
    return source


def convert(body, **parts):
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        source = make(folder, body, **parts)
        with patch.object(office, 'render', return_value='math.pdf'):
            return office.convert(source, folder)


# Text, a table, a header and a placement set by a character style.
table = ('<w:tbl><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid><w:tr><w:tc>'
         + paragraph(run('CO'), run('2', 'subscript')) + '</w:tc></w:tr></w:tbl>')
style = '<w:style w:type="character" w:styleId="Low"><w:rPr><w:vertAlign w:val="subscript"/></w:rPr></w:style>'
text, flags = convert(paragraph(run('Water is H'), run('2', 'subscript'), run('O and x'), run('2', 'superscript'))
                      + table + paragraph(run('N'), run('2', style='Low')), styles=style,
                      header=paragraph(run('SO'), run('4', 'subscript')))
for expected in ('H<sub>2</sub>O', 'x<sup>2</sup>', 'CO<sub>2</sub>', 'N<sub>2</sub>', 'SO<sub>4</sub>'):
    assert expected in text, (expected, text)
assert 'Other text found' not in text, text
assert not flags, flags

# PowerPoint placement is written too.
from pptx import Presentation
from pptx.util import Inches

with tempfile.TemporaryDirectory() as temporary:
    folder = Path(temporary)
    deck = Presentation()
    box = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_textbox(*[Inches(1)] * 4)
    line = box.text_frame.paragraphs[0]
    line.add_run().text = 'H'
    low = line.add_run()
    low.text = '2'
    low.font._rPr.set('baseline', '-25000')
    deck.save(folder / 'slides.pptx')
    with patch.object(office, 'render', return_value='slides.pdf'):
        text, flags = office.convert(folder / 'slides.pptx', folder)
    assert 'H<sub>2</sub>' in text and 'Other text found' not in text, text

# Equations in table cells keep their subscripts and bars.
M = 'http://schemas.openxmlformats.org/officeDocument/2006/math'
symbol = lambda t: f'<m:r><m:t>{t}</m:t></m:r>'
equation = (f'<m:oMath xmlns:m="{M}"><m:sSub><m:e>{symbol("x")}</m:e><m:sub>{symbol("1")}</m:sub></m:sSub>'
            f'<m:d><m:dPr><m:begChr m:val="|"/><m:endChr m:val="|"/></m:dPr><m:e>{symbol("a")}</m:e></m:d></m:oMath>')
table = ('<w:tbl><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid><w:tr><w:tc>'
         + paragraph(run('a|b '), equation) + '</w:tc></w:tr></w:tbl>')
text, flags = convert(table)
assert r'a\|b $x_{1}\left\vert  a \right\vert $' in text, text
assert 'Other text found' not in text, text

from pptx.oxml import parse_xml

with tempfile.TemporaryDirectory() as temporary:
    folder = Path(temporary)
    deck = Presentation()
    shape = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_table(1, 1, *[Inches(1)] * 4)
    line = shape.table.cell(0, 0).text_frame.paragraphs[0]
    line._p.append(parse_xml('<a14:m xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main">'
                             + equation + '</a14:m>'))
    deck.save(folder / 'slides.pptx')
    with patch.object(office, 'render', return_value='slides.pdf'):
        text, flags = office.convert(folder / 'slides.pptx', folder)
    assert r'$x_{1}\left\vert a \right\vert $' in text, text

print('Subscript checks passed.')
