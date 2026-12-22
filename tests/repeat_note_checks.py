"""Notes under a page that repeat its text, repeated link addresses, the plain-prose view and shape matching."""
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import glyphshape  # noqa: E402
import pdf_pipeline  # noqa: E402
import structure  # noqa: E402

head = '[Supplemental source text with superscripts and subscripts marked; lines may be incomplete]'
page = 'Water is H<sub>2</sub>O here.\nArea is r2 in size.\n\n' + head + '\n- Water is H<sub>2</sub>O here.\n- Area is r<sup>2</sup> in size.'
kept = structure.drop_repeated_notes(page)
assert kept.count('H<sub>2</sub>O') == 1, kept
assert '- Area is r<sup>2</sup> in size.' in kept, kept  # the text above lost the mark, so the note stays
only = 'x<sup>2</sup> + 1\n\n' + head + '\n- x<sup>2</sup> + 1'
assert structure.drop_repeated_notes(only) == 'x<sup>2</sup> + 1', repr(structure.drop_repeated_notes(only))
# a line that only starts a longer word is not a repeat
part = 'x<sup>2</sup>10\n\n' + head + '\n- x<sup>2</sup>1'
assert structure.drop_repeated_notes(part) == part


def rows_of(starts):
    return {i: [(x, 'words')] for i, x in enumerate(starts)}, list(starts)


prose = [57] * 20 + [74] * 4 + [292]
assert pdf_pipeline.plain_prose(*rows_of(prose))
listed = [57] * 6 + [75] * 4 + [93] * 4 + [111] * 4
assert not pdf_pipeline.plain_prose(*rows_of(listed))  # nested indents carry meaning
rows, lefts = rows_of(prose)
rows[0].append((300, 'beside'))
rows[1].append((300, 'beside'))
assert not pdf_pipeline.plain_prose(rows, lefts)  # text side by side

# the matcher gives the same scores as comparing each pair of pictures cell by cell
random = np.random.default_rng(0)
grids = [random.random((38, 44)) < share for share in (.1, .3, .5)]
pictures = [grids[1].copy(), glyphshape._shifted(grids[0], 1, -1), random.random((38, 44)) < .2]
found = glyphshape._closest(grids, pictures)
for i, a in enumerate(grids):
    for j, b in enumerate(pictures):
        best = max(np.logical_and(a, s).sum() / np.logical_or(a, s).sum()
                   for s in (glyphshape._shifted(b, dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)))
        assert found[i, j] == best, (i, j, found[i, j], best)
print('repeat note checks passed')
