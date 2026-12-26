"""The PDF functions the converter needs, built on permissively licensed libraries.

PDFium (pypdfium2) reads page objects and text, renders and writes pages; pdfminer.six reads the
document catalogue (annotations, form fields, links, layers); pdfplumber's line-based table finder
finds tables. All positions are in page space: the page as displayed, origin top left, y downwards.
"""
import bisect
import ctypes
import getpass
import marshal
import math
import os
import re
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from pdfminer.fontmetrics import FONT_METRICS
from pdfminer.pdfdocument import PDFDocument as CatalogDocument
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import resolve1
from pdfminer.psparser import PSLiteral
from pdfminer.utils import decode_text
from PIL import Image

import glyphcodes
import pdftext
import textlayer
from pdfgeometry import Matrix, Point, Rect

TEXT_FONT_SUPERSCRIPT = 1
TEXT_FONT_MONOSPACED = 8
TEXT_FONT_BOLD = 16
PDF_WIDGET_TYPE_BUTTON, PDF_WIDGET_TYPE_CHECKBOX, PDF_WIDGET_TYPE_COMBOBOX = 1, 2, 3
PDF_WIDGET_TYPE_LISTBOX, PDF_WIDGET_TYPE_RADIOBUTTON, PDF_WIDGET_TYPE_SIGNATURE, PDF_WIDGET_TYPE_TEXT = 4, 5, 6, 7

LIGATURES = {0xfb00: 'ff', 0xfb01: 'fi', 0xfb02: 'fl', 0xfb03: 'ffi', 0xfb04: 'ffl', 0xfb05: 'st', 0xfb06: 'st'}


class FileDataError(RuntimeError):
    pass


class EmptyFileError(FileDataError):
    pass


# TeX's math fonts often carry no character map, so PDFium hands back the code in the font. These are the codes
# below 32 of TeX's math italic (OML) and symbol (OMS) encodings.
TEX_CODES = {
    'CMMI': 'ΓΔΘΛΞΠΣΥΦΨΩαβγδϵζηθικλμνξπρστυφχ',
    'CMSY': '−·×∗÷⋄±∓⊕⊖⊗⊘⊙○∘∙≍≡⊆⊇≤≥⪯⪰∼≈⊂⊃≪≫≺≻',
}


# The same two encodings above 32: signs that stand on the codes of digits and punctuation. Only codes these fonts
# have no such character for are listed, so a font that does carry a character map is left as it reads.
TEX_HIGH_CODES = {
    'CMMI': {'!': 'ω', '"': 'ε', '#': 'ϑ', '%': 'ϱ', "'": 'φ', '@': '∂', '`': 'ℓ'},
    'CMSY': {'!': '→', '$': '↔', "'": '≃', '(': '⇐', ')': '⇒', '0': '′', '1': '∞', '2': '∈', '3': '∋', '8': '∀',
             '9': '∃', ':': '¬', ';': '∅', '?': '⊥', 'r': '∇'},
}
TEX_HIGH_CODES['CMBS'] = TEX_HIGH_CODES['CMSY']


def tex_encoding(font):
    """The Computer Modern encoding a TeX math font uses, by its name; Latin Modern copies of the two share them."""
    name = font.split('+')[-1]
    if name.startswith('LMMathSymbols'):
        return 'CMSY'
    if name.startswith('LMMathItalic'):
        return 'CMMI'
    return font[:4]


# One typesetter's math set (fonts named AdvP + six hex digits) puts brackets, plus and equals on other codes.
PI_FONT = re.compile(r'(?:[A-Z]{6}\+)?AdvP[0-9A-F]{6}$')
PI_CODES = {'ð': '(', 'Þ': ')', 'þ': '+', '¼': '='}
BAR_PI_FONT = re.compile(r'(?:[A-Z]{6}\+)?AdvP4C4E74$')  # the set's sign font with the vertical bar on the code of "j"
# TeX's symbol font has no small letters: without a character map, its delimiters arrive as the letters on their codes.
CMSY_FONT = re.compile(r'(?:[A-Z]{6}\+)?(?:CMSY|CMBSY|cmsy)\d*$')
CMSY_CODES = {'f': '{', 'g': '}', 'h': '⟨', 'i': '⟩', 'j': '|', 'k': '‖'}
# The same typesetter's italic text font (AdvTT + eight hex digits + .I) carries the slash on the code of the equals sign;
# its equals signs are all in the math set above, and the slash is half an em wide where an equals sign is three quarters.
SLASH_FONT = re.compile(r'(?:[A-Z]{6}\+)?AdvTT[0-9a-f]{8}\.I$')


# The US government printer's sign font (BGsddV) carries the plus and minus of signed figures on the codes of ∂ and ¥.
GPO_FONT = re.compile(r'(?:[A-Z]{6}\+)?BGsddV\d*$')
GPO_CODES = {'∂': '+', '¥': '−'}

# One textbook typesetter's sign fonts (names end in 2k) put signs and Greek on the codes of digits and letters.
PUBLISHER_FONT = re.compile(r'(?:[A-Z]{6}\+)?(Optr2k|Grk2k|Rads2K|PBB2k|ISUIP2k)$')
PUBLISHER_CODES = {
    'Optr2k': {'1': '+', '2': '−', '3': '×', '5': '=', 'L': '≈'},
    'Grk2k': dict(zip('abdelmpqrst', 'αβδελμπθρστ')),
    'Rads2K': {'1': '√'},
    'PBB2k': {'a': '(', 'b': ')'},
    'ISUIP2k': {'a': '∑'},
}


TRANSPOSE_FONT = re.compile(r'(?:^|\+)(?:CMSY|txsys)', re.IGNORECASE)


# Ascender and descender of the standard fonts a PDF may name without embedding them.
STANDARD_METRICS = {
    'Helvetica': (1.075, -.299), 'Helvetica-Bold': (1.07, -.307), 'Helvetica-Oblique': (1.07, -.284),
    'Helvetica-BoldOblique': (1.073, -.309), 'Times-Roman': (1.053, -.281), 'Times-Bold': (1.044, -.341),
    'Times-Italic': (.951, -.27), 'Times-BoldItalic': (.972, -.324), 'Courier': (.932, -.317),
    'Courier-Bold': (1.007, -.393), 'Courier-Oblique': (.92, -.317), 'Courier-BoldOblique': (.997, -.393),
    'Symbol': (1.01, -.293), 'ZapfDingbats': (.819, -.144),
}


def _standard_name(name):
    """The standard font that stands in for a named one."""
    if name in STANDARD_METRICS:
        return name
    low = name.casefold()
    bold, slant = 'bold' in low, 'italic' in low or 'oblique' in low
    if low.startswith(('arial', 'helvetica')):
        style = ('Bold' if bold else '') + ('Oblique' if slant else '')
        return f'Helvetica-{style}' if style else 'Helvetica'
    if low.startswith('courier'):
        style = ('Bold' if bold else '') + ('Oblique' if slant else '')
        return f'Courier-{style}' if style else 'Courier'
    style = ('Bold' if bold else '') + ('Italic' if slant else '')
    return f'Times-{style}' if style else 'Times-Roman'


def open(source=None, *args, stream=None, password=None, **kwargs):  # noqa: A001 - callers write pdfengine.open(path)
    if source == 'pdf' and args:
        stream = args[0]
        source = None
    return Document(source, stream, password)


