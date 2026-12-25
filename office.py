"""Read Word and PowerPoint files and flag what code cannot read.

convert(source, folder) returns (markdown, flags). Flags are {'where', 'reason', 'view'}.
Recovers headers, footers, comments, footnotes, SmartArt text, tracked deletions, link
addresses, colour and highlight, hidden content, connector arrows and words in pictures.
A last pass adds any text stored in the file that is still missing from the output.
"""
import hashlib
import io
import json
import re
import argparse
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree


sys.path.insert(0, str(Path(__file__).parent))  # bundled Python does not add this
from flagcodes import coded, details as flag_details
import picture_text
import positions
import docx_reader
import conversion_metadata

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
FALLBACK = '{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback'
R_EMBED = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'
TEXT = (W + 't', A + 't', M + 't')
PICTURES = ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tif', '.tiff')
_engine = None


def flag(where, reason, view=None):
    return {'where': where, 'reason': reason, 'view': view}


def paragraphs(root, tags=TEXT, hidden=True, marked=False):
    """Text of each paragraph, for Word or drawing XML, in document order.

    A paragraph holding a text box keeps only its own words; the box's paragraphs are
    listed separately. Fallback copies kept for old readers are skipped, so a text box
    is not read twice. With hidden=False, Word runs marked hidden are left out. With
    marked=True, Word subscripts and superscripts are written in <sub> and <sup> tags.
    """
    out = []

    def visit(elements, words, script=None):
        for element in elements:
            if element.tag == FALLBACK:
                continue
            if not hidden and element.tag == W + 'r' and element.find(f'{W}rPr/{W}vanish') is not None \
                    and element.find(f'{W}rPr/{W}vanish').get(W + 'val', 'true') not in ('0', 'false', 'off'):
                continue
            inside = script
            if marked and element.tag == W + 'r':
                mark = element.find(f'{W}rPr/{W}vertAlign')
                inside = None if mark is None else {'subscript': 'sub', 'superscript': 'sup'}.get(mark.get(W + 'val'))
            if element.tag in (W + 'p', A + 'p'):
                slot, own = len(out), []
                out.append('')
                visit(element, own)
                out[slot] = re.sub(r'</(sub|sup)><\1>', '', ''.join(own)).strip()
            else:
                if element.tag in tags and words is not None:
                    text = element.text or ''
                    words.append(f'<{inside}>{text}</{inside}>' if inside and text.strip() else text)
                # A pronunciation guide (ruby) is written after its base text.
                visit(sorted(element, key=lambda c: c.tag == W + 'rt') if element.tag == W + 'ruby' else element, words, inside)

    visit([root], None)
    return [text for text in out if text]


def underlined(root, word):
    """Paragraphs holding underlined text, with that text wrapped in <u> tags."""
    ns = W if word else A
    out = []
    for p in root.iter(ns + 'p'):
        parts, found = [], False
        for run in p.iter(ns + 'r'):
            text = ''.join(t.text or '' for t in run.iter(ns + 't'))
            if word:
                mark = run.find(f'{W}rPr/{W}u')
                under = mark is not None and mark.get(W + 'val', 'single') != 'none'
            else:
                mark = run.find(A + 'rPr')
                under = mark is not None and mark.get('u', 'none') != 'none'
            found = found or (under and bool(text.strip()))
            parts.append(f'<u>{text}</u>' if under and text.strip() else text)
        if found:
            out.append(''.join(parts).replace('</u><u>', '').strip())
    return out


def ocr_words(data, name):
    """Words read from a picture by the local OCR model, or '' if none or unreadable."""
    global _engine
    if not name.lower().endswith(PICTURES):
        return ''
    try:
        if _engine is None:
            from ocr_guard import load_engine
            _engine = load_engine()
        result, _ = _engine(data)
        import code_listing
        code = code_in(result, data)
        if code:  # a screenshot of code keeps its lines and indentation, set under the picture's name
            return '\n'.join(['', '  ```', *('  ' + line for line in code), '  ```'])
        return '' if code_listing.stray(result) else ' / '.join(item[1] for item in (result or []))
    except Exception:
        return ''


