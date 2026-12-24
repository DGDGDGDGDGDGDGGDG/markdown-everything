"""Read .doc, .ppt and .xls files when LibreOffice is not installed.

This is a fallback with less fidelity than the LibreOffice route. Every reader here
returns (markdown, flags) and leaves saying what was lost to its flags.
.doc follows Microsoft's [MS-DOC] layout and .ppt follows [MS-PPT], both read with
olefile; .xls is read with xlrd into the same model that .xlsx files use.
"""
import bisect
import functools
import io
import re
import struct
from flagcodes import coded

import xlsx_reader

SUFFIXES = ('.doc', '.ppt', '.xls')
NOTICE = ('LibreOffice was not found, so the built-in {suffix} reader was used. It is less complete than '
          'the LibreOffice route')
MAX_CHARS = 5_000_000


class Unreadable(ValueError):
    """The file cannot be read safely without LibreOffice; the message says why."""


def flag(where, reason):
    return {'where': where, 'reason': reason, 'view': None}


def refusing(read):
    """A damaged file ends in one clear message, whatever went wrong inside."""
    @functools.wraps(read)
    def safe(source):
        try:
            return read(source)
        except Unreadable:
            raise
        except Exception as exc:
            raise Unreadable(f'The built-in reader could not read this {source.suffix} file '
                             f'({type(exc).__name__}). Install LibreOffice or save a newer-format copy.') from exc
    return safe


def u16(data, at):
    return struct.unpack_from('<H', data, at)[0]


def u32(data, at):
    return struct.unpack_from('<I', data, at)[0]


def literal(text):
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def open_ole(source):
    import olefile
    if not olefile.isOleFile(str(source)):
        with open(source, 'rb') as stream:
            start = stream.read(512).lstrip()
        if start.startswith(b'PK'):
            kind = 'It looks like a newer Office file; rename it to .docx, .pptx or .xlsx.'
        elif start.startswith(b'{\\rtf'):
            kind = 'It is really an RTF file; install LibreOffice or save it as .docx.'
        else:
            kind = 'Open it in an Office program and save a .docx, .pptx or .xlsx copy.'
        raise Unreadable(f'This is not a binary {source.suffix} file. {kind}')
    try:
        return olefile.OleFileIO(str(source))
    except Exception as exc:
        raise Unreadable(f'This {source.suffix} file is damaged or cut short, so it cannot be read.') from exc


def stream_bytes(ole, name):
    if not ole.exists(name):
        raise Unreadable(f'The file has no "{name}" part, so it cannot be read.')
    return ole.openstream(name).read()


# ----- Word

PARAGRAPH_SPRMS = {0x2416: 'in_table', 0x2417: 'row_end', 0x244C: 'inner'}
CHARACTER_SPRMS = {0x0800: 'deleted', 0x083C: 'hidden'}


def sprms(data):
    """Yield (opcode, operand) from a list of Word property changes."""
    at = 0
    while at + 2 <= len(data):
        code = u16(data, at)
        at += 2
        kind = code >> 13
        if kind == 6:
            if at >= len(data):
                return
            if code == 0xD608:  # table definition: two-byte length
                size = u16(data, at) + 1
            else:
                size = data[at] + 1
        else:
            size = (1, 1, 2, 4, 2, 2, 0, 3)[kind]
        yield code, data[at:at + size]
        at += size


