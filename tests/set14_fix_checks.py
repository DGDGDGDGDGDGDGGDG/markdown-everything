"""Bitmap (Type 3) fonts with a faulty character map, TeX symbol-font bars, and columns cut into table cells."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import glyphcodes  # noqa: E402
import pdfengine  # noqa: E402
import pdftext  # noqa: E402
import structure  # noqa: E402

# 1. A bitmap font that states its size in pixels: size from the outlines, width from the step to the next letter.
letters = []
x = 100.0
for word in ('the', 'case'):
    for c in word:
        char = pdftext.Char(c, (x, 210.0), 3.4, .12, '', 0, 0, (1, 0), .8, -.2)
        char.ink = (x + .3, 210.0 - (7.0 if c in 'th' else 4.6), x + 4.0, 210.0)
        letters.append((char, 0, 0))
        x += 4.6
    x += 4.0  # the word space
pdfengine._size_by_ink(letters, [(i, 1) for i in range(len(letters))])
chars = [item[0] for item in letters]
assert all(9 < c.size < 11 for c in chars), [c.size for c in chars]
line = ''.join(c.c for block in pdftext.blocks_of(chars) for part in block for c in part)
assert line == 'the case', line

# 2. A control character that the map gives for a letter is read from the encoding; TeX's ligature codes by number.
font = SimpleNamespace(cid2unicode={99: 'c', 28: ''})
assert glyphcodes.bitmap_letter(font, 99) == 'c'
assert glyphcodes.bitmap_letter(font, 28) == '\ufb01'
assert glyphcodes.bitmap_letter(font, 5) == ''
result = [(pdftext.Char('\ufb01', (10, 10), 5, 10, '', 0, 0, (1, 0), .8, -.2), 0, 0)]
pdfengine._split_ligatures(result, [result[0][0]])
assert ''.join(item[0].c for item in result) == 'fi' and result[1][0].x == 12.5

# 3. Bars of the TeX symbol font left as codes in the first reading.
page = SimpleNamespace(get_fonts=lambda: [(1, '', '', 'ABCDEF+CMSY10')])
assert structure.repair_cmex_codes(page, '(cid:107)y(cid:107) (cid:106)x(cid:106)') == '‖y‖ |x|'
plain = SimpleNamespace(get_fonts=lambda: [(1, '', '', 'Times')])
assert structure.repair_cmex_codes(plain, '(cid:107)') == '(cid:107)'

# 4. A two-column page whose first reading ran the columns together is told apart from one read by column.
doc = pymupdf.open()
sheet = doc.new_page(width=612, height=792)
left = [f'the left column sentence number {i} goes' for i in range(30)]
right = [f'another right column line {i} of words' for i in range(30)]
for i, (a, b) in enumerate(zip(left, right)):
    sheet.insert_text((50, 100 + 12 * i), a, fontsize=10, fontname='helv')
    sheet.insert_text((320, 100 + 12 * i), b, fontsize=10, fontname='helv')
two = pdfengine.open(stream=doc.tobytes())[0]
assert not structure.columns_mixed(two, '\n'.join(left + right))
assert structure.columns_mixed(two, '\n'.join(f'| {a} | {b} |' for a, b in zip(left, right)))
print('set14 fix checks passed')
