"""Bars over symbols are kept, folder trees keep their indentation and code boxes on a slide stay apart."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import folder_trees
import overlines
import pdfengine
import pptx_reader
from pptx import Presentation
from pptx.util import Inches
from reportlab.pdfgen import canvas


def bars(folder):
    path = str(Path(folder) / 'bars.pdf')
    page = canvas.Canvas(path, pagesize=(600, 400))
    page.setFont('Helvetica', 20)
    width = page.stringWidth
    # a drawn bar over the X of a sentence
    page.drawString(40, 350, 'The mean X is found')
    left = 40 + width('The mean ', 'Helvetica', 20)
    page.line(left + 1, 367, left + width('X', 'Helvetica', 20) - 1, 367)
    # a macron set over a capital
    page.drawString(40, 300, 'Then Y is used')
    page.drawString(40 + width('Then ', 'Helvetica', 20) + 3, 304, '\u00af')
    # not bars: an underlined word, a fraction, a link's rule over a word below, a dashed line
    page.drawString(40, 250, 'see the notes')
    page.line(40, 247, 75, 247)
    page.drawString(200, 215, 'a')
    page.drawString(200, 188, 'b')
    page.line(198, 208, 214, 208)
    page.drawString(40, 150, 'Highlights')
    page.line(55, 166, 62, 166)
    page.drawString(40, 100, 'p q r s')
    for x in (40, 56, 72, 88):
        page.line(x, 116, x + 9, 116)
    page.save()
    pdf = pdfengine.open(path)
    content = 'The mean X is found\nThen Y\u00af is used\nsee the notes\na\nb\nHighlights\np q r s'
    fixed = overlines.restore(content, pdf[0])
    assert fixed == content.replace('X is', 'X\u0304 is').replace('Y\u00af', '\u0232'), repr(fixed)
    pdf.close()


def trees(folder):
    names = ['project/', '    src/', '        main.py', '    README.md']
    assert folder_trees.is_tree(names)
    assert folder_trees.is_tree(['root', '\u251c\u2500\u2500 a', '\u2514\u2500\u2500 b'])
    assert not folder_trees.is_tree(['report.pdf', 'notes.txt', 'data.csv'])
    path = str(Path(folder) / 'tree.pdf')
    page = canvas.Canvas(path, pagesize=(600, 400))
    page.setFont('Helvetica', 14)
    for row, line in enumerate(names):
        page.drawString(40 + 5 * (len(line) - len(line.lstrip())), 300 - 18 * row, line.strip())
    page.save()
    pdf = pdfengine.open(path)
    flat = 'Layout\nproject/\nsrc/\n\nmain.py\nREADME.md\nEnd'
    assert folder_trees.fence(flat, pdf[0]) == '\n'.join(['Layout', '```', *names, '```', 'End'])
    pdf.close()


def slide_code(folder):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = 'Compare'
    blocks = (['def f(x):', '    return x'], ['def g(y):', '    return y'])
    for left, lines in zip((.3, 5), blocks):
        frame = slide.shapes.add_textbox(Inches(left), Inches(2), Inches(4), Inches(2)).text_frame
        frame.text = '\n'.join(lines)
        for paragraph in frame.paragraphs:
            paragraph.runs[0].font.name = 'Consolas'
    path = str(Path(folder) / 'deck.pptx')
    deck.save(path)
    text = pptx_reader.to_markdown(path, [])
    for lines in blocks:
        assert '\n'.join(['```', *lines, '```']) in text, text


def main():
    with tempfile.TemporaryDirectory() as folder:
        bars(folder)
        trees(folder)
        slide_code(folder)
    print('bar and tree checks passed')


if __name__ == '__main__':
    main()