def formatted_pages(word, table, offset, length, paragraphs, data_stream):
    """Property runs as sorted (first byte, end byte, properties) from the FKP pages."""
    runs = []
    if not length or offset + length > len(table):
        return runs
    count = (length - 4) // 8
    for index in range(count):
        page = (u32(table, offset + 4 * (count + 1) + 4 * index) & 0x3FFFFF) * 512
        if page + 512 > len(word):
            continue
        block = word[page:page + 512]
        total = block[511]
        if (total + 1) * 4 + total * (13 if paragraphs else 1) > 511:
            continue
        for run in range(total):
            first, end = u32(block, 4 * run), u32(block, 4 * run + 4)
            entry = 4 * (total + 1) + run * (13 if paragraphs else 1)
            at = block[entry] * 2
            found = {}
            if at:
                if paragraphs:
                    size = block[at]
                    if size:
                        group = block[at + 1:at + 2 * size]
                    else:
                        group = block[at + 2:at + 2 + 2 * block[at + 1]]
                    if len(group) >= 2:
                        found['style'] = u16(group, 0)
                    group = group[2:]
                else:
                    group = block[at + 1:at + 1 + block[at]]
                pending = list(sprms(group))
                for code, operand in list(pending):
                    # Large property sets (common on table row ends) live in the Data stream.
                    if code in (0x6645, 0x6646) and len(operand) == 4:
                        where = u32(operand, 0)
                        if where + 2 <= len(data_stream):
                            pending += sprms(data_stream[where + 2:where + 2 + u16(data_stream, where)])
                names = PARAGRAPH_SPRMS if paragraphs else CHARACTER_SPRMS
                for code, operand in pending:
                    if code in names and operand:
                        found[names[code]] = operand[0] not in (0, 128)
            runs.append((first, end, found))
    runs.sort(key=lambda r: r[0])
    return runs


def properties(runs, starts, position):
    index = bisect.bisect_right(starts, position) - 1
    if index >= 0 and position < runs[index][1]:
        return runs[index][2]
    return {}


def word_text(ole):
    """The document's characters, where each sits in the file, and the parts they belong to."""
    word = stream_bytes(ole, 'WordDocument')
    if len(word) < 34 or u16(word, 0) != 0xA5EC or u16(word, 2) < 0x00C1:
        raise Unreadable('This .doc is from Word 95 or earlier (or is damaged). The built-in reader cannot '
                         'read it safely; install LibreOffice or save it as .docx.')
    bits = u16(word, 10)
    if bits & 0x0100:
        raise Unreadable('This .doc is password protected. Save an unprotected .docx copy.')
    table = stream_bytes(ole, '1Table' if bits & 0x0200 else '0Table')
    at = 32
    at += 2 + u16(word, at) * 2
    longs = at + 2
    at = longs + u16(word, at) * 4
    pairs = at + 2

    def location(number):
        return u32(word, pairs + 8 * number), u32(word, pairs + 8 * number + 4)

    lengths = [u32(word, longs + 4 * i) for i in range(3, 11)]
    offset, size = location(33)
    clx = table[offset:offset + size]
    at = 0
    while at + 3 <= len(clx) and clx[at] == 1:
        at += 3 + u16(clx, at + 1)
    if at + 5 > len(clx) or clx[at] != 2:
        raise Unreadable('The text index of this .doc is damaged.')
    pieces = clx[at + 5:at + 5 + u32(clx, at + 1)]
    count = (len(pieces) - 4) // 12
    chars, places, total = [], [], 0
    for index in range(count):
        first, end = u32(pieces, 4 * index), u32(pieces, 4 * index + 4)
        place = u32(pieces, 4 * (count + 1) + 8 * index + 2)
        narrow = bool(place & 0x40000000)
        start = (place & 0x3FFFFFFF) // 2 if narrow else place & 0x3FFFFFFF
        width = 1 if narrow else 2
        length = end - first
        total += max(length, 0)
        if length < 0 or start + length * width > len(word) or total > MAX_CHARS:
            raise Unreadable('The text index of this .doc is damaged.')
        raw = word[start:start + length * width]
        if narrow:
            chars.extend(raw.decode('cp1252', errors='replace'))
        else:
            chars.extend(chr(u16(raw, i)) for i in range(0, len(raw), 2))
        places.extend(range(start, start + length * width, width))
    data = ole.openstream('Data').read() if ole.exists('Data') else b''
    paragraph_runs = formatted_pages(word, table, *location(13), True, data)
    character_runs = formatted_pages(word, table, *location(12), False, data)
    return chars, places, lengths, paragraph_runs, character_runs


