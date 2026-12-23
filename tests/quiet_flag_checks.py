"""Constructed pages: furniture must not raise flags, drawings still must."""
import json
import sys
import tempfile
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_pipeline import extract_pdf, same_order

TEXT = 'An ordinary page of running prose with nothing that needs a second look at all.'


def flags(draw):
    with tempfile.TemporaryDirectory() as folder:
        source, output = Path(folder, 'page.pdf'), Path(folder, 'out')
        with pymupdf.open() as document:
            page = document.new_page()
            for line in range(6):
                page.insert_text((72, 200 + line * 16), TEXT)
            draw(page)
            document.save(source)
        extract_pdf(source, output, jobs=1)
        report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
    return {item['code'] for item in report['pages'][0]['flag_details']}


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
    for name, draw in loud.items():
        assert 'diagram' in flags(draw), name
    words = 'alpha beta gamma delta epsilon zeta eta theta'
    assert same_order('x<sub>i</sub> ' + words, 'x i ' + words)
    assert same_order(words, 'theta eta zeta epsilon delta gamma beta alpha', words)
    assert not same_order(words, 'epsilon zeta eta theta alpha beta gamma delta')
    print('quiet flag checks passed')


if __name__ == '__main__':
    main()
