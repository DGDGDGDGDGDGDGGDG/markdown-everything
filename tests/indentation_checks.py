"""Conservative source indentation across sizes, spans and page layouts."""
import sys
import json
import subprocess
import tempfile
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import structure


def make(lines, size=12, literal=False, font='cour', rotate=0):
    document = pymupdf.open()
    page = document.new_page()
    for i, (indent, text) in enumerate(lines):
        x = 50 if literal else 50 + indent * size * .6
        page.insert_text((x, 100 + i * size * 1.6), ' ' * indent + text if literal else text,
                         fontname=font, fontsize=size, rotate=rotate)
    return document, page


example = [(0, 'def example():'), (4, 'if ready:'), (8, 'return value')]
expected = 'def example():\n    if ready:\n        return value'
for size in (8, 12, 24):
    for literal in (False, True):
        document, page = make(example, size, literal)
        assert structure.indented_source_blocks(page) == [expected]

document, page = make([(0, 'root'), (0, '|    |--- templates')], literal=True)
assert structure.indented_source_blocks(page) == ['root\n|    |--- templates']
document, page = make(example, font='helv')
assert structure.indented_source_blocks(page) == []
document, page = make(example, rotate=90)
assert structure.indented_source_blocks(page) == []
document, page = make([(0, 'only one line')])
assert structure.indented_source_blocks(page) == []

# Non-grid origin must not be rounded into apparently exact source code.
document, page = make([(0, 'first'), (4.5, 'second')])
assert structure.indented_source_blocks(page) == []

# A prose interruption cannot join unrelated code examples.
document, page = make([(0, 'one'), (4, 'two')])
page.insert_text((50, 150), 'Prose interruption', fontname='helv', fontsize=12)
page.insert_text((50, 170), 'three', fontname='cour', fontsize=12)
page.insert_text((78.8, 190), 'four', fontname='cour', fontsize=12)
assert structure.indented_source_blocks(page) == ['one\n    two', 'three\n    four']

# A far-away second column is a separate excerpt, never a giant indentation.
document, page = make([(0, 'left'), (4, 'left child')])
page.insert_text((350, 100), 'right', fontname='cour', fontsize=12)
page.insert_text((378.8, 119.2), 'right child', fontname='cour', fontsize=12)
assert structure.indented_source_blocks(page) == ['left\n    left child', 'right\n    right child']

# Separate whitespace-only PDF lines can carry the tab before positioned text.
document = pymupdf.open()
page = document.new_page()
for x,y,text in [(50,100,'items = ['),(50,119.2,' '),(69.44,119.2,'1,'),(50,138.4,']')]:
    page.insert_text((x,y),text,fontname='cour',fontsize=12)
assert structure.indented_source_blocks(page) == ['items = [\n   1,\n]']

# Actual conversion must keep a source backtick sequence inside a longer fence.
root = Path(__file__).resolve().parents[1]
(root / 'tmp').mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=root / 'tmp') as scratch:
    scratch = Path(scratch)
    document, page = make([(0, 'value = "```"'), (4, 'if ready:'), (8, 'return value')])
    document.save(scratch / 'source.pdf')
    subprocess.run([sys.executable, str(root / 'pdf_pipeline.py'), str(scratch / 'source.pdf'), str(scratch / 'out')], check=True, capture_output=True)
    record = json.loads((scratch / 'out/pages.json').read_text())[0]
    assert '\n````\nvalue = "```"\n    if ready:\n        return value\n````\n' in record['markdown']
    assert 'leading spacing estimated' in record['markdown']
    assert 'Supplemental monospaced' not in record['text']
print('pass font-relative/literal indentation, trees, prose, columns, rotation and non-grid refusal')
