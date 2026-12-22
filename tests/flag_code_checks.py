"""Every flag has a fixed code, wherever it is raised, and page text holds only the page's own words."""
import ast
from pathlib import Path
import json
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import conversion_metadata  # noqa: E402
import flagcodes  # noqa: E402
import pdf_pipeline  # noqa: E402

READERS = ('pdf_pipeline.py', 'office.py', 'sheets.py', 'legacy_office.py', 'convert.py', 'docx_reader.py', 'pptx_reader.py')


def reason_expressions(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if name == 'reasons.append':
                yield node.args[0]
            elif name == 'flag' and len(node.args) >= 2:
                yield node.args[1]
        elif isinstance(node, ast.Dict):
            yield from (v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == 'reason')


# A name or a lookup passes on a reason coded where it was made; anything written here must name its code.
for name in READERS:
    for node in reason_expressions(ast.parse((ROOT / name).read_text(encoding='utf-8'))):
        source = ast.unparse(node)
        written = isinstance(node, (ast.JoinedStr, ast.BinOp)) or isinstance(node, ast.Constant) or '.join(' in source
        if name == 'convert.py' and source == "'; '.join(p['reasons'])":
            continue  # carries its own 'codes' list
        assert not written or source.startswith('coded('), f'{name}:{node.lineno} flag without a code: {source}'

reason = flagcodes.coded('table', 'any wording')
assert reason == 'any wording' and json.loads(json.dumps([reason])) == ['any wording']
assert flagcodes.codes([reason, flagcodes.coded('table', 'other words'), 'plain']) == ['table', 'other']

folder = Path(tempfile.mkdtemp())
doc = pymupdf.open()
page = doc.new_page()
page.insert_text((72, 90), 'Body words only.')
page.draw_rect(pymupdf.Rect(72, 200, 300, 300))
doc.save(folder / 'in.pdf')
record = pdf_pipeline.extract_pdf(folder / 'in.pdf', folder / 'out')[0]
assert record['text'].strip() == 'Body words only.', record['text']
assert 'scan' in record['flags'], record
assert [d['message'] for d in record['flag_details']] == record['reasons']
assert all(d['code'] in flagcodes.CODES and d['page'] == 1 for d in record['flag_details'])
report = json.loads((folder / 'out' / 'report.json').read_text(encoding='utf-8'))['pages'][0]
assert report['flags'] == record['flags'] and report['flag_details'] == record['flag_details']
metadata = json.loads((folder / 'out' / 'conversion.json').read_text(encoding='utf-8'))
assert metadata['schema_version'] == conversion_metadata.SCHEMA_VERSION == 2

(folder / 'list').mkdir()
written = conversion_metadata.write_metadata(folder / 'list', folder / 'in.pdf', 'convert', 'x.md', 'flags',
                                             flags=[{'where': 'File', 'reason': flagcodes.coded('image', 'x'), 'view': None}])
assert written['flags'][0]['codes'] == ['image']
print('flag code checks passed')
