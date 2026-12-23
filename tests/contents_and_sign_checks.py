"""Contents lists without leaders, a root sign and a bullet on the wrong codes, and fraction labels."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import banded_tables  # noqa: E402
import structure  # noqa: E402
import textlayer  # noqa: E402

ENTRIES = ['Preface', 'Getting started', 'Binary search', 'A better way to search', 'Running time', 'Selection sort',
           'How memory works', 'Arrays and lists', 'Recursion', 'The call stack']


def lists(numbers):
    page = pymupdf.open().new_page()
    for i, (entry, number) in enumerate(zip(ENTRIES, numbers)):
        page.insert_text((72, 100 + 18 * i), entry, fontsize=11)
        page.insert_text((450 - pymupdf.get_text_length(number, fontsize=11), 100 + 18 * i), number, fontsize=11)
    return banded_tables.page_number_lists(page, structure.placed_words(page))


found = lists(['xiii', '1', '3', '5', '10', '21', '22', '24', '31', '35'])
assert len(found) == 1, found
assert [found[0]['header'], *found[0]['rows']][1] == ['Getting started', '1'], found
assert len([found[0]['header'], *found[0]['rows']]) == len(ENTRIES)
# figures that go up and down are a table's values, not page numbers
assert not lists(['48', '12', '30', '5', '100', '21', '2', '240', '31', '7'])

assert textlayer.fix_text('s = \u0da5x') == 's = √x'
assert textlayer.fix_text('\u0d9a \u0da5') == '\u0d9a \u0da5'  # Sinhala text stays
assert textlayer.fix_text('\uf07d It is single user') == '• It is single user'
assert textlayer.fix_text('f(x) = \uf07b a \uf07d') == 'f(x) = { a }'

# a label is taken only from the same fraction, not from one that merely ends in the same characters
strict = structure.strict_fractions
structure.strict_fractions = lambda page, checked=None: [('1', '2')]
try:
    assert structure.agreed_fractions(None, ['P(A) = (1/4)/(1/4 + 1/2)']) == ['(1)/(2)']
    assert structure.agreed_fractions(None, ['P(A) = (1)/(2)']) == ['P(A) = (1)/(2)']
finally:
    structure.strict_fractions = strict

print('contents and sign checks passed')
