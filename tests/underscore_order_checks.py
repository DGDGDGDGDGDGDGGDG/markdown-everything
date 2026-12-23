"""A name with two drawn underscores is joined in full, whichever pair comes first."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import structure

pairs = [('UMICH', 'FGS'), ('FGS', 'STRUCT')]
for given in (pairs, pairs[::-1], pairs + pairs):
    found = structure.join_underscores('| UMICH FGS STRUCT | UMICH FGSX |', given)
    assert found == '| UMICH\\_FGS\\_STRUCT | UMICH FGSX |', found
assert structure.join_underscores('XUMICH FGS', pairs) == 'XUMICH FGS'

print('underscore order checks passed')

# An underline drawn in pieces (word, gap, word) is not an underscore; a rule standing alone is.
import pymupdf

import pdfengine


def pairs_with(rules):
    source = pymupdf.open()
    page = source.new_page()
    page.insert_text((72, 90), 'uses', fontsize=10)
    end = 72 + pymupdf.get_text_length('uses', fontsize=10)
    start = end + 3
    page.insert_text((start, 90), 'same', fontsize=10)
    for left, right in rules(end, start):
        page.draw_line((left, 91), (right, 91), width=.4)
    return structure.drawn_underscores(pdfengine.open(stream=source.tobytes())[0])


assert pairs_with(lambda end, start: [(end, start)]) == [('uses', 'same')]
assert pairs_with(lambda end, start: [(72, end), (end, start), (start, start + 22)]) == []

print('underline piece checks passed')