def word_part(chars, places, first, end, paragraph_runs, character_runs, seen):
    """Markdown blocks for one part of a Word file (body, footnotes, headers and so on)."""
    paragraph_starts = [r[0] for r in paragraph_runs]
    character_starts = [r[0] for r in character_runs]
    blocks, text, fields, row, cell, rows, marked = [], [], [], [], [], [], []

    def take():
        value = ''.join(text).strip()
        text.clear()
        return value

    def close_table():
        if row or cell:
            rows.append(row + ([' / '.join(cell)] if cell else []))
            row.clear()
            cell.clear()
        if rows:
            width = max(map(len, rows))
            if width > 100:  # Word allows 63 columns; more means the rows were not found
                blocks.extend(' | '.join(r) for r in rows)
                seen.add('table')
                rows.clear()
                return
            lines = ['| ' + ' | '.join(r + [''] * (width - len(r))) + ' |' for r in rows]
            lines.insert(1, '|' + ' --- |' * width)
            blocks.append('\n'.join(lines))
            if any(len(r) != width for r in rows):
                seen.add('ragged')
            seen.add('table')
            rows.clear()

    deleted = []
    for index in range(first, min(end, len(chars))):
        char = chars[index]
        if char == '\x13':
            fields.append(False)
            continue
        if char == '\x14':
            if fields:
                fields[-1] = True
            continue
        if char == '\x15':
            if fields:
                fields.pop()
            continue
        if not all(fields):
            continue
        state = properties(character_runs, character_starts, places[index])
        if (state.get('deleted') or state.get('hidden')) and char >= ' ':
            deleted.append(char)
        elif deleted:
            marked.append(''.join(deleted))
            deleted.clear()
        if char in '\r\x07\x0c':
            state = properties(paragraph_runs, paragraph_starts, places[index])
            value = take()
            if char == '\x07':
                if state.get('row_end'):
                    if cell:
                        row.append(' / '.join(cell))
                        cell.clear()
                    rows.append(list(row))
                    row.clear()
                else:
                    cell.append(literal(value).replace('|', '\\|').replace('\n', ' / '))
                    row.append(' / '.join(c for c in cell if c))
                    cell.clear()
            elif state.get('in_table') and char == '\r':
                if value:
                    cell.append(literal(value).replace('|', '\\|').replace('\n', ' / '))
            else:
                close_table()
                if value:
                    level = state.get('style', 0)
                    mark = '#' * min(level, 6) + ' ' if 1 <= level <= 9 else ''
                    blocks.append(mark + literal(value).replace('\n', '  \n'))
        elif char == '\x0b':
            text.append('\n')
        elif char in '\x01\x08':
            seen.add('picture')
        elif char == '\x1e':
            text.append('-')
        elif char == '\t' or char >= ' ':
            text.append(char)
    if deleted:
        marked.append(''.join(deleted))
    value = take()
    close_table()
    if value:
        blocks.append(literal(value))
    return blocks, marked


