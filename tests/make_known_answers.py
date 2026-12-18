"""Make PDFs whose correct reading is known: make.py <output folder>."""
import json, random, sys
from pathlib import Path
import pymupdf

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
rng = random.Random(2026)
truth = []


def write(page, x, y, s, size=13, **kw):
    page.insert_text((x, y), s, fontsize=size, fontname=kw.pop('font', 'tiro'), **kw)
    return x + pymupdf.get_text_length(s, fontname='tiro', fontsize=size)


def script(page, x, y, base, small, raised):
    x = write(page, x, y, base)
    return write(page, x, y - 6 if raised else y + 3, small, size=8)


def save(name, category, build, expected, scan=None):
    doc = pymupdf.open()
    page = doc.new_page()
    write(page, 72, 80, 'Worked example for the weekly revision sheet.', size=11)
    build(page)
    if scan:
        zoom, angle, grey = scan
        if grey:
            page.draw_rect(page.rect, color=None, fill=(.5, .5, .5), fill_opacity=grey)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom).prerotate(angle), alpha=False)
        doc = pymupdf.open()
        doc.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=pix)
    doc.save(out / f'{name}.pdf')
    truth.append({'name': name, 'category': category, 'expected': expected})


for i in range(6):
    b, e = rng.choice('xynkm'), rng.randint(2, 9)

    def build(p, b=b, e=e):
        x = write(p, 72, 140, 'The number of outcomes is ')
        x = script(p, x, 140, b, str(e), True)
        write(p, x, 140, ' in total.')
    save(f'sup{i}', 'exponent', build, [f'{b}^{e}'])

for i in range(6):
    a, n, c, k = rng.choice('HCPSX'), rng.randint(2, 9), rng.randint(3, 9), rng.randint(2, 5)

    def build(p, a=a, n=n, c=c, k=k):
        x = write(p, 72, 140, f'We choose {c}')
        x = script(p, x, 140, a, str(k), False)
        x = write(p, x, 140, ' ways, and the sample mean is ')
        x = script(p, x, 140, 'x', str(n), False)
        write(p, x, 140, ' here.')
    save(f'sub{i}', 'subscript', build, [f'{c}{a}_{k}', f'x_{n}'])

for i in range(6):
    top, bottom = rng.randint(11, 97), rng.randint(101, 997)

    def build(p, top=top, bottom=bottom):
        write(p, 72, 148, 'P(A) =')
        write(p, 132, 138, str(top))
        p.draw_line((122, 143), (168, 143))
        write(p, 130, 158, str(bottom))
    save(f'frac{i}', 'fraction', build, [f'({top})/({bottom})'])

for i in range(5):
    rows = [(n, rng.randint(10, 99), rng.randint(100, 999)) for n in ('Alpha', 'Bravo', 'Delta', 'Gamma')]
    ruled = i % 2 == 0

    def build(p, rows=rows, ruled=ruled):
        for r, row in enumerate([('Team', 'Score', 'Cost')] + rows):
            for c, cell in enumerate(row):
                write(p, 80 + 130 * c, 140 + 22 * r, str(cell))
        if ruled:
            for r in range(6):
                p.draw_line((72, 124 + 22 * r), (462, 124 + 22 * r))
            for c in range(4):
                p.draw_line((72 + 130 * c, 124), (72 + 130 * c, 234))
    save(f'table{i}', 'table row', build, [f'{n}|{a}|{b}' for n, a, b in rows])

for i, scan in enumerate([(2, 0, 0), (2, 3, 0), (1.5, 0, .35), (2, -4, .2), (1, 0, 0), (1.5, 2, .45)]):
    code, amount = rng.randint(10000, 99999), rng.randint(1000, 9999)

    def build(p, code=code, amount=amount):
        write(p, 72, 160, f'Reference number {code} was issued', size=14)
        write(p, 72, 184, f'with a total of {amount} dollars.', size=14)
    save(f'scan{i}', 'scanned number', build, [str(code), str(amount)], scan)

(out / 'truth.json').write_text(json.dumps(truth, indent=1), encoding='utf-8')
print(len(truth), 'pages,', sum(len(t['expected']) for t in truth), 'facts')
