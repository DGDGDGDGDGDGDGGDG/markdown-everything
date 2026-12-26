"""Numbered code in a picture comes back line by line; tables and lists are left alone."""
import contextlib
import io
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pymupdf
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import code_listing
import pdf_pipeline
import structure


def box(x, y, text, score=1.0):
    width = 10 * len(text)
    return [[[x, y], [x + width, y], [x + width, y + 20], [x, y + 20]], text, score]


def check_words_beside_code(listing):
    """A page of few words with pictured code: what only OCR can read outside the picture is kept."""
    picture = io.BytesIO()
    Image.new('RGB', (400, 260), 'gray').save(picture, 'PNG')
    # in the pixels of the 1.5x whole page: a heading drawn as shapes, then the listing inside the picture
    whole = [box(90, 60, 'Heading drawn as shapes')] + [
        [[[p[0] + 100, p[1] + 300] for p in points], text, score] for points, text, score in listing]
    read = lambda path: ([list(item) for item in (listing if 'image' in str(path) else whole)], None)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        with pymupdf.open() as document:
            page = document.new_page(width=600, height=500)
            page.insert_text((40, 30), 'Slide 4')
            page.insert_image(pymupdf.Rect(60, 200, 460, 460), stream=picture.getvalue())
            document.save(folder / 'page.pdf')
        with patch.object(pdf_pipeline, 'load_engine', lambda: read), \
                patch.object(pdf_pipeline.ocr_prepare, 'zoom_for', lambda page: 0), \
                contextlib.redirect_stdout(io.StringIO()):
            records = pdf_pipeline.extract_pdf(folder / 'page.pdf', folder / 'out')
        markdown = (folder / 'out' / 'extracted.md').read_text(encoding='utf-8')
    assert '```' in markdown and markdown.count('Heading drawn as shapes') == 1, markdown
    assert markdown.count('<li>one</li>') == 1, markdown


def main():
    code = ['<ul>', '<li>one</li>', '', '<li>two</li>', '</ul>', 'x = 1;']
    result = []
    for number, line in enumerate(code, 1):
        result.append(box(40 - 10 * len(str(number)), number * 34, str(number)))
        if line:
            result.append(box(100 if line.startswith('<li') else 60, number * 34, line))
    lines = code_listing.listing(result[::-1])
    assert lines == ['<ul>', '    <li>one</li>', '', '    <li>two</li>', '</ul>', 'x = 1;'], lines
    ranking = [b for n in range(1, 7) for b in (box(20, n * 34, str(n)), box(60, n * 34, 'Name of a club'))]
    assert code_listing.listing(ranking) == []
    assert code_listing.listing(result + [box(-200, 70, 'label')]) == []
    # an editor's tab above the code, a number misread as letters and one read together with its line
    editor = [box(5, 0, 'app.py x')] + [b for b in result if b[1] != '6' and b[1] != 'x = 1;']
    editor += [box(30, 6 * 34, '6  x = 1;'), box(10, 7 * 34, 'ee')]
    assert code_listing.listing(editor) == ['app.py x'] + lines, code_listing.listing(editor)
    assert code_listing.pictured_code(result, [(0, 0, 400, 300)])
    assert not code_listing.pictured_code(result, [(500, 0, 900, 300)]) and not code_listing.pictured_code(ranking, [(0, 0, 400, 300)])
    # a numbered table with a heading over its numbers is not code, though its cells hold brackets and clock times
    names = ['A. Bell (USA)', 'C. Dorn (GBR)', 'E. Falk (GER)', 'G. Hart (CAN)', 'I. Jung (KOR)', 'K. Lind (SWE)']
    cells = [b for n, name in enumerate(names, 1)
             for b in (box(20, n * 34, str(n)), box(60, n * 34, name), box(290, n * 34, f'9:5{n}.10'))]
    heading = [box(0, 0, 'Rank'), box(60, 0, 'Athlete'), box(290, 0, 'Time')]
    assert code_listing.listing(heading + cells) == [] and code_listing.listing(cells) == []
    assert not code_listing.pictured_code(heading + cells, [(0, 0, 500, 300)])
    # code with trailing comments set in one column is still code
    commented = [b for n in range(1, 7) for b in (box(20, n * 34, str(n)), box(60, n * 34, f'x{n} = f(x);'),
                                                  box(290, n * 34, '# step'))]
    assert len(code_listing.listing(commented)) == 6
    check_words_beside_code(result)
    # pseudocode set side by side is read one pane after the other; references beside references are not code
    steps = ['procedure sort(A)', 'for i from 1 to n', 'if A(i) > A(j) then', 'swap A(i), A(j)', 'end if', 'end for']
    authors = ['Smith, J.; Jones, A. (2019)', 'Lee, K.; Wu, B. (2020)'] * 3
    pseudo, references = ([b for n, text in enumerate(lines_, 1) for at in (10, 500)
                           for b in (box(at, n * 34, str(n)), box(at + 40, n * 34, text))]
                          for lines_ in (steps, authors))
    assert code_listing.numbered(pseudo) == steps + [''] + steps, code_listing.numbered(pseudo)
    assert code_listing.numbered(references) == [], code_listing.numbered(references)