@refusing
def read_doc(source):
    with open_ole(source) as ole:
        chars, places, lengths, paragraph_runs, character_runs = word_text(ole)
        embedded = ole.exists('ObjectPool') or ole.exists('Macros')
    body, footnotes, headers, _, comments, endnotes, boxes, header_boxes = lengths
    parts, marked, seen, flags, at = [], [], set(), [], 0
    for title, length in (('', body), ('Footnotes', footnotes), ('Headers and footers', headers),
                          (None, lengths[3]), ('Comments', comments), ('Endnotes', endnotes),
                          ('Text boxes', boxes), ('Text boxes in headers and footers', header_boxes)):
        if title is not None and length:
            blocks, found = word_part(chars, places, at, at + length, paragraph_runs, character_runs, seen)
            marked += found
            if title == 'Headers and footers':
                blocks = list(dict.fromkeys(blocks))
            if blocks:
                parts += ([f'## {title}'] if title else []) + blocks
        at += length
    flags.append(flag('File', coded('other', NOTICE.format(suffix='.doc') + ': text, heading styles and simple tables only. '
                      'List numbers and bullets, pictures, charts, equations, layout and character formatting '
                      'are not read. Install LibreOffice for a fuller reading.')))
    if 'table' in seen:
        flags.append(flag('Tables', coded('table', 'merged or nested cells are not reconstructed, so columns may be out of line'
                          + (' (rows have different numbers of cells here)' if 'ragged' in seen else ''))))
    if 'picture' in seen:
        flags.append(flag('Pictures', coded('image', 'pictures or drawings are present and were not read')))
    if marked:
        parts += ['## Text marked as deleted or hidden (also included above)'] + [f'- {literal(m)}' for m in marked]
        flags.append(flag('File', coded('other', 'some text is marked as tracked deletion or hidden; it is included and listed at the end')))
    if embedded:
        flags.append(flag('File', coded('other', 'embedded objects or macros were not read')))
    return '\n\n'.join(parts), flags


# ----- PowerPoint

TITLE_TYPES = (0, 6)


def records(data, start, end):
    """Yield (type, instance, body start, body end, is container) without trusting lengths."""
    at = start
    while at + 8 <= end:
        first, kind, size = struct.unpack_from('<HHI', data, at)
        at += 8
        if size > end - at:
            return
        yield kind, first >> 4, at, at + size, first & 0xF == 0xF
        at += size


def walk(data, start, end, depth=0):
    for record in records(data, start, end):
        yield record
        if record[4] and depth < 40:
            yield from walk(data, record[2], record[3], depth + 1)


def atom_text(data, kind, start, end):
    if kind == 0x0FA0:
        return data[start:end].decode('utf-16-le', errors='replace')
    return data[start:end].decode('latin-1')


def text_groups(data, start, end):
    """[(text type, text or None, outline reference or None)] in the order stored."""
    groups, kind_of_text = [], 4
    for kind, _, a, b, _ in walk(data, start, end):
        if kind == 0x0F9F and b - a >= 4:
            kind_of_text = u32(data, a)
        elif kind in (0x0FA0, 0x0FA8):
            groups.append((kind_of_text, atom_text(data, kind, a, b), None))
        elif kind == 0x0F9E and b - a >= 4:
            groups.append((kind_of_text, None, u32(data, a)))
    return groups


