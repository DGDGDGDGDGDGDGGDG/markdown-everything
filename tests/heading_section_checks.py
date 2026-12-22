"""A PDF without bookmarks names its sections from the headings on its pages."""
from pathlib import Path
import json
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import headings  # noqa: E402
import pdf_pipeline  # noqa: E402

BODY = 'This sentence is ordinary body text that fills the line of the page.'


def convert(pages):
    folder = Path(tempfile.mkdtemp())
    doc = pymupdf.open()
    for lines in pages:
        page, y = doc.new_page(), 90
        for text, size, font in lines:
            page.insert_text((72, y), text, fontsize=size, fontname=font)
            y += size * 2.4
    doc.save(folder / 'in.pdf')
    records = pdf_pipeline.extract_pdf(folder / 'in.pdf', folder / 'out')
    report = json.loads((folder / 'out' / 'report.json').read_text(encoding='utf-8'))
    return records, report


body = [(BODY, 10, 'helv')] * 4
records, report = convert([
    [('A Study of Many Things', 18, 'hebo'), ('Abstract', 10, 'hebo'), *body, ('1 Introduction', 12, 'hebo'), *body],
    [*body, ('1.1 Earlier work', 10, 'hebo'), *body],
    [('2 Method', 12, 'hebo'), *body, ('Table 1. Results by group', 12, 'helv')],
])
assert [r['sections'] for r in records] == [
    [['Abstract'], ['1 Introduction']],
    [['1 Introduction'], ['1 Introduction', '1.1 Earlier work']],
    [['1 Introduction', '1.1 Earlier work'], ['2 Method']]], [r['sections'] for r in records]
assert records[2]['section'] == ['2 Method']
assert [p['section'] for p in report['pages']] == [r['section'] for r in records]
assert report['section_source'] == 'headings' and report['outline'] == []

records, report = convert([body, body])
assert report['section_source'] is None and all(r['sections'] == [] for r in records)

# a contents page lists the headings; the later ones are the sections
line = lambda text, size=10, bold=False: (text, size, bold, .5, 0)
prose = [line(BODY)] * 20
names = ['1 Scope', '2 Terms', '3 Duties']
listed = [line(name, 12, True) for name in names]
assert headings.outline([prose + listed] + [prose + [h] for h in listed]) == [
    (0, '1 Scope', 1), (0, '2 Terms', 2), (0, '3 Duties', 3)]
# capitals with a Roman number, at body size
assert headings.outline([prose + [line('III. FIELD EQUATIONS')]]) == [(0, 'III. FIELD EQUATIONS', 0)]

# slide titles are sections, even set no larger than the text; a repeated title is one section
slide = lambda title, size=11: [(title, size, False, .06, 1), ('A point made on this slide in a full line.', 11, False, .4, 2)]
assert headings.outline([slide('Resonance conditions', 14), slide('Further work'), slide('Further work'), slide('Summary:')],
                        slides=True) == [(0, 'Resonance conditions', 0), (0, 'Further work', 1), (0, 'Summary', 3)]

# a numbered bold heading over two lines of one block is one heading; "Net-" and "works" are one word
wrapped = lambda first, second: [(first, 12, True, .5, 3), (second, 12, True, .52, 3)]
assert headings.outline([prose + wrapped('3.1 Training with Batch-', 'Normalized Networks')]) == [
    (1, '3.1 Training with Batch-Normalized Networks', 0)]
assert headings.outline([prose + wrapped('3.2 Convolutional Net-', 'works')]) == [(1, '3.2 Convolutional Networks', 0)]
# an italic line numbered in two parts is a heading; an italic line without such a number is not
italic = lambda text: (text, 10, False, .5, 4, True)
assert headings.outline([prose + [italic('4.1. Event selection'), italic('Event selection')]]) == [(1, '4.1. Event selection', 0)]
# the signs of a formula do not disqualify a numbered bold heading
assert headings.outline([prose + [line('4. H → ZZ(∗) → 4ℓ channel', 10, True)]]) == [(0, '4. H → ZZ(∗) → 4ℓ channel', 0)]