def _text(value):
    value = resolve1(value)
    if isinstance(value, bytes):
        return decode_text(value)
    if isinstance(value, PSLiteral):
        return str(value.name)
    return '' if value is None else str(value)


class PasswordError(ValueError):
    """A protected PDF that was given no password, or the wrong one."""


PASSWORD_NEEDED = ('PDF is password protected; run `convert` or `pdf` with --password-env NAME '
                   '(an environment variable holding the password), or supply an unlocked copy.')
PASSWORD_WRONG = 'The password does not open this PDF.'


def add_password_option(parser):
    parser.add_argument('--password-env', metavar='NAME',
                        help='environment variable holding the password of a protected PDF '
                             '(without it, a terminal asks)')


def password_from_env(parser, name):
    """The password held in the named environment variable, or None when no name was given."""
    if name is None:
        return None
    if name not in os.environ:
        parser.error(f'--password-env: the environment variable {name!r} is not set')
    return os.environ[name]


def with_password_prompt(run, password, name):
    """run(password); if the file needs one, none was given and there is a terminal, ask once and run again."""
    try:
        return run(password)
    except PasswordError:
        if password is not None or sys.stdin is None or not sys.stdin.isatty():
            raise
        try:
            typed = getpass.getpass(f'Password for {name}: ')
        except (EOFError, KeyboardInterrupt):
            typed = ''
        if not typed:
            raise
        return run(typed)


TALL = frozenset('bdfhklABCDEFGHIJKLMNOPRSTUVWXYZ0123456789')


