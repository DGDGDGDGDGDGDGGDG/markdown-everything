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
assert [line.split(' .')[0] for line in lines if line] == LEFT + RIGHT, lines
assert lines[0].split()[-2:] == ['1,000', '2,100'], lines[0]
assert not structure.account_columns(account_page(LEFT, []))  # one table only

assert pdfengine.TEX_HIGH_CODES['CMMI']['`'] == 'ℓ' and pdfengine.TEX_HIGH_CODES['CMSY']["'"] == '≃'
assert not set(pdfengine.TEX_HIGH_CODES['CMSY']) & set('|\\/*-~.,fghijk')  # codes a mapped font may give as they are

print('budget column and math sign checks passed')
