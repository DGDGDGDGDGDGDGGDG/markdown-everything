"""get_text keeps what it built: a caller's changes must not reach the next caller, and turning a page starts afresh."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pymupdf

import pdfengine

source = pymupdf.open()
source.new_page().insert_text((72, 90), 'First line of words', fontsize=12)
page = pdfengine.open(stream=source.tobytes())[0]

for kind in ('dict', 'rawdict'):
    first = page.get_text(kind)
    first['blocks'][0]['lines'][0]['spans'].clear()
    first['blocks'].clear()
    again = page.get_text(kind)
    assert again['blocks'][0]['lines'][0]['spans'], kind

words = page.get_text('words')
expected = list(words)
words.clear()
assert page.get_text('words') == expected
assert page.get_text('words', sort=True) == sorted(expected, key=lambda w: (w[3], w[0]))

upright = page.get_text('dict')['blocks'][0]['bbox']
page.turn(90)
assert page.get_text('dict')['blocks'][0]['bbox'] != upright
assert page.get_text('words') != expected

print('text cache checks passed')
