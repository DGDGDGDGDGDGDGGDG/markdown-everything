"""Account tables set side by side, and the signs of TeX math fonts that carry no character map."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import pdfengine  # noqa: E402
import structure  # noqa: E402


def account_page(left, right):
    page = pymupdf.open().new_page()
    for x, names in ((40, left), (312, right)):
        for i, name in enumerate(names):
            y = 100 + 11 * i + (4 if x > 40 else 0)  # the two sides do not share their baselines
            page.insert_text((x, y), name, fontsize=7)
            page.insert_text((x + 110, y), '.' * 40, fontsize=7)
            page.insert_text((x + 210, y), f'{i + 1},0{i:02d}', fontsize=7)
            page.insert_text((x + 240, y), f'{i + 2},1{i:02d}', fontsize=7)
    return page


LEFT = [f'Outlays {i}' for i in range(14)]
RIGHT = [f'Supplies {i}' for i in range(14)]
lines = structure.account_columns(account_page(LEFT, RIGHT)).splitlines()
rows = [line for line in lines if line.startswith('| O') or line.startswith('| S')]
assert [line[2:].split(' .')[0] for line in rows] == LEFT + RIGHT, lines  # each side whole, one table row to a line
assert rows[0].split(' | ')[1:] == ['1,000', '2,100 |'], rows[0]
assert not structure.account_columns(account_page(LEFT, []))  # one table only

assert pdfengine.TEX_HIGH_CODES['CMMI']['`'] == 'ℓ' and pdfengine.TEX_HIGH_CODES['CMSY']["'"] == '≃'
assert not set(pdfengine.TEX_HIGH_CODES['CMSY']) & set('|\\/*-~.,fghijk')  # codes a mapped font may give as they are



# a line whose only raised runs are a prime and a letter keeps both marked
def span(text, x0, x1, size=10, baseline=100, flags=0):
    return {'text': text, 'size': size, 'bbox': (x0, baseline - size, x1, baseline + 2), 'origin': (x0, baseline),
            'flags': flags, 'font': 'CMR10'}


lines = [[span('Let v', 40, 63), span('\u2032', 63, 66, 7, 96, 1), span(' lie in R', 66, 102), span('d', 102, 106, 7, 96, 1)]]
read_lines, structure.joined_lines = structure.joined_lines, lambda page: lines
marked = structure.superscript_lines(pymupdf.open().new_page())
structure.joined_lines = read_lines
assert marked == ['Let v<sup>\u2032</sup> lie in R<sup>d</sup>'], marked

print('budget column and math sign checks passed')
