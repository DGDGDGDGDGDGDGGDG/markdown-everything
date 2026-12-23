"""Wingdings arrows, Latin Modern math codes without a character map, and raised signs or bracketed steps."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for engine_pages
import engine_pages  # noqa: E402,F401
import pdfengine  # noqa: E402
import structure  # noqa: E402
import textlayer  # noqa: E402

assert textlayer.symbol_char(0xf0e0, 'ABCDEF+Wingdings') == '→'
assert textlayer.symbol_char(0xf0df, 'Wingdings') == '←'
assert textlayer.fix_text('Ag \uf0e0 Cl') == 'Ag → Cl'
assert textlayer.symbol_char(0xf0e0, 'Symbol') == '◊'  # the Symbol font's own sign on that code stays
assert textlayer.symbol_char(0xf0df, 'Wingdings 3') != '←'

assert pdfengine.tex_encoding('ABCDEF+LMMathSymbols10-Regular') == 'CMSY'
assert pdfengine.tex_encoding('LMMathItalic8-Regular') == 'CMMI'
assert pdfengine.tex_encoding('CMSY10')[:4] == 'CMSY'
assert pdfengine.TEX_CODES[pdfengine.tex_encoding('LMMathSymbols10-Regular')][0x1d] == '≫'

# A hyphen is left out: "e-" raised reads the same either way, and hyphens stand raised in ordinary text.
assert structure.CHARGE_OR_INDEX.search('Ag<sup>+</sup>(aq)')
assert structure.CHARGE_OR_INDEX.search('frame X<sup>(t) </sup>is')
assert not structure.CHARGE_OR_INDEX.search('word<sup>-</sup>')
assert not structure.CHARGE_OR_INDEX.search('the 1<sup>st</sup> case')
assert structure.CHARGE_OR_INDEX.search('Cl<sup>-</sup>(aq)')
print('sign and arrow checks passed')