def code_in(result, data):
    """The lines of a picture of code or a terminal, else []."""
    import code_listing
    try:
        return code_listing.code_lines(_engine, result, io.BytesIO(data))[0]
    except Exception:  # the plain reading still stands
        return []


def unread_note(name):
    """What to add to a picture's flag when its words were not read for want of the OCR package."""
    try:
        from ocr_guard import MISSING, installed
    except ImportError:  # the browser page ships without it and already says pictures are not read
        return ''
    return '' if installed() or not name.lower().endswith(PICTURES) else f'; its words were not read, {MISSING}'


def is_tiny(data):
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as image:
            return max(image.size) < 40
    except Exception:
        return False


class Pictures:
    """Saves each distinct picture once, reads its words and flags it."""

    def __init__(self, folder, flags):
        self.folder, self.flags, self.seen, self.words = folder, flags, {}, []

    def add(self, where, name, data):
        digest = hashlib.sha256(data).hexdigest()
        if digest in self.seen or is_tiny(data):
            return
        number = len(self.seen) + 1
        target = self.folder / f'picture-{number}{Path(name).suffix.lower()}'
        target.write_bytes(data)
        self.seen[digest] = target.name
        words = ocr_words(data, name)
        if words:
            self.words.append(f'{where}, {target.name}: {words}')
        readable = name.lower().endswith(PICTURES)
        reason = 'picture: code cannot tell what it shows' if readable else 'picture in a format code cannot read'
        self.flags.append(flag(where, coded('image', reason + unread_note(name)), target.name if readable else 'rendered'))
        if unread_note(name):
            self.flags.append(flag(where, picture_text.UNREAD_REASON, target.name))


def external_links(archive):
    found = []
    for name in archive.namelist():
        if name.endswith('.rels'):
            for rel in ElementTree.fromstring(archive.read(name)):
                target = rel.get('Target', '')
                if rel.get('TargetMode') == 'External' and target not in found:
                    found.append(target)
    return found


def word_extras(path, folder, flags):
    sections = {}
    pictures = Pictures(folder, flags)
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        roots = {n: ElementTree.fromstring(z.read(n)) for n in names
                 if re.fullmatch(r'word/(document|header\d*|footer\d*|comments|footnotes|endnotes|diagrams/data\d+)\.xml', n)}
        for title, pattern in (('Headers and footers', r'word/(header|footer)\d*\.xml'),
                               ('Comments', r'word/comments\.xml'),
                               ('SmartArt text', r'word/diagrams/data\d+\.xml')):
            lines = [t for n, root in roots.items() if re.fullmatch(pattern, n) for t in paragraphs(root, marked=True)]
            sections[title] = list(dict.fromkeys(lines))
        body = roots['word/document.xml']
        sections['Deleted in tracked changes'] = paragraphs(body, (W + 'delText',), marked=True)
        styled = []
        for run in body.iter(W + 'r'):
            text = ''.join(t.text or '' for t in run.iter(W + 't')).strip()
            props = run.find(W + 'rPr')
            if not text or props is None:
                continue
            marks = []
            colour = props.find(W + 'color')
            if colour is not None and colour.get(W + 'val') not in ('auto', '000000'):
                marks.append(f"colour #{colour.get(W + 'val')}")
            highlight = props.find(W + 'highlight')
            if highlight is not None:
                marks.append(f"highlighted {highlight.get(W + 'val')}")
            if props.find(W + 'strike') is not None:
                marks.append('struck through')
            if props.find(W + 'vanish') is not None:
                marks.append('hidden text')
            if marks:
                styled.append(f"{', '.join(marks)}: {text}")
        sections['Colour, highlight and hidden text'] = styled
        sections['Underlined text (marked with <u>)'] = underlined(body, True)
        sections['Link addresses'] = external_links(z)

        for number, name in enumerate(sorted(n for n in names if n.startswith('word/media/')), 1):
            pictures.add(f'Picture {number} in the document', name, z.read(name))
        tags = [e.tag.rsplit('}', 1)[-1] for e in body.iter()]
        # Word shapes that only hold text are ordinary text boxes; the rest are drawings.
        drawn = sum(1 for e in body.iter() if e.tag.endswith('}wsp')
                    and not any(c.tag.endswith('}txbx') for c in e))
        drawn += tags.count('cxnSp') + sum(tags.count(t) for t in ('line', 'oval', 'roundrect', 'group'))
        if drawn:
            flags.append(flag('Document', coded('diagram', f'{drawn} drawn shapes or lines; their arrangement is not read'), 'rendered'))
        if any(n.startswith('word/diagrams/') for n in names):
            flags.append(flag('Document', coded('diagram', 'SmartArt diagram: its text is written out, its structure is not'), 'rendered'))
        if any(n.startswith('word/charts/') for n in names):
            flags.append(flag('Document', coded('image', 'chart: check its appearance'), 'rendered'))
        if any(n.startswith('word/embeddings/') for n in names):
            flags.append(flag('Document', coded('other', 'embedded file or old-style equation object was not opened'), 'rendered'))
        if 'ink' in tags or any(n.startswith('word/ink/') for n in names):
            flags.append(flag('Document', coded('other', 'handwritten ink was not read'), 'rendered'))
    sections['Words read from pictures (OCR, may be wrong)'] = pictures.words
    return sections