for reference in ('J. Smith; A. Jones (2019)', 'Smith J; Jones A. Heart 2019;12:3-9', 'A.B. Lee; C. Wu, 2020'):
    side_by_side = [b for n in range(1, 7) for at in (10, 500)
                    for b in (box(at, n * 34, str(n)), box(at + 40, n * 34, reference))]
    assert code_listing.numbered(side_by_side) == [], (reference, code_listing.numbered(side_by_side))
    # a doubtful line is read again without turning it over, and the surer reading is kept
    doubtful = [box(0, 0, 'eeo re {e}', .55), box(0, 30, 'x = 1;', .99)]
    reader = type('E', (), {'upright': lambda self, part: ('return {e}', .98)})()
    import numpy
    code_listing.turned_back(reader, doubtful, numpy.zeros((60, 200, 3)))
    assert [item[1] for item in doubtful] == ['return {e}', 'x = 1;']
    assert code_listing.noise('zz', .84) and not code_listing.noise('zz', .99) and not code_listing.noise('Go', .5)
    # widely spaced numbers in a picture with no plot used to stop the whole picture reading
    labels = [(10, y, 30, y + 10, str(y)) for y in (10, 400, 800)] + [(100, 20, 140, 30, 'total')]
    assert structure.chart_roles(labels) is None
    # a screenshot with no line numbers: indentation and blank lines come from where the boxes stand
    source = ['def add(a, b):', '    total = a + b', '', '    return total', 'print(add(1, 2))']
    shot = [box(20 + 10 * (len(l) - len(l.lstrip())), 30 * n, l.strip()) for n, l in enumerate(source, 1) if l]
    assert code_listing.screenshot(shot) == source, code_listing.screenshot(shot)
    # a closing bracket the OCR passed over is read from what is drawn in its place
    braces = [box(20, 30, 'if (ready) {'), box(40, 60, 'start(now);'), box(40, 90, 'count = count + 1;'),
              box(20, 150, 'finish(all);')]

    def ink(left, top, right, bottom):
        return (21, 112, 29, 128) if top < 120 < bottom else None

    found = code_listing.screenshot(braces, ink, lambda drawn: ('{', .99))
    assert found == ['if (ready) {', '  start(now);', '  count = count + 1;', '}', 'finish(all);'], found
    # prose, a form and a chart's labels stay as they are
    prose = [box(20, 30 * n, t) for n, t in enumerate(['The meeting moved to Friday', 'Please bring your notes',
                                                        'and any questions you have', 'Kind regards from us all'])]
    assert code_listing.screenshot(prose) == []
    assert code_listing.screenshot([box(20, 30 * n, str(n * 10)) for n in range(8)]) == []
    assert code_listing.stray([box(0, 0, '0')]) and not code_listing.stray([box(0, 0, 'Go')])
    from pdf_pipeline import FlipCounting  # the wrapped engine must still read a single line
    assert FlipCounting(type('E', (), {'line': lambda self, p: ('}', 1.0)})()).line(None) == ('}', 1.0)
    print('code listing checks passed')


if __name__ == '__main__':
    main()
