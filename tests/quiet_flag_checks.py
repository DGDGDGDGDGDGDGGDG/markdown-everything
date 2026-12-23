"""Constructed pages: furniture must not raise flags, drawings still must."""
import json
import sys
import tempfile
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_pipeline import extract_pdf, same_order

TEXT = 'An ordinary page of running prose with nothing that needs a second look at all.'


def convert(draw):
    """The flag codes and the Markdown of a page of prose with an indented line."""
    with tempfile.TemporaryDirectory() as folder:
        source, output = Path(folder, 'page.pdf'), Path(folder, 'out')
        with pymupdf.open() as document:
            page = document.new_page()
            for line in range(6):
                page.insert_text((110 if line == 3 else 72, 200 + line * 16), TEXT)
            draw(page)
            document.save(source)
        extract_pdf(source, output, jobs=1)
        report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
        markdown = next(p for p in output.glob('*.md') if 'alternative' not in p.name).read_text(encoding='utf-8')
    return {item['code'] for item in report['pages'][0]['flag_details']}, markdown


def flags(draw):
    return convert(draw)[0]


def main():
    quiet = {
        'heading underline': lambda p: p.draw_line((72, 160), (520, 160)),
        'footer bar': lambda p: p.draw_rect((0, 810, 595, 830), fill=(0, 0, 1), color=None),
        'box behind the text': lambda p: p.draw_rect((60, 185, 540, 290), fill=(.9, .9, .9), color=None, overlay=False),
    }
    loud = {
        'slanted line': lambda p: p.draw_line((100, 400), (300, 500)),
        'outlined box': lambda p: p.draw_rect((100, 400, 300, 500)),
        'bars': lambda p: [p.draw_rect((100 + i * 60, 500 - i * 30, 140 + i * 60, 600), fill=(0, 0, 0), color=None)
                           for i in range(3)],
        'many lines': lambda p: [p.draw_line((72, 400 + i * 30), (520, 400 + i * 30)) for i in range(4)],
    }
    for name, draw in quiet.items():
        assert 'diagram' not in flags(draw), name
    # a page excused from a flag is not written out a second time; an ordinary page still is
    positions = '[Positions on the page]'
    assert positions in convert(lambda p: None)[1]
    for name, draw in quiet.items():
        assert positions not in convert(draw)[1], name
    for name, draw in loud.items():
        assert 'diagram' in flags(draw), name
    words = 'alpha beta gamma delta epsilon zeta eta theta'
    assert same_order('x<sub>i</sub> ' + words, 'x i ' + words)
    assert same_order(words, 'theta eta zeta epsilon delta gamma beta alpha', words)
    assert not same_order(words, 'epsilon zeta eta theta alpha beta gamma delta')
    print('quiet flag checks passed')


if __name__ == '__main__':
    main()