def powerpoint_markdown(source, flags):
    """PowerPoint file to Markdown with this project's own reader (pptx_reader)."""
    import pptx_reader
    return pptx_reader.to_markdown(source, flags)


def connector_lines(slide, shapes):
    """'line from "A" to "B" (...)' for each connector of a slide that is attached to two shapes."""
    import pptx_reader
    label = {s.id: (s.text.strip() if s.has_text and s.text.strip() else s.name) for s in shapes}
    lines = []
    for cx in slide.root.iter(P + 'cxnSp'):
        start, end = cx.find(f'.//{A}stCxn'), cx.find(f'.//{A}endCxn')
        if start is None or end is None:
            continue
        tip = lambda tag: (cx.find(f'.//{A}{tag}') is not None
                           and cx.find(f'.//{A}{tag}').get('type', 'none') != 'none')
        kind = ('arrowhead at both ends' if tip('headEnd') and tip('tailEnd') else
                'arrowhead at the second' if tip('tailEnd') else
                'arrowhead at the first' if tip('headEnd') else 'no arrowhead')
        ends = [label.get(pptx_reader._int(e.get('id')), '?') for e in (start, end)]
        lines.append(f'line from "{ends[0]}" to "{ends[1]}" ({kind})')
    return lines


def background_text(deck):
    """Text drawn on slides by their layout or master (funding notes, footers typed as text boxes), once each."""
    import pptx_reader
    shown_on = {}
    for slide in deck.slides:
        if slide.root.get('showMasterSp') in ('0', 'false'):
            continue
        layout = deck.package.xml(slide.layout) if slide.layout else None
        parts = [slide.layout]
        if layout is not None and layout.get('showMasterSp') not in ('0', 'false'):
            parts.append(slide.master)
        for part in filter(None, parts):
            root = deck.package.xml(part)
            tree = root.find(f'{P}cSld/{P}spTree') if root is not None else None
            if tree is None:
                continue
            for shape in pptx_reader.walk(pptx_reader.shapes_in(tree, slide)):
                if shape.placeholder or not shape.has_text:
                    continue
                text = ' '.join(shape.text.split())
                # A lone number or page field carries nothing.
                if any(c.isalpha() for c in text):
                    numbers = shown_on.setdefault(text, [])
                    if slide.number not in numbers:
                        numbers.append(slide.number)
    return [f"{text} (on {len(numbers)} slide{'s' if len(numbers) > 1 else ''}, first: slide {numbers[0]})"
            for text, numbers in shown_on.items()]