def persisted(ole, data):
    """Where each live object is, following the chain of saves from newest to oldest."""
    user = stream_bytes(ole, 'Current User')
    if len(user) < 20:
        raise Unreadable('This .ppt is damaged.')
    if u32(user, 12) == 0xF3D1C4DF:
        raise Unreadable('This .ppt is password protected. Save an unprotected .pptx copy.')
    edit, places, document, visited = u32(user, 16), {}, None, set()
    while edit and edit not in visited and edit + 28 <= len(data):
        visited.add(edit)
        body = edit + 8
        if u16(data, edit + 2) != 0x0FF5:
            break
        previous, directory = u32(data, body + 8), u32(data, body + 12)
        if document is None:
            document = u32(data, body + 16)
        for kind, _, a, b, _ in records(data, directory, len(data)):
            at = a
            while kind == 0x1772 and at + 4 <= b:
                entry = u32(data, at)
                first, count = entry & 0xFFFFF, entry >> 20
                at += 4
                for number in range(min(count, (b - at) // 4)):
                    places.setdefault(first + number, u32(data, at + 4 * number))
                at += 4 * count
            break
        edit = previous
    if document not in places:
        raise Unreadable('The slide index of this .ppt is damaged, or it is older than PowerPoint 97. '
                         'Install LibreOffice or save it as .pptx.')
    return places, document


def container(data, offset, wanted):
    if offset is None or offset + 8 > len(data):
        return None
    for kind, _, a, b, _ in records(data, offset, len(data)):
        return (a, b) if kind == wanted else None


def slide_lists(data, start, end):
    """{0: slides, 2: notes pages}, each [(object id, slide id, outline texts)]."""
    lists = {}
    for kind, instance, a, b, _ in records(data, start, end):
        if kind != 0x0FF0:
            continue
        entries, kind_of_text = lists.setdefault(instance, []), 4
        for inner, _, x, y, _ in records(data, a, b):
            if inner == 0x03F3 and y - x >= 16:
                entries.append((u32(data, x), u32(data, x + 12), []))
            elif inner == 0x0F9F and y - x >= 4:
                kind_of_text = u32(data, x)
            elif inner in (0x0FA0, 0x0FA8) and entries:
                entries[-1][2].append((kind_of_text, atom_text(data, inner, x, y)))
    return lists


def slide_text(data, bounds, outline):
    """[(text type, text)] for a slide: its shapes in drawing order, then any outline text left."""
    found, used = [], set()
    for kind_of_text, text, reference in text_groups(data, *bounds):
        if reference is not None and reference < len(outline):
            used.add(reference)
            found.append(outline[reference])
        elif text is not None:
            found.append((kind_of_text, text))
    have = {t for _, t in found}
    found += [item for index, item in enumerate(outline) if index not in used and item[1] not in have]
    return found


def lines_of(text):
    cleaned = (literal(line.strip()) for line in re.split(r'[\r\x0b]', text))
    return [line for line in cleaned if line and line != '*']  # '*' stands for slide numbers and dates


@refusing
def read_ppt(source):
    with open_ole(source) as ole:
        data = stream_bytes(ole, 'PowerPoint Document')
        places, document = persisted(ole, data)
        pictures = ole.exists('Pictures')
    bounds = container(data, places[document], 1000)
    if not bounds:
        raise Unreadable('The slide index of this .ppt is damaged.')
    lists = slide_lists(data, *bounds)
    notes = {}
    for reference, _, outline in lists.get(2, []):
        page = container(data, places.get(reference), 1008)
        if not page:
            continue
        for kind, _, a, b, _ in records(data, *page):
            if kind == 0x03F1 and b - a >= 4:
                notes[u32(data, a)] = [line for _, text in slide_text(data, page, outline) for line in lines_of(text)]
    parts, flags = [], [flag('File', coded('other', NOTICE.format(suffix='.ppt') + ': slide text, titles and speaker notes only. '
                             'Tables, charts and SmartArt come out as loose text or not at all, and pictures, '
                             'reading order and layout are not read. Install LibreOffice for a fuller reading.'))]
    for number, (reference, slide_id, outline) in enumerate(lists.get(0, []), 1):
        slide = container(data, places.get(reference), 1006)
        if not slide:
            parts.append(f'## Slide {number}')
            flags.append(flag(f'Slide {number}', coded('other', 'this slide could not be read')))
            continue
        hidden = any(kind == 0x03F9 and b - a >= 12 and u16(data, a + 10) & 4
                     for kind, _, a, b, _ in records(data, *slide))
        parts.append(f'## Slide {number}' + (' (hidden slide)' if hidden else ''))
        texts = slide_text(data, slide, outline)
        for kind_of_text, text in sorted(texts, key=lambda item: item[0] not in TITLE_TYPES):
            lines = lines_of(text)
            if kind_of_text in TITLE_TYPES and lines:
                parts.append('### ' + ' '.join(lines))
            elif lines:
                parts.append('\n\n'.join(lines))
        if notes.get(slide_id):
            parts.append('### Speaker notes:\n' + '\n'.join(f'- {line}' for line in notes[slide_id]))
    if not lists.get(0):
        flags.append(flag('File', coded('other', 'no slides were found')))
    if pictures:
        flags.append(flag('Pictures', coded('image', 'the file holds pictures, which were not read')))
    return '\n\n'.join(parts), flags


# ----- Excel

@refusing
def read_xls(source):
    """An .xls workbook as an xlsx_reader.Workbook, so it is written out like an .xlsx one."""
    import xlrd
    # xlrd's own container reader can loop without end on a damaged file, so olefile unpacks it.
    with open_ole(source) as ole:
        name = next((n for n in ('Workbook', 'Book') if ole.exists(n)), None)
        try:
            data = stream_bytes(ole, name or 'Workbook')
        except Unreadable:
            raise
        except Exception as exc:
            raise Unreadable('This .xls file is damaged or cut short, so it cannot be read.') from exc
    try:
        old = xlrd.open_workbook(file_contents=data, formatting_info=True, logfile=io.StringIO())
    except Exception as exc:
        reason = ('It is password protected.' if 'encrypt' in str(exc).lower()
                  else f'It could not be read ({type(exc).__name__}).')
        raise Unreadable(f'{reason} Install LibreOffice or save it as .xlsx.') from exc

    def colour(index):
        rgb = old.colour_map.get(index)
        return 'FF%02X%02X%02X' % rgb if rgb else None

    book = xlsx_reader.Workbook()
    book.date1904 = bool(old.datemode)
    for raw in old.sheets():
        sheet = xlsx_reader.Sheet(raw.name, ('visible', 'hidden', 'veryHidden')[min(raw.visibility, 2)])
        book.sheets.append(sheet)
        for r in range(raw.nrows):
            for c in range(raw.row_len(r)):
                item = raw.cell(r, c)
                if item.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    continue
                cell = sheet.cell(r + 1, c + 1)
                style = old.xf_list[item.xf_index]
                cell.number_format = old.format_map[style.format_key].format_str
                if style.format_key in (14, 22):  # as in .xlsx files
                    cell.number_format = xlsx_reader.BUILTIN_FORMATS[style.format_key]
                font = old.font_list[style.font_index]
                cell.strike = bool(font.struck_out)
                if font.colour_index not in (8, 32767):  # black and automatic
                    cell.font_colour = colour(font.colour_index)
                if style.background.fill_pattern:
                    cell.fill = colour(style.background.pattern_colour_index)
                value = item.value
                if item.ctype == xlrd.XL_CELL_DATE:
                    try:
                        if xlsx_reader.is_elapsed_format(cell.number_format):
                            value = xlsx_reader.serial_to_date(value, old.datemode, elapsed=True)
                        else:
                            value = xlrd.xldate_as_datetime(value, old.datemode)
                            if 0 <= item.value < 1:
                                value = value.time()
                    except Exception:
                        sheet.problem('date', f'{cell.coordinate}: a date could not be read; its number is shown')
                elif item.ctype == xlrd.XL_CELL_BOOLEAN:
                    value = bool(value)
                elif item.ctype == xlrd.XL_CELL_ERROR:
                    value = xlrd.error_text_from_code.get(value, '#ERROR')
                elif item.ctype == xlrd.XL_CELL_NUMBER and value.is_integer() and abs(value) < 1e15:
                    value = int(value)
                cell.value = value
        for (r, c), note in raw.cell_note_map.items():
            sheet.cell(r + 1, c + 1).comment = note.text
        for (r, c), link in raw.hyperlink_map.items():
            sheet.cell(r + 1, c + 1).link = link.url_or_path or link.textmark or ''
        sheet.hidden_rows = sorted(r + 1 for r, info in raw.rowinfo_map.items() if info.hidden)
        for c in sorted(c for c, info in raw.colinfo_map.items() if info.hidden):
            if sheet.hidden_columns and sheet.hidden_columns[-1][1] == c:
                sheet.hidden_columns[-1] = (sheet.hidden_columns[-1][0], c + 1)
            else:
                sheet.hidden_columns.append((c + 1, c + 1))
        sheet.merged = [(r1 + 1, c1 + 1, r2, c2) for r1, r2, c1, c2 in raw.merged_cells]
    return book
