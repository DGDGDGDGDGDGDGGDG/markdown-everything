"""Write shape_templates.py: small pictures of the digits (and a few signs) of common free fonts.

The fonts are DejaVu Sans, Liberation Sans and Serif and Carlito (open licences); only 20 x 14 pictures of ten digits are kept.
Run by hand when the font list changes: python make_shape_templates.py. The pictures are the same 20 x 14 grids that
outline_digits compares drawn digits with, packed as hex, so no font file is needed when converting.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

GRID = (20, 14)
FONTS = {
    'dejavu-sans': '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    'dejavu-sans-bold': '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    'liberation-sans': '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
    'liberation-sans-bold': '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
    'liberation-serif': '/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf',
    'carlito': '/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf',
}
CHARS = '0123456789'


def picture(font, char):
    canvas = Image.new('L', (200, 200), 255)
    ImageDraw.Draw(canvas).text((40, 20), char, font=font, fill=0)
    ink = np.asarray(canvas) < 150
    rows, cols = np.where(ink)
    crop = ink[rows.min():rows.max() + 1, cols.min():cols.max() + 1]
    r = (np.arange(GRID[0]) * crop.shape[0] / GRID[0]).astype(int)
    c = (np.arange(GRID[1]) * crop.shape[1] / GRID[1]).astype(int)
    return crop[np.ix_(r, c)], crop.shape[1] / crop.shape[0]


def main():
    lines = ['"""Shapes of digits in common free fonts, written by make_shape_templates.py (do not edit by hand)."""',
             '', 'ROWS, COLUMNS = %d, %d' % GRID, '', '# (character, aspect ratio of the ink, grid as hex)', 'DIGITS = [']
    for name, path in FONTS.items():
        if not Path(path).exists():
            print('missing', path, file=sys.stderr)
            continue
        font = ImageFont.truetype(path, 120)
        for char in CHARS:
            grid, aspect = picture(font, char)
            lines.append("    ('%s', %.3f, '%s'),  # %s" % (char, aspect, np.packbits(grid.ravel()).tobytes().hex(), name))
    lines.append(']')
    Path(__file__).with_name('shape_templates.py').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