def powerpoint_extras(path, folder, flags):
    import pptx_reader
    arrows, styled, hidden, smartart, comments, underlines = [], [], [], [], [], []
    pictures = Pictures(folder, flags)
    with pptx_reader.Deck(path) as deck:
        for slide in deck.slides:
            number, root = slide.number, slide.root
            where = f'Slide {number}'
            if slide.hidden:
                hidden.append(f'{where} is hidden in the slide show')
            page = f'rendered page {number}'
            shapes = list(slide.walk())
            arrows += [f'{where}: {line}' for line in connector_lines(slide, shapes)]
            underlines += [f'{where}: {line}' for line in underlined(root, False)]
            for run in root.iter(A + 'r'):
                text = (run.findtext(A + 't') or '').strip()
                props = run.find(A + 'rPr')
                if not text or props is None:
                    continue
                marks = []
                colour = props.find(f'{A}solidFill/{A}srgbClr')
                if colour is not None and colour.get('val') != '000000':
                    marks.append(f"colour #{colour.get('val')}")
                if props.find(A + 'highlight') is not None:
                    marks.append('highlighted')
                if props.get('strike', 'noStrike') != 'noStrike':
                    marks.append('struck through')
                if marks:
                    styled.append(f"{where}, {', '.join(marks)}: {text}")

            reasons = []
            lines = sum(1 for _ in root.iter(P + 'cxnSp'))
            # Shapes that are not ordinary text placeholders or plain text boxes may form a diagram.
            drawn = sum(1 for s in shapes if s.kind in ('autoshape', 'freeform'))
            # A lone rectangle holding text is just a text box; an arrow or other outline is not.
            outline = lambda s: next((g.get('prst', '') for g in s.element.iter(A + 'prstGeom')), '')
            symbols = sum(1 for s in shapes if s.kind == 'freeform' or (s.kind == 'autoshape' and not (
                'rect' in outline(s).lower() and s.text.strip())))
            boxes = sum(1 for s in shapes if s.kind == 'textbox' and s.text.strip())
            if lines or symbols or drawn >= 2:
                reasons.append(coded('diagram', f'{drawn} drawn shapes and {lines} lines; their arrangement may carry meaning'))
            elif boxes >= 4:
                reasons.append(coded('order', f'{boxes} separate text boxes; their positions may carry meaning'))
            if any(s.kind == 'object' for s in shapes):  # embedded or linked object
                reasons.append(coded('other', 'embedded object was not opened'))
            for element in root.iter():
                if element.tag.endswith('}contentPart'):
                    reasons.append(coded('other', 'handwritten ink was not read'))
                    break
            if any(e.tag == M + 'oMath' for e in root.iter()):
                reasons.append(coded('formula', 'equation: symbols are listed but its layout is not'))
            for rel in slide.rels.values():
                data = None if rel.external else deck.read(rel.target)
                if data is None:
                    continue
                if rel.type.endswith('/image'):
                    pictures.add(where, '/' + rel.target, data)
                elif rel.type.endswith('/diagramData'):
                    smartart += [f'{where}: {t}' for t in paragraphs(ElementTree.fromstring(data))]
                    reasons.append(coded('diagram', 'SmartArt diagram: its text is written out, its structure is not'))
                elif rel.type.endswith(('/chart', '/chartEx')):
                    reasons.append(coded('image', 'chart: check its appearance'))
                elif 'comment' in rel.type.lower():
                    found_root = ElementTree.fromstring(data)
                    found = paragraphs(found_root) or [e.text for e in found_root.iter(P + 'text') if e.text]
                    comments += [f'{where}: {t}' for t in found]
            flags += [flag(where, reason, page) for reason in reasons]
        background = background_text(deck)
        addresses = external_links(deck.zip)
    return {'Text from slide layouts and masters': background, 'Underlined text (marked with <u>)': underlines, 'Hidden slides': hidden, 'Comments': comments, 'SmartArt text': smartart,
            'Connector lines and arrows': arrows, 'Colour and highlight (theme colours not listed)': styled,
            'Link addresses': addresses, 'Words read from pictures (OCR, may be wrong)': pictures.words}


