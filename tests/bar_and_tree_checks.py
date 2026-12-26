"""Bars over symbols are kept, folder trees keep their indentation and code boxes on a slide stay apart."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import code_listing
import equation_layout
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


def table_lines(folder):
    """A short line over a total or a column head is no bar."""
    path = str(Path(folder) / 'table.pdf')
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)
    for x, y, text in ((40, 60, 'Total'), (200, 60, '11'), (300, 60, '43'), (200, 120, 'UK'), (300, 120, 'Q1'),
                       (200, 180, '7'), (40, 240, '0.1'), (100, 240, 'holds')):
        page.insert_text((x, y), text, fontsize=20, fontname='helv')
    for left, right, y in ((194, 228, 42), (294, 328, 42), (194, 234, 102), (294, 328, 102), (194, 218, 162)):
        page.draw_line((left, y), (right, y))
    start = 40 + pymupdf.get_text_length('0.', fontname='helv', fontsize=20)
    page.draw_line((start + 1, 223), (start + 10, 223))  # a recurring figure
    document.save(path)
    document.close()
    pdf = pdfengine.open(path)
    content = 'Total 11 43\nUK Q1\n7\n0.1 holds'
    fixed = overlines.restore(content, pdf[0])
    assert fixed == content.replace('0.1', '0.1\u0304'), repr(fixed)
    pdf.close()


def plain_names(folder):
    """Names without an ending, and two trees side by side."""
    names = ['project/', '    Makefile', '    data files/', '        raw', '    LICENSE', '    src/', '        main.py']
    other = ['web/', '    static/', '        app.js', '    index.html']
    path = str(Path(folder) / 'trees.pdf')
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)
    for left, tree in ((40, names), (220, other)):
        for row, line in enumerate(tree):
            indent = 5 * (len(line) - len(line.lstrip()))
            page.insert_text((left + indent, 100 + 18 * row), line.strip(), fontsize=14, fontname='helv')
    document.save(path)
    document.close()
    pdf = pdfengine.open(path)
    assert folder_trees.page_trees(pdf[0]) == [names, other], folder_trees.page_trees(pdf[0])
    pdf.close()


def slide_text(folder):
    """A tree set out by list level is kept; prose in a code font is not fenced."""
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    tree = [(0, 'app/'), (1, 'lib/'), (2, 'a.py'), (1, 'b.py')]
    prose = [(0, 'Things to remember (for the exam):'), (0, 'Read the notes first; then practise.')]
    for left, rows, face in ((.3, tree, None), (5, prose, 'Courier New')):
        frame = slide.shapes.add_textbox(Inches(left), Inches(2), Inches(4), Inches(2)).text_frame
        frame.text = '\n'.join(text for _, text in rows)
        for paragraph, (level, _) in zip(frame.paragraphs, rows):
            paragraph.level = level
            if face:
                paragraph.runs[0].font.name = face
    path = str(Path(folder) / 'text.pptx')
    deck.save(path)
    text = pptx_reader.to_markdown(path, [])
    assert '```\napp/\n    lib/\n        a.py\n    b.py\n```' in text and text.count('```') == 2, text


def assembly():
    """A numbered listing in two aligned columns is code."""
    result = []
    for row, (name, operands) in enumerate((('mov', 'eax, 1'), ('add', 'eax, ebx'), ('cmp', 'eax, 10'),
                                             ('jl', 'again'), ('ret', 'near'))):
        for left, text in ((0, str(row + 1)), (40, name), (140, operands)):
            top = 30 * row
            result.append(([(left, top), (left + 10 * len(text), top), (left + 10 * len(text), top + 16),
                            (left, top + 16)], text, .99))
    assert len(code_listing.listing(result)) == 5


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


def boxes(rows, cell=10, height=16):
    """What OCR would return for text in a fixed-width type: (left, top, text) of each piece."""
    return [([(x, y), (x + cell * len(text), y), (x + cell * len(text), y + height), (x, y + height)], text, .99)
            for x, y, text in rows]


def pictured_tree():
    """A tree read from a picture: the branch signs are mostly lost, so depth comes from where each name starts."""
    result = boxes([(10, 0, 'projects/'), (50, 30, 'website/'), (300, 30, '\u2190 the whole site'), (90, 60, 'manage.py'),
                    (90, 90, 'settings/'), (20, 120, '\u2014 env/'), (300, 120, 'K'), (330, 120, 'not in the repo')])
    assert code_listing.tree(result) == ['projects/', '    website/  \u2190 the whole site', '        manage.py',
                                         '        settings/', '    env/  \u2190 not in the repo'], code_listing.tree(result)
    assert not code_listing.tree(boxes([(10, 0, 'Introduction'), (10, 30, 'Background reading'), (10, 60, 'Questions')]))


def listed_pictures():
    """Two-column numbered lists are not code, and underscores that begin a name are kept."""
    names = ['Bell(USA)', 'Ross (GBR)', 'Cruz (ESP)', 'Wang (CHN)', 'Sato (JPN)', 'Dias (BRA)']
    for first, second in ((names, range(7, 13)), (['term: meaning'] * 6, range(7, 13)), (names, range(1998, 2004))):
        rows = [cell for row, (name, number) in enumerate(zip(first, second))
                for cell in ((10, 30 * row, str(row + 1)), (50, 30 * row, name), (500, 30 * row, str(number)),
                             (560, 30 * row, name))]
        assert code_listing.numbered(boxes(rows)) == [], code_listing.numbered(boxes(rows))
    result = boxes([(10, 0, 'project/'), (50, 30, '__init__.py'), (50, 60, '_private.py'), (50, 90, 'main_file.py')])
    assert code_listing.tree(result) == ['project/', '    __init__.py', '    _private.py', '    main_file.py']
    assert code_listing.LEAD.sub('', '|__ src') == 'src'
    # without a file, only folders all the way down make a tree
    assert folder_trees.is_tree(['src/', '    components/', '    hooks/'])
    assert not folder_trees.is_tree(['Settings/', '    General', '    Account/', '        Profile'])
    assert not folder_trees.is_tree(['km/', '    h', '    mi/'])


def side_by_side():
    """Two numbered listings next to each other are read one after the other, and what stands under both comes last."""
    rows = []
    for row in range(6):
        y = 30 * row
        rows += [(10, y, str(row + 1)), (50, y, f'left{row} = [{row}]'), (500, y, str(row + 40)),
                 (540, y, f'right{row} = ({row})')]
    rows.append((10, 240, 'finished: 0 errors'))
    lines = code_listing.numbered(boxes(rows))
    assert lines == [f'left{row} = [{row}]' for row in range(6)] + [''] + [f'right{row} = ({row})' for row in range(6)] \
        + ['', 'finished: 0 errors'], lines
    # one misread number does not spoil a gutter
    rows = [(10, 30 * row, '3' if row == 8 else str(row + 1)) for row in range(12)] \
        + [(50, 30 * row, f'x{row} = {row};') for row in range(12)]
    assert len(code_listing.listing(boxes(rows))) == 12


def bracketed_bar(folder):
    """A bar just after an opening bracket is a bar, not the top of a root sign."""
    path = str(Path(folder) / 'bracket.pdf')
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)
    page.insert_text((40, 100), 'We take (x) here', fontsize=20, fontname='helv')
    left = 40 + pymupdf.get_text_length('We take (', fontname='helv', fontsize=20)
    page.draw_line((left + 1, 87), (left + 9, 87))
    document.save(path)
    document.close()
    pdf = pdfengine.open(path)
    assert overlines.restore('We take (x) here', pdf[0]) == 'We take (x\u0304) here'
    pdf.close()


def formula_cell(folder):
    """A table cell holding a formula with a fraction is read as one line."""
    path = str(Path(folder) / 'cell.pdf')
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)
    page.insert_text((60, 106), 'a + b =', fontsize=12, fontname='helv')
    page.insert_text((112, 98), 'c', fontsize=12, fontname='helv')
    page.insert_text((112, 116), 'd', fontsize=12, fontname='helv')
    page.draw_line((108, 102), (124, 102))
    document.save(path)
    document.close()
    pdf = pdfengine.open(path)
    found = equation_layout.cell_formulas(pdf[0], [(50, 80, 200, 130), (300, 80, 400, 130)])
    assert list(found) == [0] and 'c/d' in found[0], found
    pdf.close()
    # an underline below text that has a slash of its own makes no formula
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)
    for row, text in enumerate(('c/o J B', 'c/o A K')):
        y = 100 + 30 * row
        page.insert_text((64, y + 14), text, fontsize=10, fontname='helv')
        page.draw_line((64, y + 16), (64 + pymupdf.get_text_length(text, fontname='helv', fontsize=10), y + 16))
    document.save(path)
    document.close()
    pdf = pdfengine.open(path)
    assert equation_layout.cell_formulas(pdf[0], [(60, 100, 200, 126), (60, 130, 200, 156)]) == {}
    pdf.close()


def small_print_cell(folder):
    """A cell where subscripts outnumber the letters: s_p times the root of a sum of two small fractions."""
    path = str(Path(folder) / 'small.pdf')
    document = pymupdf.open()
    page = document.new_page(width=600, height=400)
    page.insert_font(fontname='rootf', fontbuffer=pymupdf.Font('cjk').buffer)

    def put(x, y, text, size=11, font='tiro'):
        page.insert_text((x, y), text, fontsize=size, fontname=font)
        return x + pymupdf.Font('cjk' if font == 'rootf' else font).text_length(text, fontsize=size)

    x = put(60, 120, 's')
    x = put(x, 121.5, 'p', 8)
    x = start = put(x + 1, 115.8, '\u221a', 11, 'rootf')  # TeX hangs its tall sign from the root's line
    for number in ('1', '2'):
        put(x + 3, 115, '1', 8)
        put(x + 1.5, 123, 'n', 8)
        put(x + 5.8, 124.5, number, 6)
        page.draw_line((x + 1, 117), (x + 9.5, 117), width=.4)
        x += 10
        if number == '1':
            x = put(x + 1, 120, '+') + 1
    page.draw_line((start, 103.9), (x, 103.9), width=.4)  # a small numerator stands well below the root's line
    document.save(path)
    document.close()
    pdf = pdfengine.open(path)
    found = equation_layout.cell_formulas(pdf[0], [(50, 100, 200, 135)])
    assert found == {0: 's_p\u221a(1/n_1+1/n_2)'}, found
    pdf.close()


def main():
    with tempfile.TemporaryDirectory() as folder:
        small_print_cell(folder)
        bars(folder)
        trees(folder)
        slide_code(folder)
        table_lines(folder)
        plain_names(folder)
        slide_text(folder)
        assembly()
        bracketed_bar(folder)
        formula_cell(folder)
    pictured_tree()
    listed_pictures()
    side_by_side()
    print('bar and tree checks passed')


if __name__ == '__main__':
    main()
