"""A dense scanned table under a multi-level header, printed sideways, keeps one row per printed line.
Pages are drawn here, noised and turned, and read by the bundled OCR engine; no held-out or real scan is used."""
from pathlib import Path
import random
import sys
import tempfile

import numpy as np
from PIL import Image, ImageFilter
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ocr_guard
import pdf_pipeline  # noqa: E402
import structure  # noqa: E402

NAMES = ['Amberley', 'Birchfield', 'Cedarholm', 'Dunmore', 'Elmstead', 'Fernleigh', 'Gorseby', 'Hazelton',
         'Ivybridge', 'Juniper', 'Kingsmere', 'Larchmont', 'Maplewood', 'Northgate', 'Oakhurst', 'Pinecrest',
         'Quarrydale', 'Rosewell']
random.seed(7)
# District, four dense columns and one that is mostly empty.
ROWS = [[name] + [f'{random.randrange(1000, 99999):,}' for _ in range(4)] + ([str(random.randrange(10, 99))] if i % 6 == 0 else [''])
        for i, name in enumerate(NAMES)]
XS = [40, 200, 300, 400, 500, 620]


def draw(path, rows):
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=520)
    def put(x, y, text, size=10):
        page.insert_text((x, y), text, fontname='helv', fontsize=size)
    put(150, 30, 'TABLE XII. OCCUPATION BY DISTRICTS', 13)
    put(230, 56, 'Class B: Industry and manufacture of the province')
    put(200, 74, 'Total workers and dependants of order eight')
    put(560, 74, 'Ivory')
    for x, text in zip(XS, ['District', 'Males', 'Females', 'Partial', 'Total', 'Workers']):
        put(x, 94, text)
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if cell:
                put(XS[c], 116 + r * 17, cell)
    for y in (42, 82, 102, 116 + len(rows) * 17):
        page.draw_line((30, y), (690, y), width=.6)
    for x in XS[1:]:
        page.draw_line((x - 12, 82), (x - 12, 116 + len(rows) * 17), width=.6)
    page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(path)


def degrade(source, target, angle):
    image = Image.open(source).convert('L').rotate(angle, Image.BICUBIC, expand=True, fillcolor=255)
    array = np.array(image.filter(ImageFilter.GaussianBlur(.7))).astype(np.int16)
    array += np.random.default_rng(1).normal(0, 10, array.shape).astype(np.int16)
    image = Image.fromarray(np.clip(array, 0, 255).astype(np.uint8))
    image.resize((image.width * 2 // 3, image.height * 2 // 3)).save(target)


def digits(text):
    return ''.join(c for c in text if c.isdigit())


def rows_kept(found):
    """Printed rows that stand as one table row: the name and at least three of its four numbers."""
    kept = 0
    for row in ROWS:
        for got in [found['header']] + found['rows']:
            cells = [digits(c) for c in got]
            if row[0][:5] in got[0] and '\n' not in ''.join(got) and sum(digits(v) in cells for v in row[1:5]) >= 3:
                kept += 1
                break
    return kept


if not ocr_guard.installed():
    print('skipped: the optional OCR package is not installed')
    raise SystemExit(0)

with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    from rapidocr_onnxruntime import RapidOCR
    engine = pdf_pipeline.FlipCounting(RapidOCR())
    clean, noisy = str(folder / 'a.png'), str(folder / 'b.png')
    draw(clean, ROWS)
    for name, angle in [('upright', 0), ('sideways', 90), ('sideways and tilted', 91.5)]:
        degrade(clean, noisy, angle)
        result, _ = structure.upright_ocr(engine, noisy)
        found = structure.ocr_table(result)
        assert found, f'{name}: no table'
        kept = rows_kept(found)
        print(name, 'rows kept:', kept, 'of', len(ROWS))
        assert kept >= 16, (name, kept, found['rows'])
        # Each column of numbers lands in its own column, the same one on every row.
        places = [set(), set(), set(), set(), set()]
        for row in ROWS:
            for got in found['rows']:
                if row[0][:5] in got[0]:
                    cells = [digits(c) for c in got]
                    for c in range(5):
                        if row[c + 1] and digits(row[c + 1]) in cells:
                            places[c].add(cells.index(digits(row[c + 1])))
        print(name, 'columns:', places)
        assert all(len(p) == 1 for p in places), (name, places)
        order = [min(p) for p in places]
        assert order == sorted(set(order)), (name, order)

    # Pages that are not tables stay plain lines.
    def lines_page(lines):
        doc = pymupdf.open()
        page = doc.new_page(width=720, height=520)
        for x, y, text in lines:
            page.insert_text((x, y), text, fontname='helv', fontsize=11)
        page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=False).save(clean)
        degrade(clean, noisy, .5)
        return structure.ocr_table(structure.upright_ocr(engine, noisy)[0])

    words = 'the census was taken at night and every house was visited before dawn by the enumerators'.split()
    sentence = lambda r: ' '.join(words[(r * 3 + i) % len(words)] for i in range(7))
    others = {
        'two columns of prose': [(40 + 340 * c, 50 + r * 20, sentence(r + c)) for r in range(16) for c in range(2)],
        'contents page': [(40, 50 + r * 22, f'Chapter {r + 1}. {NAMES[r]} and its people ................ {7 + r * 11}')
                          for r in range(14)],
        'form': [(x, 50 + r * 26, text) for r in range(10)
                 for x, text in ((40, f'{NAMES[r]} reference:'), (260, f'{2000 + r * 37}'))],
    }
    for name, lines in others.items():
        found = lines_page(lines)
        assert found is None, (name, found['header'], found['rows'])


# A real last row with a single short value stays in the table.
def box(text, x, y):
    return [[x, y], [x + 9 * len(text), y], [x + 9 * len(text), y + 20], [x, y + 20]], text, .99


table = [['Item', 'North', 'South']] + [[f'Row{r}', str(100 + r), str(200 + r)] for r in range(5)] + [['', '', '905']]
found = structure.ocr_table([box(cell, 40 + c * 200, 40 + r * 40)
                             for r, row in enumerate(table) for c, cell in enumerate(row) if cell])
assert found and found['rows'][-1] == ['', '', '905'], found

print('Scan table rows checks passed.')