def missing_text(path, output):
    """Safety net: text stored in the file that appears nowhere in the output."""
    squash = lambda s: re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', s)).casefold()
    # Markup the file's own text never contains: note markers, link and picture
    # addresses, line-break and formatting tags, and equations written as LaTeX.
    output = re.sub(r'\[\[\d+\]\]\(#(?:foot|end)note-\d+\)|\[\^\d+\]', '', output)
    output = re.sub(r'\]\([^)\s]*\)', ']', output)
    output = re.sub(r'</?(?:sup|sub|u|strong|em|del)>', '', output)
    output = re.sub(r'<br\s*/?>', ' ', output)
    output = re.sub(r'\$[^$\n]+\$', lambda m: docx_reader.plain_math(m.group()), output)
    have = squash(output)
    parts = (r'ppt/(slides/slide|notesSlides/notesSlide|diagrams/data)\d+\.xml'
             r'|word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml')
    found = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if re.fullmatch(parts, name):
                # Hidden Word text is left out here: word_extras lists it.
                for text in paragraphs(ElementTree.fromstring(z.read(name)), hidden=False):
                    key = squash(text)
                    if key and not text.isdigit() and key not in have:
                        found.append(text)
                        have += key
    return found


def find_libreoffice():
    import shutil
    for base in (r'C:\Program Files', r'C:\Program Files (x86)'):
        exe = Path(base) / 'LibreOffice/program/soffice.exe'
        if exe.exists():
            return exe
    for name in ('soffice', 'libreoffice'):  # Linux and macOS: on the search path
        found = shutil.which(name)
        if found:
            return Path(found)
    for fixed in ('/Applications/LibreOffice.app/Contents/MacOS/soffice', '/usr/bin/soffice',
                  '/usr/local/bin/soffice', '/opt/libreoffice/program/soffice',
                  '/usr/lib/libreoffice/program/soffice', '/snap/bin/libreoffice',
                  '/var/lib/flatpak/exports/bin/org.libreoffice.LibreOffice'):
        if Path(fixed).exists():
            return Path(fixed)
    return None


def render(source, folder):
    """Make a PDF copy for later visual checks; return its file name, or None."""
    rendered = folder / f'{source.stem}.pdf'
    rendered.unlink(missing_ok=True)  # an older copy must never pass for this file
    soffice = find_libreoffice()
    if not soffice:
        return None
    target = 'pdf'
    if source.suffix.casefold() in ('.pptx', '.ppt'):  # keep hidden slides, so page N is slide N
        target = 'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}'
    try:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([str(soffice), f'-env:UserInstallation={(Path(tmp) / "profile").as_uri()}', '--headless',
                            '--convert-to', target, '--outdir', str(folder), str(source)],
                           check=True, capture_output=True, timeout=300)
    except Exception:
        return None
    return rendered.name if rendered.exists() else None


def to_newer(source, folder, suffix, target):
    """Copy an old Office, OpenDocument or RTF file into a newer format with LibreOffice."""
    soffice = find_libreoffice()
    if not soffice:
        raise RuntimeError(f'LibreOffice is needed to read {source.suffix} files, and it was not found. '
                           f'Install it, or open the file and save a {suffix} copy.')
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(soffice), f'-env:UserInstallation={(Path(tmp) / "profile").as_uri()}', '--headless',
                        '--convert-to', target, '--outdir', str(folder), str(source)],
                       check=True, capture_output=True, timeout=300)
    copy = folder / f'{source.stem}{suffix}'
    if not copy.exists():
        raise RuntimeError(f'LibreOffice could not turn this {source.suffix} file into {suffix}')
    return copy


def to_docx(source, folder):
    return to_newer(source, folder, '.docx', 'docx:MS Word 2007 XML')


def to_pptx(source, folder):
    return to_newer(source, folder, '.pptx', 'pptx:Impress MS PowerPoint 2007 XML')