def _size_by_ink(result, tiny):
    """Give each glyph of a bitmap font the size and width its outline shows, in place of the stated ones.

    The size is taken per font from how far its tall letters rise above the baseline; a letter is as wide as the step
    to the next one when that step is no more than a letter's own width, so that a word space stays a space."""
    rise = {}
    for index, face in tiny:
        char = result[index][0]
        rise.setdefault(face, []).append((char.c in TALL, char.y - char.ink[1]))
    sizes = {}
    for face, found in rise.items():
        tall = sorted(height for is_tall, height in found if is_tall)
        sizes[face] = tall[len(tall) // 2] / .69 if tall else max(height for _, height in found) / .69
    for index, face in tiny:
        old, mode, sequence = result[index]
        size = max(sizes[face], 1.0)
        width = max(old.ink[2] - old.x, 0) + .08 * size
        if index + 1 < len(result):
            after = result[index + 1][0]
            step = after.x - old.x
            if abs(after.y - old.y) < .2 * size and 0 < step <= width + .14 * size:
                width = step
        char = pdftext.Char(old.c, old.origin, width, size, old.font, old.flags, old.color, old.dir, .75, -.25, old.wmode)
        char.object, char.ink = old.object, old.ink
        result[index] = (char, mode, sequence)


def _split_ligatures(result, named):
    """A ligature just named becomes its letters, sharing its width, as a ligature PDFium names does."""
    named = {id(char) for char in named if len(char.c) == 1 and ord(char.c) in LIGATURES}
    if not named:
        return
    split = []
    for item in result:
        old, mode, sequence = item
        if id(old) not in named:
            split.append(item)
            continue
        letters = LIGATURES[ord(old.c)]
        step = old.advance / len(letters)
        for n, letter in enumerate(letters):
            start = (old.x + old.dir[0] * step * n, old.y + old.dir[1] * step * n)
            char = pdftext.Char(letter, start, step, old.size, old.font, old.flags, old.color, old.dir, old.ascender,
                                old.descender, old.wmode)
            char.object = old.object
            split.append((char, mode, sequence))
    result[:] = split


class Document:
    def __init__(self, source=None, stream=None, password=None):
        self.needs_pass = False
        self.wrong_password = False
        self.password = password
        self.restricted = False  # encrypted for permissions only: opens without a password
        self.is_repaired = False
        self._catalog = None
        self._pages = {}
        self._path = None
        self._data = None
        if stream is not None:
            self._data = bytes(stream)
        elif source is not None:
            self._path = Path(source)
            if not self._path.exists():
                raise FileNotFoundError(f"no such file: '{source}'")
            if not self._path.is_file():
                raise FileDataError(f"'{source}' is not a file")
            self._data = self._path.read_bytes()
        if self._data is None:
            self.pdf = pdfium.PdfDocument.new()
            return
        if not self._data:
            raise EmptyFileError('cannot open empty file')
        try:
            self.pdf = pdfium.PdfDocument(self._data, password=password)
        except pdfium.PdfiumError as exc:
            if 'password' in str(exc).lower():
                self.needs_pass, self.pdf = True, None
                self.wrong_password = password is not None
                return
            raise FileDataError(f'cannot open document: {exc}') from None
        self.restricted = raw.FPDF_GetSecurityHandlerRevision(self.pdf) != -1 and not password
        self.is_repaired = self._damaged()
        if not self.is_repaired and self.pdf.get_formtype():
            self.pdf.init_forms()

    def _damaged(self):
        """True when the cross-reference table cannot be read as written."""
        import io
        try:
            CatalogDocument(PDFParser(io.BytesIO(self._data)), self.password or '', fallback=False)
        except Exception as exc:
            return 'Encrypt' not in type(exc).__name__ and 'Password' not in type(exc).__name__
        return False

    def outline(self, limit=2000):
        """[(level, title, page index)] from the bookmarks; [] when there are none or they cannot be read.

        Entries with no title or no page in this document are left out, and at most `limit` are kept."""
        found = []
        if self.pdf is None:
            return found
        try:
            for item in self.pdf.get_toc():
                target = item.get_dest()
                index = target.get_index() if target is not None else None
                title = ' '.join(item.get_title().split())
                if title and index is not None and 0 <= index < len(self.pdf):
                    found.append((item.level, title, index))
                    if len(found) >= limit:
                        break
        except Exception:  # damaged bookmarks must not lose the document
            return []
        return found

    # -- catalogue ---------------------------------------------------------------------------------------
    @property
    def catalog(self):
        if self._catalog is None:
            import io
            self._catalog = False
            if self._data is not None:
                try:
                    document = CatalogDocument(PDFParser(io.BytesIO(self._data)), self.password or '')
                    from pdfminer.pdfpage import PDFPage
                    self._catalog = (document, list(PDFPage.create_pages(document)))
                except Exception as exc:  # reported by the caller that needed it
                    self._catalog = exc
        return self._catalog

    def _require_catalog(self):
        found = self.catalog
        if isinstance(found, Exception):
            raise RuntimeError(f'document structure unreadable: {found}')
        return found

    def get_ocgs(self):
        if not self.catalog or isinstance(self.catalog, Exception):
            return {}
        properties = resolve1(self.catalog[0].catalog.get('OCProperties'))
        if not properties:
            return {}
        off = {getattr(ref, 'objid', None) for ref in resolve1(resolve1(properties.get('D', {})).get('OFF')) or []}
        result = {}
        for ref in resolve1(properties.get('OCGs')) or []:
            group = resolve1(ref)
            number = getattr(ref, 'objid', len(result) + 1)
            result[number] = {'name': _text(group.get('Name')), 'on': number not in off}
        return result

    def hidden_layers(self):
        return {v['name'] for v in self.get_ocgs().values() if not v['on']}

    def embfile_count(self):
        return raw.FPDFDoc_GetAttachmentCount(self.pdf)

    def embfile_info(self, index):
        attachment = raw.FPDFDoc_GetAttachment(self.pdf, index)
        length = raw.FPDFAttachment_GetName(attachment, None, 0)
        buffer = ctypes.create_string_buffer(length or 2)
        raw.FPDFAttachment_GetName(attachment, ctypes.cast(buffer, ctypes.POINTER(raw.FPDF_WCHAR)), length)
        name = buffer.raw[:max(length - 2, 0)].decode('utf-16-le', 'replace')
        size = ctypes.c_ulong()
        raw.FPDFAttachment_GetFile(attachment, None, 0, size)
        return {'name': name, 'filename': name, 'ufilename': name, 'desc': '', 'size': size.value}

    # -- pages -------------------------------------------------------------------------------------------
    @property
    def page_count(self):
        return 0 if self.pdf is None else len(self.pdf)

    def __len__(self):
        return self.page_count

    def __getitem__(self, index):
        if index < 0:
            index += self.page_count
        if not 0 <= index < self.page_count:
            raise IndexError(f'page {index} not in document')
        if index not in self._pages:
            self._pages[index] = Page(self, index)
        return self._pages[index]

    def __iter__(self):
        return (self[i] for i in range(self.page_count))

    def insert_pdf(self, source, from_page=0, to_page=-1):
        last = source.page_count - 1 if to_page < 0 else to_page
        for index in range(from_page, last + 1):
            at = len(self.pdf)
            self.pdf.import_pages(source.pdf, [index])
            original = source._pages.get(index)
            if original is not None and original._flattened:
                _flatten(self.pdf, at, original)

    def new_page(self, width=595, height=842):
        self.pdf.new_page(width, height).close()
        return self[len(self.pdf) - 1]

    def save(self, target):
        self.pdf.save(str(target))

    def close(self):
        for page in self._pages.values():
            page._close()
        self._pages = {}
        if self.pdf is not None:
            self.pdf.close()
            self.pdf = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _flatten(pdf, index, original):
    """Turn a copied page so that it needs no /Rotate and looks the same."""
    page = pdf[index]
    width, height = original.rect.width, original.rect.height
    a, b, c, d, e, f = original._to_page
    matrix = raw.FS_MATRIX(a, -b, c, -d, e, height - f)
    clip = raw.FS_RECTF(0, height, width, 0)
    raw.FPDFPage_TransFormWithClip(page, matrix, clip)
    raw.FPDFPage_SetMediaBox(page, 0, 0, width, height)
    raw.FPDFPage_SetCropBox(page, 0, 0, width, height)
    raw.FPDFPage_SetRotation(page, 0)
    page.close()


class _Pixmap:
    def __init__(self, image):
        self.image = image
        self.width, self.height = image.size

    @property
    def samples(self):
        return self.image.tobytes()

    def save(self, target):
        self.image.save(str(target))


class _Annotation:
    def __init__(self, kind, content):
        self.type = (0, kind)
        self.info = {'content': content}


class _Widget:
    def __init__(self, kind, name, value):
        self.field_type, self.field_name, self.field_value = kind, name, value


class _Table:
    def __init__(self, table):
        self.bbox = table.bbox
        self.cells = table.cells
        self.rows = table.rows
        self.row_count = len(table.rows)
        self._table = table

    def extract(self):
        return self._table.extract()


def rule_image(box):
    """True for a picture that is a rule: under a point thick and at least two points long."""
    width, height = box[2] - box[0], box[3] - box[1]
    return min(width, height) <= 1 and max(width, height) >= 2


class Page:
    def __init__(self, document, index):
        self.parent, self.number = document, index
        self.page = document.pdf[index]
        self.rotation = self.page.get_rotation()
        self._turn = self.rotation
        self._flattened = False
        self._canvas = None
        self._reset()

    def _reset(self):
        """Work out the page box and the mapping from PDF user space to page space."""
        box = self.page.get_mediabox()
        crop = self.page.get_cropbox() or box
        x0, y0 = max(min(crop[0], crop[2]), min(box[0], box[2])), max(min(crop[1], crop[3]), min(box[1], box[3]))
        x1, y1 = min(max(crop[0], crop[2]), max(box[0], box[2])), min(max(crop[1], crop[3]), max(box[1], box[3]))
        if x1 <= x0 or y1 <= y0:
            x0, y0, x1, y1 = box
        width, height = x1 - x0, y1 - y0
        turn = self._turn % 360
        self._to_page = {0: Matrix(1, 0, 0, -1, -x0, y1), 90: Matrix(0, 1, 1, 0, -y0, -x0),
                         180: Matrix(-1, 0, 0, 1, x1, -y0), 270: Matrix(0, -1, -1, 0, y1, x1)}[turn]
        self.rect = Rect(0, 0, height, width) if turn in (90, 270) else Rect(0, 0, width, height)
        self._objects = self._textchars = self._blocks = self._drawings = None
        self._grouped = {}  # what get_text has built from the blocks, so that a repeat call need not build it again

    def _close(self):
        if self._textchars is not None:
            self._textchars = None
        self.page.close()

    def set_rotation(self, degrees):
        self.page.set_rotation(degrees % 360)
        self.rotation = self._turn = degrees % 360
        self._reset()

    def turn(self, degrees):
        """Turn the page clockwise from how it is shown now, keeping any rotation the file gave it."""
        self.set_rotation(self._turn + degrees)

    def remove_rotation(self):
        """Keep the displayed appearance but report no rotation; positions are already in page space."""
        self.rotation = 0
        self._flattened = self._flattened or bool(self._turn)

    # -- page objects ------------------------------------------------------------------------------------
    def _walk(self):
        """(kind, object, matrix to user space, sequence number) for every object that shows, forms opened."""
        if self._objects is not None:
            return self._objects
        hidden = self.parent.hidden_layers()
        found, sequence = [], 0

        def walk(count, get, outer, depth):
            nonlocal sequence
            for i in range(count):
                obj = get(i)
                if not obj or (hidden and _layer(obj) in hidden):
                    continue
                kind = raw.FPDFPageObj_GetType(obj)
                matrix = raw.FS_MATRIX()
                raw.FPDFPageObj_GetMatrix(obj, matrix)
                own = Matrix(matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f)
                if kind == raw.FPDF_PAGEOBJ_FORM:
                    if depth < 12:
                        walk(raw.FPDFFormObj_CountObjects(obj), lambda j, o=obj: raw.FPDFFormObj_GetObject(o, j),
                             _compose(own, outer), depth + 1)
                    continue
                found.append((kind, obj, _compose(own, outer), sequence))
                sequence += 1
                if kind == raw.FPDF_PAGEOBJ_PATH:  # a path that is filled and stroked paints twice
                    fill, stroke = ctypes.c_int(), raw.FPDF_BOOL()
                    raw.FPDFPath_GetDrawMode(obj, fill, stroke)
                    if fill.value and stroke.value:
                        sequence += 1

        walk(raw.FPDFPage_CountObjects(self.page), lambda i: raw.FPDFPage_GetObject(self.page, i), Matrix(), 0)
        self._objects = found
        return found

    # -- text --------------------------------------------------------------------------------------------
    def _chars(self):
        """Every character in drawing order as (Char, render mode, sequence number)."""
        if self._textchars is not None:
            return self._textchars
        textpage = self.page.get_textpage()
        order = {ctypes.addressof(obj.contents): sequence
                 for kind, obj, _, sequence in self._walk() if kind == raw.FPDF_PAGEOBJ_TEXT}
        result, seen = self._read(textpage, order)
        # PDFium reports only one of two identical texts drawn on the same spot. When one of them is hidden,
        # the other must not be lost with it: read the page again without the text already read.
        if any(mode in (3, 7) for _, mode, _ in result) and len(seen) < len(order):
            result += self._covered_text({order[a] for a in seen if a in order})
        result = self._uncovered(result)
        # PDFium reorders text by position; go back to the order the page draws it in.
        result.sort(key=lambda item: item[2])
        self._textchars = result
        return result

    def _uncovered(self, chars):
        """The characters without those behind a pop-up: an opaque box with text of its own, drawn over a
        see-through shade that dims the page. A box with no shade, such as a note that appears in a slide show, hides
        words the reader is still meant to have, so they are kept."""
        shades, boxes = [], []
        for kind, obj, matrix, sequence in self._walk():
            if kind != raw.FPDF_PAGEOBJ_PATH:
                continue
            drawing = self._drawing(obj, _compose(matrix, self._to_page), sequence)
            if not drawing or drawing['fill'] is None:
                continue
            rect, kinds = drawing['rect'], [item[0] for item in drawing['items']]
            if rect.width < 60 or rect.height < 40:
                continue
            if .2 <= drawing['fill_opacity'] <= .8 and max(drawing['fill']) < .5:
                shades.append((sequence, rect))
            elif drawing['fill_opacity'] == 1 and not raw.FPDFPageObj_HasTransparency(obj) and \
                    (kinds == ['re'] or kinds.count('l') >= 4 and kinds.count('c') >= 4):  # a box, round corners or not
                boxes.append((sequence, rect))

        def within(box, outer):
            return outer.x0 - 1 <= box.x0 and box.x1 <= outer.x1 + 1 and outer.y0 - 1 <= box.y0 and box.y1 <= outer.y1 + 1

        popups = [(shade, after, box) for after, box in boxes for shade, dimmed in shades
                  if shade < after and within(box, dimmed) and box.width * box.height < .8 * dimmed.width * dimmed.height]
        if not popups:
            return chars
        places = [(char, mode, sequence, ((char.bbox[0] + char.bbox[2]) / 2, (char.bbox[1] + char.bbox[3]) / 2))
                  for char, mode, sequence in chars]

        def inside(point, rect):
            return rect.x0 + 1 < point[0] < rect.x1 - 1 and rect.y0 + 1 < point[1] < rect.y1 - 1

        popups = [(shade, after, box) for shade, after, box in popups
                  if any(sequence > after and inside(point, box) for _, _, sequence, point in places)]
        return [(char, mode, sequence) for char, mode, sequence, point in places
                if mode in (3, 7) or not any(sequence < shade and inside(point, box) for shade, _, box in popups)]

    def _covered_text(self, seen):
        """The text objects (by drawing order) that PDFium left out, read from a second copy of the page."""
        copy = Document(stream=self.parent._data, password=self.parent.password) if self.parent._data is not None else None
        if copy is None:
            return []
        page = copy[self.number]
        if page._turn != self._turn:
            page.set_rotation(self._turn)
        order = {}
        for kind, obj, _, sequence in page._walk():
            if kind == raw.FPDF_PAGEOBJ_TEXT:
                if sequence in seen:
                    raw.FPDFPage_RemoveObject(page.page, obj)
                else:
                    order[ctypes.addressof(obj.contents)] = sequence
        textpage = page.page.get_textpage()
        result, _ = page._read(textpage, order)
        textpage.close()
        copy.close()
        return [item for item in result if item[2] >= 0]

    def _read(self, textpage, order):
        """(characters, addresses of the text objects they came from) of one text page."""
        hidden = self.parent.hidden_layers()
        fonts, objects, result = {}, {}, []
        x, y = ctypes.c_double(), ctypes.c_double()
        matrix, loose = raw.FS_MATRIX(), raw.FS_RECTF()
        ink_l, ink_r, ink_b, ink_t = (ctypes.c_double() for _ in range(4))
        pending = 0
        drift = {}  # per text object: how far PDFium's widths for a standard font have pushed it off
        shared = None  # (text object, origin, first index) of letters PDFium split out of one glyph
        tiny = []  # (index in result, font object, ink box) of glyphs from fonts whose stated size means nothing
        for i in range(textpage.count_chars()):
            if raw.FPDFText_IsGenerated(textpage, i) == 1:
                continue
            code = raw.FPDFText_GetUnicode(textpage, i)
            if pending and 0xdc00 <= code <= 0xdfff:
                code, pending = 0x10000 + ((pending - 0xd800) << 10) + (code - 0xdc00), 0
            elif 0xd800 <= code <= 0xdbff:
                pending = code
                continue
            obj = raw.FPDFText_GetTextObject(textpage, i)
            if not obj:
                continue
            address = ctypes.addressof(obj.contents)
            if address not in objects:
                objects[address] = self._describe(obj, fonts, hidden)
            info = objects[address]
            if info is None:
                continue
            font, size_unit, color, mode = info
            if raw.FPDFText_IsHyphen(textpage, i) == 1 and code < 0x20:
                code = ord('-')
            encoding = tex_encoding(font[0])
            tex = TEX_CODES.get(encoding)
            if code < 0x20 and tex:
                value = tex[code]
            elif chr(code) in TEX_HIGH_CODES.get(encoding, ()):
                value = TEX_HIGH_CODES[encoding][chr(code)]
            elif code == 0x3e and TRANSPOSE_FONT.search(font[0]):
                value = '\u22a4'  # the transpose sign (\top) stands on the code of ">" in TeX symbol fonts, which have no greater-than
            elif chr(code) in CMSY_CODES and CMSY_FONT.match(font[0]):
                value = CMSY_CODES[chr(code)]
            elif code == 0x44 and font[0] == 'dingbat':
                value = '\u2713'  # the tick of LaTeX's dingbat font, which stands on the code of "D"
            elif code == 0x6a and BAR_PI_FONT.match(font[0]):
                value = '|'
            elif chr(code) in PI_CODES and PI_FONT.match(font[0]):
                value = PI_CODES[chr(code)]
            elif chr(code) in GPO_CODES and GPO_FONT.match(font[0]):
                value = GPO_CODES[chr(code)]
            elif (sign_font := PUBLISHER_FONT.match(font[0])) and chr(code) in PUBLISHER_CODES[sign_font[1]]:
                value = PUBLISHER_CODES[sign_font[1]][chr(code)]
            elif code == 0x3d and SLASH_FONT.match(font[0]):
                value = '/'
            elif code == 0 and font[0].startswith('CMEX'):
                value = '\0'  # a big bracket, known by its code alone
            else:
                value = LIGATURES.get(code) or (chr(code) if code not in (0, 0xfffe, 0xffff) and code <= 0x10ffff else '\ufffd')
                if 0xf020 <= code <= 0xf0ff:  # a symbol font's code, shifted into the private-use area
                    value = textlayer.symbol_char(code, font[0]) or value
            raw.FPDFText_GetCharOrigin(textpage, i, x, y)
            raw.FPDFText_GetMatrix(textpage, i, matrix)
            scale_x, scale_y = math.hypot(matrix.a, matrix.b), math.hypot(matrix.c, matrix.d)
            size = size_unit * scale_y
            origin = self._to_page.point(x.value, y.value)
            dx, dy = self._to_page.vector(matrix.a, matrix.b)
            length = math.hypot(dx, dy) or 1
            direction = (dx / length, dy / length)
            name, flags, ascender, descender, handle, wmode = font
            width = ctypes.c_float()
            advance = 0
            # (The width lookup goes by character, which is not the glyph of a shaped right-to-left letter.)
            shaped = value[:1] and unicodedata.bidirectional(value[0]) in ('R', 'AL')
            if handle and code >= 0x20 and not shaped and raw.FPDFFont_GetGlyphWidth(handle, code, 1000, width) and width.value > 0:
                advance = width.value / 1000 * size_unit * scale_x
            late = drift.get(address, 0)
            if late:
                origin = (origin[0] - direction[0] * late, origin[1] - direction[1] * late)
            true = advance and name in STANDARD_METRICS and not raw.FPDFFont_GetIsEmbedded(handle) and FONT_METRICS.get(name) \
                and name not in ('Symbol', 'ZapfDingbats') and FONT_METRICS[name][1].get(chr(code))
            if true and abs(true - width.value) > 1:
                # Without the font or its widths, PDFium guesses some; the standard font's own are known.
                drift[address] = late + (width.value - true) / 1000 * size_unit * scale_x
                advance = true / 1000 * size_unit * scale_x
            if not advance:
                raw.FPDFText_GetLooseCharBox(textpage, i, loose)
                box = self._to_page.rect((loose.left, loose.bottom, loose.right, loose.top))
                advance = box.width if abs(direction[0]) >= abs(direction[1]) else box.height
            if wmode:
                advance = size
            here = (address, round(origin[0], 2), round(origin[1], 2))
            if shared and shared[0] == here and len(result) > shared[1]:
                # A ligature arrives as several letters on one origin: share out its width between them.
                group = [item[0] for item in result[shared[1]:]]
                raw.FPDFText_GetLooseCharBox(textpage, i, loose)
                box = self._to_page.rect((loose.left, loose.bottom, loose.right, loose.top))
                whole = box.width if abs(direction[0]) >= abs(direction[1]) else box.height
                widths = [c.advance for c in group] + [advance]
                scale = (whole or sum(widths)) / sum(widths)
                at, redone = origin, []
                for letter, wide in zip([c.c for c in group] + [value], widths):
                    wide *= scale
                    redone.append(pdftext.Char(letter, at, wide, size, name, flags, color, direction, ascender,
                                               descender, wmode))
                    at = (at[0] + direction[0] * wide, at[1] + direction[1] * wide)
                result[shared[1]:] = [(c, mode, order.get(address, -1)) for c in redone]
                continue
            shared = (here, len(result))
            step = advance / len(value)
            for n, letter in enumerate(value):
                start = (origin[0] + direction[0] * step * n, origin[1] + direction[1] * step * n)
                char = pdftext.Char(letter, start, step, size, name, flags, color, direction, ascender, descender,
                                    wmode)
                char.object = order.get(address, -1)
                if len(value) == 1 and raw.FPDFText_GetCharBox(textpage, i, ink_l, ink_r, ink_b, ink_t):
                    char.ink = tuple(self._to_page.rect((ink_l.value, ink_b.value, ink_r.value, ink_t.value)))
                result.append((char, mode, char.object))
                # A bitmap (Type 3) font may state its size in pixels: the glyph is many times taller than "one em".
                if char.ink and size < 2 and char.ink[3] - char.ink[1] > 2.5 * size:
                    face = raw.FPDFTextObj_GetFont(obj)
                    tiny.append((len(result) - 1, ctypes.addressof(face.contents)))
        self._mark_drawn_spaces(result, order)
        if tiny:
            _size_by_ink(result, tiny)
        self._name_unmapped(result, {index for index, _ in tiny})
        return textlayer.repair_chars(result), set(objects)

    def _mark_drawn_spaces(self, result, order):
        """Flag each character before which the page draws a space. PDFium gives no character for a space that is
        a text object of its own, and the letters round it may stand too close for the gap alone to show it."""
        read = {item[2] for item in result}
        empty = sorted((sequence, self._to_page.point(matrix.e, matrix.f))
                       for kind, _, matrix, sequence in self._walk()
                       if kind == raw.FPDF_PAGEOBJ_TEXT and sequence not in read)
        if not empty:
            return
        sequences = [sequence for sequence, _ in empty]
        for (before, _, first), (char, _, last) in zip(result, result[1:]):
            dx, dy = char.dir
            width = (char.x - before.x) * dx + (char.y - before.y) * dy
            for _, (x, y) in empty[bisect.bisect_right(sequences, first):bisect.bisect_left(sequences, last)]:
                along = (x - before.x) * dx + (y - before.y) * dy
                off = (y - before.y) * dx - (x - before.x) * dy
                # only between two letters or figures of one size: in formulas such a space is spacing, not a word break
                if 0 < along < width and abs(off) < .1 * char.size and before.c.isalnum() and char.c.isalnum() \
                        and abs(before.size - char.size) < .1:
                    char.spaced = True

    def _name_unmapped(self, result, bitmap=frozenset()):
        """Give characters PDFium reported as U+FFFD the glyph their code stands for in the font (see glyphcodes), and
        likewise the control characters a bitmap font's faulty character map puts in place of letters."""
        lost = [item[0] for n, item in enumerate(result)
                if item[0].c == '\ufffd' or (n in bitmap and item[0].c < ' ')]
        if not lost:
            return
        catalog = self.parent.catalog
        if isinstance(catalog, Exception) or not catalog or self.number >= len(catalog[1]) or self._turn:
            return
        index = {}
        for font, x, y, text in glyphcodes.recovered(catalog[1][self.number]):
            px, py = self._to_page.point(x, y)
            index.setdefault((font, int(px // 2), int(py // 2)), []).append((px, py, text))
        for char in lost:
            best = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for px, py, text in index.get((char.font, int(char.x // 2) + dx, int(char.y // 2) + dy), ()):
                        gap = abs(px - char.x) + abs(py - char.y)
                        if gap < .6 and (best is None or gap < best[0]):
                            best = gap, text
            if best:
                char.c = best[1]
        _split_ligatures(result, lost)
        self._name_by_shape(result)

    def _name_by_shape(self, result):
        """Letters of a font with no character values, named after the page's mapped letters they look like."""
        lost = [item[0] for item in result if item[0].c == '\ufffd']
        known = [item[0] for item in result if item[0].c != '\ufffd']
        if not lost or not known or self._turn:
            return
        import numpy
        import glyphshape
        picture = numpy.asarray(self.get_pixmap(matrix=SimpleNamespace(a=glyphshape.ZOOM)).image.convert('L'))
        named = glyphshape.recognise(picture, lost, known)
        for char in lost:
            char.c = named.get(id(char), char.c)

    def _describe(self, obj, fonts, hidden):
        if hidden and _layer(obj) in hidden:
            return None
        handle = raw.FPDFTextObj_GetFont(obj)
        address = ctypes.addressof(handle.contents) if handle else 0
        if address not in fonts:
            fonts[address] = _font(handle)
            name = fonts[address][0]
            if handle and name not in STANDARD_METRICS and not raw.FPDFFont_GetIsEmbedded(handle) \
                    and not raw.FPDFFont_GetFlags(handle):
                # Its glyph widths are the stand-in's too.
                stand_in = raw.FPDFText_LoadStandardFont(self.parent.pdf.raw, _standard_name(name).encode())
                if stand_in:
                    fonts[address] = fonts[address][:4] + (stand_in,) + fonts[address][5:]
        size = ctypes.c_float(1)
        raw.FPDFTextObj_GetFontSize(obj, size)
        mode = raw.FPDFTextObj_GetTextRenderMode(obj)
        r, g, b, a = (ctypes.c_uint() for _ in range(4))
        get = raw.FPDFPageObj_GetStrokeColor if mode in (1, 5) else raw.FPDFPageObj_GetFillColor
        color = (r.value << 16 | g.value << 8 | b.value) if get(obj, r, g, b, a) else 0
        return fonts[address], size.value, color, mode

    def _text_blocks(self):
        if self._blocks is None:
            self._blocks = pdftext.blocks_of(pdftext.clip([c for c, _, _ in self._chars()], self.rect))
        return self._blocks

    def get_text(self, kind='text', sort=False, **kwargs):
        blocks = self._text_blocks()
        if kind == 'words':
            if kind not in self._grouped:
                self._grouped[kind] = pdftext.as_words(blocks)
            words = self._grouped[kind]
            return pdftext.sort_words(words) if sort else list(words)
        if kind in ('dict', 'rawdict'):
            # Kept packed: unpacking is far cheaper than building, and every caller gets its own copy to change.
            if kind not in self._grouped:
                self._grouped[kind] = marshal.dumps(pdftext.as_dict(blocks, kind == 'rawdict'))
            return marshal.loads(self._grouped[kind])
        return pdftext.sorted_text(blocks) if sort else pdftext.as_text(blocks)

    def get_texttrace(self):
        spans, last = [], None
        for char, mode, sequence in self._chars():
            if sequence != last or not spans:
                last = sequence
                spans.append({'type': 3 if mode in (3, 7) else 0, 'seqno': sequence, 'chars': []})
            spans[-1]['chars'].append((ord(char.c), 0, char.origin, char.bbox))
        for span in spans:
            boxes = [c[3] for c in span['chars']]
            span['bbox'] = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                            max(b[2] for b in boxes), max(b[3] for b in boxes))
        return spans

    def get_fonts(self):
        names = dict.fromkeys(char.font for char, _, _ in self._chars())
        return [(0, '', '', name, '', '') for name in names]

    # -- pictures and drawings ---------------------------------------------------------------------------
    def get_image_info(self):
        result = []
        for kind, obj, matrix, _ in self._walk():
            if kind == raw.FPDF_PAGEOBJ_IMAGE:
                box = self._to_page.rect(matrix.rect((0, 0, 1, 1)))
                if not rule_image(box):
                    result.append({'number': len(result), 'bbox': tuple(box)})
        return result

    def picture_at(self, point):
        """(pixels as they are stored, box on the page) of the smallest picture under a point, or None."""
        found = []
        for kind, obj, matrix, _ in self._walk():
            if kind == raw.FPDF_PAGEOBJ_IMAGE:
                box = self._to_page.rect(matrix.rect((0, 0, 1, 1)))
                if box.x0 <= point[0] <= box.x1 and box.y0 <= point[1] <= box.y1:
                    found.append((box.width * box.height, len(found), obj, box))
        if not found:
            return None
        _, _, obj, box = min(found)
        bitmap = raw.FPDFImageObj_GetBitmap(obj)
        return (pdfium.PdfBitmap.from_raw(bitmap).to_pil().convert('RGB'), box) if bitmap else None

    def get_drawings(self):
        # Read once per page; each caller gets its own dictionaries and item lists (the points and boxes are shared).
        if self._drawings is None:
            self._drawings = self._read_drawings()
        return [{**d, 'items': list(d['items'])} for d in self._drawings]

    def _read_drawings(self):
        result = []
        for kind, obj, matrix, sequence in self._walk():
            if kind == raw.FPDF_PAGEOBJ_PATH:
                drawing = self._drawing(obj, _compose(matrix, self._to_page), sequence)
                if drawing:
                    result.append(drawing)
            elif kind == raw.FPDF_PAGEOBJ_IMAGE:
                # Some typesetters draw their fraction bars and table rules as hair-thin pictures.
                box = self._to_page.rect(matrix.rect((0, 0, 1, 1)))
                if rule_image(box):
                    rect = Rect(*tuple(box))
                    result.append({'type': 'f', 'items': [('re', rect, 1)], 'rect': rect, 'fill': (0.0, 0.0, 0.0),
                                   'fill_opacity': 1.0, 'color': None, 'seqno': sequence})
        return result

    def _drawing(self, obj, matrix, sequence):
        fill_mode, stroke = ctypes.c_int(), raw.FPDF_BOOL()
        raw.FPDFPath_GetDrawMode(obj, fill_mode, stroke)
        if not fill_mode.value and not stroke.value:
            return None
        items, points = [], []
        subpath, controls, closed, start, current = [], [], False, None, None
        x, y = ctypes.c_float(), ctypes.c_float()

        def finish():
            nonlocal subpath, closed
            corners = [subpath[0][1]] + [s[2] for s in subpath] if subpath and all(s[0] == 'l' for s in subpath) else []
            if len(corners) == 5 and abs(corners[0].x - corners[4].x) < .01 and abs(corners[0].y - corners[4].y) < .01:
                corners, closed = corners[:4], True
            square = (len(corners) == 4 and (closed or fill_mode.value) and all(
                abs(a.x - b.x) < .01 or abs(a.y - b.y) < .01 for a, b in zip(corners, corners[1:] + corners[:1])))
            if square:
                box = Rect(min(p.x for p in corners), min(p.y for p in corners),
                           max(p.x for p in corners), max(p.y for p in corners))
                items.append(('re', box, 1))
            else:
                items.extend(subpath)
                if closed and fill_mode.value == 0 and subpath and current != start:
                    items.append(('l', current, start))
            subpath, closed = [], False

        for i in range(raw.FPDFPath_CountSegments(obj)):
            segment = raw.FPDFPath_GetPathSegment(obj, i)
            raw.FPDFPathSegment_GetPoint(segment, x, y)
            point = Point(*matrix.point(x.value, y.value))
            points.append(point)
            kind = raw.FPDFPathSegment_GetType(segment)
            if kind == raw.FPDF_SEGMENT_MOVETO:
                if subpath:
                    finish()
                start = current = point
            elif kind == raw.FPDF_SEGMENT_LINETO:
                subpath.append(('l', current, point))
                current = point
            elif kind == raw.FPDF_SEGMENT_BEZIERTO:
                controls.append(point)
                if len(controls) == 3:
                    subpath.append(('c', current, *controls))
                    current, controls = controls[2], []
            if raw.FPDFPathSegment_GetClose(segment):
                closed = True
                finish()
                current = start
        if subpath:
            finish()
        if not items:
            return None

        def colour(get):
            r, g, b, a = (ctypes.c_uint() for _ in range(4))
            if not get(obj, r, g, b, a):
                return (0.0, 0.0, 0.0), 1.0
            return (r.value / 255, g.value / 255, b.value / 255), a.value / 255

        fill, fill_opacity = colour(raw.FPDFPageObj_GetFillColor) if fill_mode.value else (None, None)
        color = colour(raw.FPDFPageObj_GetStrokeColor)[0] if stroke.value else None
        rect = Rect(min(p.x for p in points), min(p.y for p in points),
                    max(p.x for p in points), max(p.y for p in points))
        return {'type': ('f' if fill is not None else '') + ('s' if color is not None else ''), 'items': items,
                'rect': rect, 'fill': fill, 'fill_opacity': fill_opacity, 'color': color, 'seqno': sequence}

    def find_tables(self):
        from pdfplumber.table import TableFinder
        from pdfplumber.utils import obj_to_edges
        edges = []

        def edge(x0, top, x1, bottom, kind):
            return {'x0': x0, 'x1': x1, 'top': top, 'bottom': bottom, 'doctop': top, 'y0': -bottom, 'y1': -top, 'width': x1 - x0,
                    'height': bottom - top, 'object_type': kind}

        for drawing in self.get_drawings():
            box = drawing['rect']
            if (not box.is_empty and (box & self.rect).get_area() >= .95 * self.rect.get_area()) or (
                    box.x1 < 0 or box.y1 < 0 or box.x0 > self.rect.width or box.y0 > self.rect.height):
                continue  # the page background, and anything drawn off the page
            for item in drawing['items']:
                if item[0] == 'l':
                    a, b = item[1], item[2]
                    if abs(a.y - b.y) < .5:
                        edges.append({**edge(min(a.x, b.x), a.y, max(a.x, b.x), a.y, 'line'), 'orientation': 'h'})
                    elif abs(a.x - b.x) < .5:
                        edges.append({**edge(a.x, min(a.y, b.y), a.x, max(a.y, b.y), 'line'), 'orientation': 'v'})
                elif item[0] == 're':
                    r = item[1]
                    if r.height <= 1.5 < r.width:
                        y = (r.y0 + r.y1) / 2
                        edges.append({**edge(r.x0, y, r.x1, y, 'line'), 'orientation': 'h'})
                    elif r.width <= 1.5 < r.height:
                        x = (r.x0 + r.x1) / 2
                        edges.append({**edge(x, r.y0, x, r.y1, 'line'), 'orientation': 'v'})
                    else:
                        edges += obj_to_edges(edge(r.x0, r.y0, r.x1, r.y1, 'rect'))
        if not edges:
            return SimpleNamespace(tables=[])
        edges += _implied_sides(edges)
        chars = []
        for line in (line for lines in self._text_blocks() for line in lines):
            previous = None
            for index, c in enumerate(line):
                # A space between words counts at the height of the word before it, so it parts a raised figure too.
                box = previous if previous is not None and c.c == ' ' else c
                if not c.c.isalnum() and not c.c.isspace():
                    # a sign (a tilde, a plus) in a font whose boxes are cut differently stands on its neighbours' baseline
                    # and counts at their height, or a table cell would write it on a line of its own
                    near = next((o for o in (line[index + 1:index + 2] + line[index - 1:index] if index else line[1:2])
                                 if o.c.isalnum() and abs(o.y - c.y) < .3 and o.size > .85 * c.size), None)
                    if near is not None and abs(near.y0 - c.y0) > .15 * (near.y1 - near.y0):
                        box = near
                chars.append({'text': c.c, 'x0': c.x0, 'x1': c.x1, 'top': box.y0, 'bottom': box.y1, 'doctop': box.y0,
                              'size': c.size, 'width': c.x1 - c.x0, 'height': box.y1 - box.y0,
                              'upright': abs(c.dir[0]) > .9, 'fontname': c.font, 'object_type': 'char'})
                previous = c
        stand_in = SimpleNamespace(edges=edges, chars=chars, bbox=tuple(self.rect), width=self.rect.width,
                                   height=self.rect.height)
        tables = [_Table(t) for t in TableFinder(stand_in).tables]
        return SimpleNamespace(tables=[t for t in tables if t.row_count >= 2 and len(t.rows[0].cells) >= 2])

    # -- annotations -------------------------------------------------------------------------------------
    def _annotation_dicts(self):
        if not self.parent.catalog:
            return []
        _, pages = self.parent._require_catalog()
        return [resolve1(ref) or {} for ref in resolve1(pages[self.number].annots) or []]

    def annots(self):
        return [_Annotation(_text(a.get('Subtype')), _text(a.get('Contents'))) for a in self._annotation_dicts()
                if _text(a.get('Subtype')) not in ('Link', 'Widget', 'Popup')]

    def widgets(self):
        result = []
        for annotation in self._annotation_dicts():
            if _text(annotation.get('Subtype')) != 'Widget':
                continue
            chain, node = [], annotation
            while node and len(chain) < 16:
                chain.append(node)
                node = resolve1(node.get('Parent'))

            def inherited(key):
                return next((resolve1(n[key]) for n in chain if key in n), None)

            field, flags = _text(inherited('FT')), inherited('Ff') or 0
            if field == 'Btn':
                kind = (PDF_WIDGET_TYPE_BUTTON if flags & 1 << 16 else
                        PDF_WIDGET_TYPE_RADIOBUTTON if flags & 1 << 15 else PDF_WIDGET_TYPE_CHECKBOX)
            else:
                kind = {'Tx': PDF_WIDGET_TYPE_TEXT, 'Sig': PDF_WIDGET_TYPE_SIGNATURE,
                        'Ch': PDF_WIDGET_TYPE_COMBOBOX if flags & 1 << 17 else PDF_WIDGET_TYPE_LISTBOX}.get(field, 0)
            name = '.'.join(_text(n['T']) for n in reversed(chain) if 'T' in n)
            value = inherited('V')
            if isinstance(value, list):
                value = [_text(v) for v in value]
            elif value is not None:
                value = _text(value)
            elif kind == PDF_WIDGET_TYPE_CHECKBOX:
                value = 'Off'
            elif kind != PDF_WIDGET_TYPE_SIGNATURE:
                value = ''
            result.append(_Widget(kind, name, value))
        return result

    def get_links(self):
        links = []
        for annotation in self._annotation_dicts():
            if _text(annotation.get('Subtype')) != 'Link':
                continue
            action = resolve1(annotation.get('A')) or {}
            link = {}
            if 'URI' in action:
                link['uri'] = _text(action['URI'])
            links.append(link)
        return links

    # -- rendering and drawing on a new page -------------------------------------------------------------
    def get_pixmap(self, matrix=None, clip=None, alpha=False):
        zoom = matrix.a if matrix is not None else 1
        if self._canvas is not None:
            return _Pixmap(self._canvas.image(zoom))
        box = self.rect if clip is None else Rect(clip) & self.rect
        if box.is_empty:
            raise ValueError('nothing to render')
        width, height = math.ceil(self.rect.width * zoom - .001), math.ceil(self.rect.height * zoom - .001)
        left, top = max(int(box.x0 * zoom + .001), 0), max(int(box.y0 * zoom + .001), 0)
        right, bottom = min(math.ceil(box.x1 * zoom - .001), width), min(math.ceil(box.y1 * zoom - .001), height)
        crop = (left / zoom, (height - bottom) / zoom, (width - right) / zoom, top / zoom)
        image = self.page.render(scale=zoom, crop=crop, may_draw_forms=True, draw_annots=True).to_pil().convert('RGB')
        if image.size != (right - left, bottom - top):
            image = image.resize((max(right - left, 1), max(bottom - top, 1)))
        return _Pixmap(image)

    def _canvas_page(self):
        if self._canvas is None:
            self._canvas = _Canvas(self.rect.width, self.rect.height)
        return self._canvas

    def draw_rect(self, rect, color=None, fill=None, **kwargs):
        self._canvas_page().steps.append(('rect', Rect(rect), color, fill))

    def insert_text(self, point, text, fontsize=11, **kwargs):
        self._canvas_page().steps.append(('text', tuple(point), text, fontsize))

    def show_pdf_page(self, rect, source, index=0, clip=None, **kwargs):
        self._canvas_page().steps.append(('page', Rect(rect), source, index, Rect(clip) if clip else None))


class _Canvas:
    """A picture assembled from boxes, labels and cut-outs of other pages."""

    def __init__(self, width, height):
        self.width, self.height, self.steps = width, height, []

    def image(self, zoom):
        from PIL import ImageDraw, ImageFont
        image = Image.new('RGB', (math.ceil(self.width * zoom - .001), math.ceil(self.height * zoom - .001)), 'white')
        draw = ImageDraw.Draw(image)
        for step in self.steps:
            if step[0] == 'rect':
                _, rect, color, fill = step
                paint = lambda c: None if c is None else tuple(round(v * 255) for v in c)
                draw.rectangle([v * zoom for v in rect], outline=paint(color), fill=paint(fill))
            elif step[0] == 'text':
                _, (x, y), text, size = step
                draw.text((x * zoom, y * zoom), text, fill='black', font=ImageFont.load_default(size * zoom), anchor='ls')
            else:
                _, rect, source, index, clip = step
                cut = source[index].get_pixmap(matrix=Matrix(zoom, zoom), clip=clip).image
                image.paste(cut, (round(rect.x0 * zoom), round(rect.y0 * zoom)))
        return image


def _implied_sides(edges):
    """Upright lines a table shows without drawing: where its rules are broken, and at its open sides."""
    from pdfplumber.table import merge_edges

    def upright(x, top, bottom):
        return {'x0': x, 'x1': x, 'top': top, 'bottom': bottom, 'doctop': top, 'y0': -bottom, 'y1': -top, 'width': 0,
                'height': bottom - top, 'object_type': 'line', 'orientation': 'v'}

    flat = [e for e in edges if e['orientation'] == 'h' and e['object_type'] == 'line']
    added = []
    # A column boundary: three or more rules stop at one x and carry on from it.
    starts = {(round(e['x0']), round(e['top'])) for e in flat}
    joints = {}
    for e in flat:
        x, y = round(e['x1']), round(e['top'])
        if any((x + step, y) in starts for step in (-1, 0, 1)):
            joints.setdefault(x, set()).add(e['top'])
    for x, rows in joints.items():
        if len(rows) >= 3:
            added.append(upright(x, min(rows), max(rows)))
    # Open sides: a table ruled above and below and divided inside, with no line down either edge.
    merged = merge_edges(edges + added, 3, 3, 3, 3)
    inner = [e for e in merged if e['orientation'] == 'v']
    groups = []
    for rule in sorted((e for e in merged if e['orientation'] == 'h'), key=lambda e: e['top']):
        for group in groups:
            if abs(group[0]['x0'] - rule['x0']) <= 3 and abs(group[0]['x1'] - rule['x1']) <= 3:
                group.append(rule)
                break
        else:
            groups.append([rule])
    for group in groups:
        left, right = group[0]['x0'], group[0]['x1']
        # Only the rules that the inner lines reach belong to the table; a title rule further off does not.
        within = [v for v in inner if left + 3 < v['x0'] < right - 3]
        if not within:
            continue
        first, last = min(v['top'] for v in within), max(v['bottom'] for v in within)
        rules = [r for r in group if first - 3 <= r['top'] <= last + 3]
        if len(rules) < 3:
            continue
        top, bottom = rules[0]['top'], rules[-1]['top']
        for x in (left, right):
            if not any(abs(v['x0'] - x) <= 3 and v['top'] <= top + 3 and v['bottom'] >= bottom - 3 for v in inner):
                added.append(upright(x, top, bottom))
    return added


def _compose(first, then):
    """The matrix that applies `first` and then `then`."""
    a, b = then.vector(first.a, first.b)
    c, d = then.vector(first.c, first.d)
    e, f = then.point(first.e, first.f)
    return Matrix(a, b, c, d, e, f)


def _layer(obj):
    """The name of the optional-content group a page object belongs to, or None."""
    for i in range(raw.FPDFPageObj_CountMarks(obj)):
        mark = raw.FPDFPageObj_GetMark(obj, i)
        if _wide(lambda b, n, out: raw.FPDFPageObjMark_GetName(mark, b, n, out)) == 'OC':
            name = _wide(lambda b, n, out: raw.FPDFPageObjMark_GetParamStringValue(mark, b'Name', b, n, out))
            if name:
                return name
    return None


def _wide(call):
    """Read one of PDFium's UTF-16 strings."""
    length = ctypes.c_ulong()
    if not call(None, 0, length) or length.value < 2:
        return ''
    buffer = ctypes.create_string_buffer(length.value)
    call(ctypes.cast(buffer, ctypes.POINTER(raw.FPDF_WCHAR)), length.value, length)
    return buffer.raw[:length.value - 2].decode('utf-16-le', 'replace')


def _font(handle):
    """(name without subset prefix, style flags, ascender, descender, handle, vertical)."""
    if not handle:
        return '', 0, .8, -.2, None, 0
    buffer = ctypes.create_string_buffer(256)
    raw.FPDFFont_GetBaseFontName(handle, buffer, 256)
    name = buffer.value.decode('utf-8', 'replace')
    if len(name) > 7 and name[6] == '+' and name[:6].isupper():
        name = name[7:]
    described = max(raw.FPDFFont_GetFlags(handle), 0)
    lower = name.lower()
    flags = ((2 if described & 1 << 6 or 'italic' in lower or 'oblique' in lower else 0)
             | (4 if described & 2 else 0)
             | (8 if described & 1 or 'courier' in lower or 'mono' in lower else 0)
             | (16 if described & 1 << 18 or 'bold' in lower or raw.FPDFFont_GetWeight(handle) >= 600 else 0))
    ascender, descender = ctypes.c_float(), ctypes.c_float()
    raw.FPDFFont_GetAscent(handle, 1000, ascender)
    raw.FPDFFont_GetDescent(handle, 1000, descender)
    up, down = ascender.value / 1000, descender.value / 1000
    # A font the file neither embeds nor describes is drawn as a standard font, so it takes that font's size.
    if not raw.FPDFFont_GetIsEmbedded(handle) and (name in STANDARD_METRICS or not raw.FPDFFont_GetFlags(handle)):
        up, down = STANDARD_METRICS[_standard_name(name)]
    # A subset that keeps a few flat signs (the "<" of a TX math font) may state nothing above the baseline, which
    # would set them on a line of their own. (The big signs of an extension font hang low and are left as stated.)
    if not 0 < up - down <= 3 or (up <= 0 and down > -.4):
        up, down = .8, -.2
    return name, flags, up, down, handle, 1 if name.endswith('-V') else 0
