"""Bracket pieces and unread dot leaders do not reach the output as unreadable characters."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdf_pipeline  # noqa: E402
import textlayer  # noqa: E402

top, more, bottom = '\uf8eb', '\uf8ec', '\uf8ed'
assert textlayer.whole_brackets(f'A =\n{top}\n{more}\n{more}\n{bottom}\nx') == 'A =\n(\nx'
assert textlayer.whole_brackets('\uf8f1 x > 0\n\uf8f4\uf8f2\n- \uf8f4\n\uf8f3 0 else') == '{ x > 0\n 0 else'
assert textlayer.whole_brackets('a\n\n- b') == 'a\n\n- b'
assert pdf_pipeline.DOT_LEFTOVERS.sub('', '2015 \ufffd \ufffd') == '2015'
assert pdf_pipeline.DOT_LEFTOVERS.sub('', 'caf\ufffd au lait') == 'caf\ufffd au lait'
