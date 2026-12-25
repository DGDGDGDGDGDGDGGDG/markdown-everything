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
import pymupdf


def bars(folder):
    path = str(Path(folder) / 'bars.pdf')
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)

    def write(x, y, text):
        page.insert_text((x, y), text, fontsize=20, fontname='helv')

    def rule(left, right, y):
        page.draw_line((left, y), (right, y))

    def width(text):
        return pymupdf.get_text_length(text, fontname='helv', fontsize=20)

    # a drawn bar over the X of a sentence
    write(40, 50, 'The mean X is found')
    left = 40 + width('The mean ')
    rule(left + 1, left + width('X') - 1, 33)
    # a macron set over a capital
    write(40, 100, 'Then Y is used')
    write(40 + width('Then ') + 3, 96, '\u00af')
    # not bars: an underlined word, a fraction, a rule over part of a word, a dashed line
    write(40, 150, 'see the notes')
    rule(40, 75, 153)
    write(200, 185, 'a')
    write(200, 212, 'b')
    rule(198, 214, 192)
    write(40, 250, 'Highlights')
    rule(55, 62, 234)
    write(40, 300, 'p q r s')
    for x in (40, 56, 72, 88):
        rule(x, x + 9, 284)
    document.save(path)
    document.close()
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
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)
    for row, line in enumerate(names):
        page.insert_text((40 + 5 * (len(line) - len(line.lstrip())), 100 + 18 * row), line.strip(), fontsize=14, fontname='helv')
    document.save(path)
    document.close()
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
