"""Make one-page PDFs where layout or styling carries meaning, then run the pipeline."""
import json, subprocess, sys
from pathlib import Path
import pymupdf

pipeline, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
FILL = 'The tutorial group meets every week to discuss the assigned reading and prepare short answers together.'


def text(page, x, y, s, **kw):
    page.insert_text((x, y), s, fontsize=kw.pop('size', 11), **kw)


def colour(p):
    text(p, 72, 110, 'Options shown in red are incorrect.')
    for i, (s, c) in enumerate([('A. Use a stack', (0, 0, 0)), ('B. Use a queue', (1, 0, 0)), ('C. Use a heap', (1, 0, 0))]):
        text(p, 72, 140 + 20 * i, s, color=c)


def bold(p):
    text(p, 72, 110, 'The correct answer is printed in bold.')
    for i, (s, f) in enumerate([('A. Coupling is high', 'helv'), ('B. Cohesion is high', 'hebo'), ('C. Both are low', 'helv')]):
        text(p, 72, 140 + 20 * i, s, fontname=f)


def table_gaps(p):
    for r, row in enumerate([('Name', 'Mon', 'Tue', 'Wed'), ('Alice', 'yes', '', ''), ('Bob', '', 'yes', ''), ('Carol', '', '', 'yes')]):
        for c, cell in enumerate(row):
            if cell:
                text(p, 72 + 90 * c, 130 + 20 * r, cell)


def code_indent(p):
    for i, (indent, s) in enumerate([(0, 'for x in items:'), (1, 'if x > 0:'), (2, 'total += x'), (1, 'count += 1'), (0, 'print(total, count)')]):
        text(p, 72 + 28 * indent, 130 + 16 * i, s, fontname='cour')


def outline_indent(p):
    for i, (indent, s) in enumerate([(0, 'Customer'), (1, 'Order'), (2, 'Payment'), (1, 'Address'), (0, 'Supplier'), (1, 'Invoice')]):
        text(p, 72 + 36 * indent, 130 + 18 * i, s)


def columns(p):
    for i, (a, b) in enumerate([('Advantages of agile:', 'Advantages of waterfall:'), ('fast feedback from users', 'clear fixed milestones'), ('cheap to change direction', 'easy to audit progress')]):
        text(p, 72, 130 + 18 * i, a)
        text(p, 330, 130 + 18 * i, b)


def tree(p):
    for x, y, s in [(280, 130, 'Manager'), (170, 180, 'Designer'), (390, 180, 'Developer'), (120, 230, 'Intern'), (230, 230, 'Tester')]:
        text(p, x, y, s)


def hidden(p):
    text(p, 72, 130, 'The price is 40 dollars.')
    text(p, 72, 150, 'The price is 90 dollars.', color=(1, 1, 1))


def tick(p):
    text(p, 90, 130, 'Option one')
    text(p, 90, 150, 'Option two')
    p.draw_line((72, 147), (76, 152))
    p.draw_line((76, 152), (84, 141))


def superscript(p):
    text(p, 72, 130, 'The area grows as n')
    text(p, 176, 125, '2', size=7)
    text(p, 182, 130, ' as the side grows.')


def arrow(p):
    text(p, 72, 130, 'Draft')
    text(p, 130, 130, 'Review')
    p.draw_line((102, 126), (122, 126))
    p.draw_line((117, 123), (122, 126))
    p.draw_line((117, 129), (122, 126))


def small_print(p):
    text(p, 72, 130, 'Deadline is 5 December, late penalty 20 percent per day.', size=3)


def plain(p):
    for i in range(8):
        text(p, 72, 130 + 18 * i, f'Paragraph line {i + 1} describes an ordinary point about software projects.')


def plain_bold_heading(p):
    text(p, 72, 110, 'Learning outcomes', fontname='hebo', size=16)
    for i in range(5):
        text(p, 72, 140 + 18 * i, f'Outcome {i + 1}: explain an ordinary idea from the lecture in your own words.')


cases = [colour, bold, table_gaps, code_indent, outline_indent, columns, tree, hidden, tick,
         superscript, arrow, small_print, plain, plain_bold_heading]
results = []
for case in cases:
    doc = pymupdf.open()
    page = doc.new_page()
    text(page, 72, 80, FILL, size=9)
    case(page)
    path = out / f'{case.__name__}.pdf'
    doc.save(path)
    folder = out / case.__name__
    subprocess.run([sys.executable, str(pipeline), str(path), str(folder)], check=True, capture_output=True)
    record = json.loads((folder / 'report.json').read_text(encoding='utf-8'))['pages'][0]
    results.append((case.__name__, record['reasons']))
    print(f"=== {case.__name__}: {'FLAGGED ' + '; '.join(record['reasons']) if record['reasons'] else 'not flagged'}")
    if not record['reasons']:
        print((folder / 'extracted.md').read_text(encoding='utf-8').split(FILL)[-1].strip())
