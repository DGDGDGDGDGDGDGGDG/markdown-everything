"""Characters PDFium could not name, read from the font itself.

A subsetted font that carries no usable character map (several PDF writers renumber the glyphs of TeX's fonts, and some
charts keep only part of the map) arrives from PDFium as U+FFFD. The page's content is read once more with pdfminer,
which keeps the font's own codes, and each unnamed character is given the glyph its code stands for: through the
font's encoding, or through the glyph names written in the font program. A character that cannot be named stays as it is.
"""
import io
import re

from pdfminer.glyphlist import glyphname2unicode
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.converter import PDFLayoutAnalyzer
from pdfminer.pdftypes import resolve1, stream_value

# TeX's large-symbol font in its usual order; the converter reads these as codes (structure.CMEX)
CMEX_NAMES = (
    'parenleftbig parenrightbig bracketleftbig bracketrightbig floorleftbig floorrightbig ceilingleftbig ceilingrightbig '
    'braceleftbig bracerightbig angbracketleftbig angbracketrightbig vextendsingle vextenddouble slashbig backslashbig '
    'parenleftBig parenrightBig parenleftbigg parenrightbigg bracketleftbigg bracketrightbigg floorleftbigg floorrightbigg '
    'ceilingleftbigg ceilingrightbigg braceleftbigg bracerightbigg angbracketleftbigg angbracketrightbigg slashbigg backslashbigg '
    'parenleftBigg parenrightBigg bracketleftBigg bracketrightBigg floorleftBigg floorrightBigg ceilingleftBigg ceilingrightBigg '
    'braceleftBigg bracerightBigg angbracketleftBigg angbracketrightBigg slashBigg backslashBigg slashBig backslashBig '
    'parenlefttp parenrighttp bracketlefttp bracketrighttp bracketleftbt bracketrightbt bracketleftex bracketrightex '
    'bracelefttp bracerighttp braceleftbt bracerightbt braceleftmid bracerightmid braceex arrowvertex '
    'parenleftbt parenrightbt parenleftex parenrightex angbracketleftBig angbracketrightBig unionsqtext unionsqdisplay '
    'contintegraltext contintegraldisplay circledottext circledotdisplay circleplustext circleplusdisplay circlemultiplytext circlemultiplydisplay '
    'summationtext producttext integraltext uniontext intersectiontext unionmultitext logicalandtext logicalortext '
    'summationdisplay productdisplay integraldisplay uniondisplay intersectiondisplay unionmultidisplay logicalanddisplay logicalordisplay '
    'coproducttext coproductdisplay hatwide hatwider hatwidest tildewide tildewider tildewidest '
    'bracketleftBig bracketrightBig floorleftBig floorrightBig ceilingleftBig ceilingrightBig braceleftBig bracerightBig '
    'radicalbig radicalBig radicalbigg radicalBigg radicalbt radicalvertex radicaltp radicalvertexalt').split()
CMEX_CODE = {name: code for code, name in enumerate(CMEX_NAMES)}

# glyph names TeX's fonts use that the Adobe list does not know
TEX_GLYPHS = {
    'star': '⋆', 'arrowright': '→', 'arrowleft': '←', 'minus': '−', 'periodcentered': '·', 'asteriskmath': '∗', 'circlecopyrt': '©',
    'lessequal': '≤', 'greaterequal': '≥', 'similar': '∼', 'approxequal': '≈', 'propersubset': '⊂', 'reflexsubset': '⊆',
    'element': '∈', 'universal': '∀', 'existential': '∃', 'nabla': '∇', 'partialdiff': '∂', 'bar': '|', 'braceleft': '{',
    'bracketleft': '[', 'braceright': '}', 'bracketright': ']', 'bardbl': '‖', 'bracketleftbig': '[', 'angbracketleft': '⟨',
    'angbracketright': '⟩', 'follows': '≻', 'precedes': '≺', 'equivasymptotic': '≍', 'multiply': '×', 'plusminus': '±',
    'circlemultiply': '⊗', 'circleplus': '⊕', 'logicaland': '∧', 'logicalor': '∨', 'union': '∪', 'intersection': '∩',
    'arrowboth': '↔', 'arrowdblright': '⇒', 'arrowdblleft': '⇐', 'arrowdblboth': '⇔', 'infinity': '∞', 'emptyset': '∅',
    'latticetop': '⊤', 'dagger': '†', 'daggerdbl': '‡', 'section': '§', 'bullet': '•', 'openbullet': '∘', 'circlecopyrt': '©',
    'prime': '′', 'ellipsis': '…', 'ell': 'ℓ', 'weierstrass': '℘', 'dotlessi': 'ı', 'dotlessj': 'ȷ', 'epsilon1': 'ϵ',
    'theta1': 'ϑ', 'rho1': 'ϱ', 'sigma1': 'ς', 'phi1': 'ϕ', 'omega1': 'ϖ', 'pi1': 'ϖ', 'vector': '⃗',
}
NAME_ENTRY = re.compile(rb'dup\s+(\d+)\s*/(\S+)\s+put')
BAD = ('\ufffd', '')


