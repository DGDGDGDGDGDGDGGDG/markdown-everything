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
    assert code_listing.noise('zz', .84) and not code_listing.noise('zz', .99) and not code_listing.noise('Go', .5)
    # widely spaced numbers in a picture with no plot used to stop the whole picture reading
    labels = [(10, y, 30, y + 10, str(y)) for y in (10, 400, 800)] + [(100, 20, 140, 30, 'total')]
    assert structure.chart_roles(labels) is None
    print('code listing checks passed')


if __name__ == '__main__':
    main()