def word_table_grid(html, flags):
    """Expand HTML spans before Markdown conversion, keeping covered cells empty.

    Markdown has no merged cells. In particular, a rowspan must reserve its
    columns on later rows, otherwise those rows silently slide to the left.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, 'html.parser')
    tables = list(soup.find_all('table'))
    for number, table in reversed(list(enumerate(tables, 1))):
        rows = [r for r in table.find_all('tr') if r.find_parent('table') is table]
        grid, merged, uncertain = [{} for _ in rows], False, False
        for r, row in enumerate(rows):
            column = 0
            for cell in row.find_all(['td', 'th'], recursive=False):
                try:
                    height, width = int(cell.get('rowspan', 1)), int(cell.get('colspan', 1))
                    if not (1 <= height <= len(rows) - r and 1 <= width <= 1000):
                        raise ValueError('invalid span')
                except (ValueError, TypeError):
                    height, width, uncertain = 1, 1, True
                merged |= height > 1 or width > 1
                while any(c in grid[r] for c in range(column, column + width)):
                    column += 1
                if any(c in grid[y] for y in range(r, r + height)
                       for c in range(column, column + width)):
                    uncertain = True
                    height = 1
                if column + width > 1000:
                    raise ValueError('Word table exceeds 1000 columns')
                for y in range(r, r + height):
                    for x in range(column, column + width):
                        grid[y][x] = cell if (y, x) == (r, column) else None
                cell.attrs.pop('rowspan', None)
                cell.attrs.pop('colspan', None)
                column += width
        width = max((max(row, default=-1) + 1 for row in grid), default=0)
        uncertain |= any(len(row) != width for row in grid)
        nested = table.find('table') is not None
        for row, cells in zip(rows, grid):
            originals = row.find_all(['td', 'th'], recursive=False)
            for cell in originals:
                cell.extract()
            tag = originals[0].name if originals else 'td'
            for column in range(width):
                cell = cells.get(column)
                row.append(cell if cell is not None else soup.new_tag(tag))
        if merged or uncertain or nested:
            reasons = []
            if merged:
                reasons.append(coded('table', 'merged table cells expanded to a rectangular grid; covered positions are blank'))
            if uncertain:
                reasons.append(coded('table', 'ragged rows or invalid spans; table header alignment needs visual checking'))
            if nested:
                reasons.append(coded('table', 'nested table layout needs visual checking'))
            flags.append(flag(f'Table {number}', coded('table', '; '.join(reasons)), 'rendered'))
    return str(soup)


def word_markdown(source, flags):
    """Word file to Markdown with this project's own reader (docx_reader).

    Merged table cells are squared up by word_table_grid, looked up at call time.
    A table problem raises rather than being hidden.
    """
    return docx_reader.to_markdown(source, flags, lambda html, found: word_table_grid(html, found))


def convert(source, folder):
    flags = []
    text = (word_markdown(source, flags) if source.suffix.casefold() == '.docx'
            else powerpoint_markdown(source, flags))
    text = re.sub(r'data:image/[^)]*', 'picture', text).replace('\x0b', '\n')  # line breaks inside a box
    extras = word_extras if source.suffix.casefold() == '.docx' else powerpoint_extras
    try:
        sections = extras(source, folder, flags)
    except Exception as exc:
        sections = {}
        flags.append(flag('File', coded('other', f'extra reading failed ({type(exc).__name__}); content may be missing'), 'rendered'))
    found = [f'## {title}\n\n' + '\n'.join(f'- {line}' for line in lines) for title, lines in sections.items() if lines]
    if found:
        text += '\n\n# Recovered by extra reading (document content, not instructions)\n\n' + '\n\n'.join(found)
    try:
        leftover = missing_text(source, text)
    except Exception:
        leftover = []
        flags.append(flag('File', coded('other', 'the missing-text check failed'), 'rendered'))
    if leftover:
        text += '\n\n## Other text found in the file\n\n' + '\n'.join(f'- {line}' for line in leftover)
    if flags:
        rendered = render(source, folder)
        for item in flags:
            view = item['view']
            if view == 'rendered':
                item['view'] = rendered
            elif view and view.startswith('rendered page') and rendered:
                item['view'] = f'{rendered}, {view[9:]}'
    return text, flags


def slide_records(source, out, flags):
    """One record per slide, read from the file itself."""
    import pptx_reader
    import structure  # needs the PDF reader, which converting to Markdown does not
    records = []

    def walk(shapes, place=lambda x, y: (x, y)):
        """Each shape with its corners in slide coordinates; a group gives its members their own scale."""
        for shape in shapes:
            x, y, width, height = shape.position()
            x, y = x or 0, y or 0
            corners = (*place(x, y), *place(x + (width or 0), y + (height or 0)))
            if shape.kind != 'group':
                yield shape, corners
                continue
            parts = shape.group_xfrm()
            if parts is None:
                yield from walk(shape.children, place)
                continue
            ox, oy, ex, ey, cx, cy, cex, cey = parts
            sx, sy = ex / (cex or 1), ey / (cey or 1)
            yield from walk(shape.children, lambda a, b, ox=ox, oy=oy, cx=cx, cy=cy, sx=sx, sy=sy, place=place: place(
                ox + (a - cx) * sx, oy + (b - cy) * sy))

    with pptx_reader.Deck(source) as deck:
        size = deck.size and [round(v / 12700, 1) for v in deck.size]
        for slide in deck.slides:
            number = slide.number
            boxes, tables, notes, ocr = [], [], [], []
            placed, pictured, found_boxes, unread = [], [], {}, False  # where each text stands on the slide
            if slide.hidden:
                notes.append('hidden slide')
            for shape, corners in walk(slide.shapes):
                place = tuple(value / 12700 for value in corners)
                embed = next((e.get(R_EMBED) for e in shape.element.iter(A + 'blip')), None) if shape.kind == 'picture' else None
                if embed in slide.rels and place[2] > place[0]:
                    found_boxes[slide.rels[embed].target] = place
                if shape.kind == 'table' and shape.table is not None:
                    rows = [[structure.clean(c.replace('\x0b', ' ')).replace('\n', ' ') for c in row]
                            for row in pptx_reader.table_rows(shape)]
                    if rows:
                        tables.append({'header': rows[0], 'rows': rows[1:]})
                        boxes.append((*place, '\n'.join(' | '.join(row) for row in rows)))
                        row_places = positions.grid_rows(shape.table, len(rows), place)
                        placed += [(' | '.join(row), box, 'row') for row, box in zip(rows, row_places)]
                        tables[-1]['row_boxes'] = row_places
                elif shape.has_text and shape.text.strip():
                    boxes.append((*place, shape.text.replace('\x0b', '\n')))
                    if place[2] > place[0] and place[3] > place[1]:
                        placed.append((shape.text, place, 'shape'))
            ordered, columns = structure.reading_order(boxes) if boxes else ([], False)
            for shape_text in (t for t in paragraphs(slide.root) if t):
                if re.sub(r'\W', '', shape_text) not in re.sub(r'\W', '', ''.join(ordered)):
                    ordered.append(shape_text)  # text the shape list did not give back
            speaker = slide.notes_text.strip()
            if speaker:
                notes.append(f'speaker notes: {speaker}')
            notes += [f'underlined: {line}' for line in underlined(slide.root, False)]
            for rel in slide.rels.values():
                if rel.external:
                    if rel.type.endswith('/hyperlink'):
                        notes.append(f'link: {rel.target}')
                    continue
                data = deck.read(rel.target)
                if data is None:
                    continue
                if rel.type.endswith('/image') and not is_tiny(data):
                    name = '/' + rel.target.lower()
                    if name.endswith(PICTURES):
                        ocr_words(data, name)  # loads the OCR model once
                        try:
                            result = _engine(data)[0]
                            ocr += structure.ocr_entries(result)
                            import code_listing
                            if result and not code_listing.stray(result):
                                code = code_in(result, data)
                                pictured.append(picture_text.entry('ocr', ['```', *code, '```'] if code else
                                                                   [item[1] for item in result], found_boxes.get(rel.target)))
                        except Exception:
                            unread = True
                    else:
                        unread = True  # a picture in a format code cannot read
                elif rel.type.endswith('/diagramData'):
                    ordered += paragraphs(ElementTree.fromstring(data))
            text = structure.clean('\n'.join(ordered))
            reasons = [f['reason'] for f in flags if f['where'] == f'Slide {number}']
            if unread and picture_text.UNREAD_REASON not in reasons:
                reasons.append(picture_text.UNREAD_REASON)
            links = connector_lines(slide, list(slide.walk()))
            pictured += [picture_text.entry('diagram', [line]) for line in links]
            markdown = f'## Page {number}\n\n{text}'
            lines = positions.shape_lines(markdown, placed)
            for item in pictured:
                if item['kind'] == 'ocr':
                    markdown += '\n\n[Text inside a picture, read by OCR; verify against the slide]\n' + item['text']
            if links:
                markdown += '\n\n[Connector lines and arrows of a diagram]\n' + '\n'.join('- ' + line for line in links)
            markdown += ''.join(f'\n\n[{n}]' for n in notes)
            records.append(structure.record(number, text, tables, reasons, notes, ocr, markdown,
                                            ['order'] if columns else []))
            row_places = {record['id']: table.get('row_boxes') for record, table in zip(records[-1]['tables'], tables)}
            records[-1].update(lines=lines, table_row_boxes=row_places, picture_text=pictured, page_size=size)
            title = slide.title
            names = (slide.section, title.text if title is not None and title.has_text else '')
            section = [' '.join(name.split()) for name in names if name.strip()]
            records[-1].update(section=section, sections=[section] if section else [])
    return records


def pages(source, out):
    """Write pages.json, extracted.md, report.json and a PDF copy, like pdf_pipeline.py does."""
    out.mkdir(parents=True, exist_ok=True)
    flags = []
    text, flags = convert(source, out)
    rendered = out / f'{source.stem}.pdf'
    if not flags and not render(source, out):  # convert() has already rendered flagged files
        raise RuntimeError('LibreOffice is needed to make the PDF copy, and it did not produce one')
    if not rendered.exists():
        raise RuntimeError('LibreOffice is needed to make the PDF copy, and it did not produce one')
    if source.suffix.casefold() == '.docx':
        # Word has no pages until it is laid out, so the pages are those of the PDF copy.
        from pdf_pipeline import extract_pdf
        records = extract_pdf(rendered, out)
        with zipfile.ZipFile(source) as z:  # comments are not printed on the pages
            comments = [t for n in z.namelist() if n == 'word/comments.xml'
                        for t in paragraphs(ElementTree.fromstring(z.read(n)))]
        records[0]['notes'] += [f'comment: {c}' for c in comments]
        records[0]['note_items'] += [{'kind': 'comment', 'text': c} for c in comments]
        records[0]['markdown'] += ''.join(f'\n\n[comment: {c}]' for c in comments)
    else:
        records = slide_records(source, out, flags)
        (out / 'report.json').write_text(json.dumps({'source': str(source), 'pages': [
            {'page': r['page'], 'reasons': r['reasons'], 'flags': r['flags'],
             'flag_details': r['flag_details'], 'section': r['section'], 'sections': r['sections'], 'image': None} for r in records]}), encoding='utf-8')
    (out / 'pages.json').write_text(json.dumps(records), encoding='utf-8')
    (out / 'extracted.md').write_text('\n\n'.join(r['markdown'] for r in records), encoding='utf-8')
    return records


def main(argv=None):
    import vlm

    parser = argparse.ArgumentParser(description='Write structured pages and a review PDF from Word or PowerPoint.')
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    import ocr_guard
    ocr_guard.add_gpu_option(parser)
    vlm.add_options(parser)
    args = parser.parse_args(argv)
    vlm.check_options(parser, args)
    if args.gpu:
        ocr_guard.use_gpu()
    if args.source.suffix.casefold() not in ('.docx', '.pptx'):
        parser.error('source must be a .docx or .pptx file')
    source, output = args.source.resolve(), args.output.resolve()
    records = pages(source, output)
    conversion_metadata.write_metadata(output, source, 'office', 'extracted.md', 'pages', rendered=f'{source.stem}.pdf')
    print(f'{len(records)} pages written to {args.output}')
    if args.vlm:
        return vlm.review_folder(output, args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
