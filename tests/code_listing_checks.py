"""Numbered code in a picture comes back line by line; tables and lists are left alone."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import code_listing
import structure


def box(x, y, text, score=1.0):
    width = 10 * len(text)
    return [[[x, y], [x + width, y], [x + width, y + 20], [x, y + 20]], text, score]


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