def glyph_char(name, math_large):
    """The character a glyph name stands for ('' when unknown)."""
    if math_large and name in CMEX_CODE:
        return chr(CMEX_CODE[name])
    if name in TEX_GLYPHS:
        return TEX_GLYPHS[name]
    found = glyphname2unicode.get(name)
    if found:
        return found
    match = re.fullmatch(r'uni([0-9A-Fa-f]{4})', name)
    return chr(int(match.group(1), 16)) if match else ''


def built_in_names(font):
    """{code: glyph name} written in the head of a Type 1 font program."""
    try:
        stream = stream_value(font.descriptor.get('FontFile'))
        data = stream.get_data()
        head = data[:int(resolve1(stream.attrs.get('Length1', len(data))))]
    except Exception:
        return {}
    return {int(code): name.decode('latin1') for code, name in NAME_ENTRY.findall(head)}


class Recorder(PDFLayoutAnalyzer):
    def __init__(self, manager):
        super().__init__(manager, 0)
        self.seen = []
        self.names = {}

    def render_char(self, matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate):
        self.seen.append((font, matrix[4], matrix[5], cid))
        return super().render_char(matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate)  # its width moves the pen


# The ligature codes of TeX's text encoding (T1), which its bitmap fonts often leave out of the character map.
T1_LIGATURES = {27: '\ufb00', 28: '\ufb01', 29: '\ufb02', 30: '\ufb03', 31: '\ufb04'}


def bitmap_letter(font, cid):
    """A Type 3 font's code that its character map gives as a control character or not at all: the letter its
    encoding names, or the ligature TeX puts on that code; '' for anything else."""
    letter = getattr(font, 'cid2unicode', {}).get(cid, '')
    if len(letter) == 1 and letter.isascii() and letter.isalpha():
        return letter
    return T1_LIGATURES.get(cid, '')


def char_for(recorder, font, cid):
    """What a code of a font stands for, '' when it cannot be told."""
    try:
        text = font.to_unichr(cid)
    except Exception:
        text = ''
    if type(font).__name__ == 'PDFType3Font' and (not text or text < ' '):
        return bitmap_letter(font, cid)
    if text and text not in BAD and not text.startswith('(cid'):
        return text
    base = str(getattr(font, 'basefont', '') or '')
    names = recorder.names.setdefault(id(font), built_in_names(font) if hasattr(font, 'descriptor') else {})
    name = names.get(cid)
    return glyph_char(name, 'CMEX' in base.upper()) if name else ''


def recovered(page_object, rotated=0):
    """[(font base name, x, y, text)] in the page's user space (origin at the media box corner) for a pdfminer page."""
    if rotated or getattr(page_object, 'rotate', 0) % 360:
        return []
    manager = PDFResourceManager()
    recorder = Recorder(manager)
    try:
        PDFPageInterpreter(manager, recorder).process_page(page_object)
    except Exception:
        return []
    mx, my = page_object.mediabox[0], page_object.mediabox[1]
    found = []
    for font, x, y, cid in recorder.seen:
        text = char_for(recorder, font, cid)
        if text:
            found.append((str(getattr(font, 'basefont', None) or '').split('+')[-1], x + mx, y + my, text))
    return found
