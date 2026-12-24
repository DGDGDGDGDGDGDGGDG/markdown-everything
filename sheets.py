"""Read spreadsheets and flag what code cannot read.

convert(source, folder) returns (markdown, flags). Flags are {'where', 'reason', 'view'}.
Reads hidden sheets, rows and columns, formulas with their last saved results, notes,
colours, merged cells, links, drop-down lists, chart data, text boxes and pictures (OCR).
Workbooks are read straight from their XML by xlsx_reader.
"""
import csv
import io
import datetime
import decimal
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from flagcodes import coded

import office
import xlsx_reader
from xlsx_reader import column_letter

A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
C = '{http://schemas.openxmlformats.org/drawingml/2006/chart}'
MAX_CELLS = 200000


def flag(where, reason, view=None):
    return {'where': where, 'reason': reason, 'view': view}


def literal(value):
    """Keep cell text literal inside a Markdown table, including HTML and CR."""
    text = str(value).replace('\r\n', '\n').replace('\r', '\n').replace('\n', ' / ')
    text = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return re.sub(r'([\\`*_{}\[\]|])', r'\\\1', text)


# One piece of a number format: a literal ("..", \\x, [$sym-409], a plain sign), a spacer (_x, *x),
# a colour, or the digit pattern.
FORMAT_PIECE = re.compile(r'''"(?P<quoted>[^"]*)"|\\(?P<escaped>.)|(?P<spacer>[_*].)
    |\[\$(?P<symbol>[^\]-]*)(?:-[^\]]*)?\]|(?P<colour>\[(?:black|blue|cyan|green|magenta|red|white|yellow|color\s*\d+)\])
    |(?P<general>general)|(?P<digits>(?:[\#0?]|\.(?=[\#0?])|(?<=[\#0?,]),|(?<=[\#0?])\.)+)|(?P<plain>[$£€¥()+\-: ])|(?P<other>.)''',
                          re.X | re.I | re.S)


def rounded(number, places, comma=''):
    """The number to so many places, exact halves going up as a spreadsheet rounds them."""
    with decimal.localcontext() as context:
        context.rounding = decimal.ROUND_HALF_UP
        return format(decimal.Decimal(f'{number:.15g}'), f'{comma}.{places}f')


def same_number(a, b):
    """Equal to the 15 significant digits a spreadsheet keeps, however large or small."""
    return f'{a:.15g}' == f'{b:.15g}'


def formatted_number(value, fmt):
    """(text, exact) as a number format without percent shows the value, or None when the format is not one
    that is understood (conditions, fractions, scientific notation, digits split by text).
    exact is False when the text does not give the stored value back."""
    parts = fmt_sections(fmt)
    index = 1 if value < 0 and len(parts) > 1 else 2 if value == 0 and len(parts) > 2 else 0
    before, after, pattern, general = [], [], None, False
    for piece in FORMAT_PIECE.finditer(parts[index]):
        kind, text = piece.lastgroup, piece[piece.lastgroup]
        if kind == 'other':
            return None
        if kind in ('digits', 'general'):
            if pattern is not None or general:
                return None
            pattern, general = (text, False) if kind == 'digits' else (None, True)
        elif kind not in ('spacer', 'colour'):
            (after if pattern is not None or general else before).append(text)
    sign = '-' if value < 0 and index == 0 else ''
    exact = True
    if general:
        digits = f'{abs(value):.15g}'
    elif pattern is None:  # only text is shown, such as the dash accountants use for zero
        digits, sign = '', ''
        exact = value == 0 and ''.join(before).strip(' $£€¥') == '-'
    else:
        scale = 1000 ** (len(pattern) - len(pattern.rstrip(',')))
        whole, _, places = pattern.rstrip(',').partition('.')
        if ',' in places:
            return None
        number = abs(value) / scale
        digits = rounded(number, len(places), ',' if ',' in whole else '')
        # Thousands or millions give the value back only where a K, M or B after the number says so.
        unit = ''.join(after).strip().lower()
        exact = (same_number(float(digits.replace(',', '')) * scale, abs(value))
                 and (scale == 1 or unit.startswith({1000: 'k', 1000 ** 2: 'm', 1000 ** 3: 'b'}.get(scale, ' '))))
        head, dot, tail = digits.partition('.')
        optional = len(places) - len(places.rstrip('#'))
        while optional and tail.endswith('0'):
            tail, optional = tail[:-1], optional - 1
        zeros = whole.count('0')
        if ',' not in whole:
            head = head.zfill(zeros)
        if not zeros and head == '0':
            head = ''
        digits = head + (dot if tail else '') + tail
    text = (sign + ''.join(before) + digits + ''.join(after)).strip()
    if value < 0 and index == 1 and not any(mark in text for mark in '-('):
        exact = False  # only the colour says it is negative
    return text, exact and bool(text)


def fmt_sections(fmt):
    """The ;-separated sections, leaving a ; that is quoted or escaped where it is."""
    parts = ['']
    for token in re.findall(r'"[^"]*"|\\.|[_*].|\[[^\]]*\]|.', fmt, re.S):
        if token == ';':
            parts.append('')
        else:
            parts[-1] += token
    return parts


def uncertain_format(fmt):
    # Percent formats beyond the simple ones are not reconstructed: a literal % must never be treated as scaling.
    if not fmt or fmt.lower() == 'general' or fmt == '@':
        return False
    if '%' in fmt:
        return bool(';' in fmt or re.search(r'"[^\"]*%[^\"]*"|\\%|\[[<>=]', fmt)
                    or '_' in fmt or '*' in fmt or fmt.count('%') > 1)
    return any(formatted_number(sample, fmt) is None for sample in (1.0, -1.0, 0.0))


# One piece of a date or time format. Anything else (eras, conditions) is not understood.
DATE_PIECE = re.compile(r'''"(?P<quoted>[^"]*)"|\\(?P<escaped>.)|(?P<spacer>[_*].)
    |(?P<elapsed>\[(?:h+|m+|s+)\])|\[\$(?P<symbol>[^\]-]*)(?:-(?P<locale>[^\]]*))?\]
    |(?P<colour>\[(?:black|blue|cyan|green|magenta|red|white|yellow|color\s*\d+)\])
    |(?P<half>am/pm|a/p)|(?P<fraction>(?<=s)\.0{1,3}|(?<=s\])\.0{1,3})|(?P<field>y+|m+|d+|h+|s+)
    |(?P<plain>[-/.,: ()$+])|(?P<other>.)''', re.X | re.I | re.S)
MONTHS = ('January February March April May June July August September October November December').split()
DAYS = 'Monday Tuesday Wednesday Thursday Friday Saturday Sunday'.split()


def english(locale):
    """True for a [$-409] style tag that keeps month and day names in English."""
    if not locale or locale.lower().startswith('en') or locale.upper() in ('F800', 'F400'):
        return True
    try:
        return int(locale, 16) & 0x3FF in (0, 9)
    except ValueError:
        return False


def date_pieces(fmt):
    """[kind, text] pieces of the first section of a date format, or None when it is not understood.
    m is told apart as month or minute ('n') by the hours before it or the seconds after it."""
    pieces, foreign = [], False
    for match in DATE_PIECE.finditer(fmt_sections(fmt)[0]):
        kind, text = match.lastgroup, match[match.lastgroup]
        if match['locale'] is not None or match['symbol'] is not None:
            foreign = foreign or not english(match['locale'])
            kind, text = 'plain', match['symbol']
        if kind == 'other':
            return None
        if kind == 'field':
            kind, text = text[0].lower(), text.lower()
        elif kind == 'elapsed':
            text = text.lower()
        elif kind in ('quoted', 'escaped'):
            kind = 'plain'
        if kind not in ('spacer', 'colour'):
            pieces.append([kind, text])
    fields = [p for p in pieces if p[0] in ('y', 'm', 'd', 'h', 's', 'elapsed')]
    for i, piece in enumerate(fields):
        if piece[0] == 'm' and len(piece[1]) <= 2:
            before = fields[i - 1] if i else ['', '']
            after = fields[i + 1] if i + 1 < len(fields) else ['', '']
            if before[0] == 'h' or before[1].startswith('[h') or after[0] == 's':
                piece[0] = 'n'
    if foreign and any(k in ('m', 'd') and len(t) > 2 for k, t in pieces):
        return None
    return pieces


def iso(value):
    """A date, time or length of time written in full."""
    if isinstance(value, datetime.timedelta):
        sign, value = '-' if value < datetime.timedelta() else '', abs(value)
        minutes, seconds = divmod(value.days * 86400 + value.seconds, 60)
        milli = f'.{value.microseconds // 1000:03d}' if value.microseconds else ''
        return f'{sign}{minutes // 60}:{minutes % 60:02d}:{seconds:02d}{milli}'
    if isinstance(value, datetime.datetime) and value.time() == datetime.time():
        return value.strftime('%Y-%m-%d')
    if not isinstance(value, (datetime.datetime, datetime.time)):
        return value.isoformat()
    precision = 'milliseconds' if value.microsecond else 'seconds' if value.second else 'minutes'
    if isinstance(value, datetime.time):
        return value.isoformat(precision)
    return value.isoformat(' ', precision)


def shown_date(value, fmt):
    """A date or time as its format shows it, followed by the full value when the text leaves part of
    it out or the day and month could be read either way. Formats not understood give the full value."""
    full = iso(value)
    pieces = date_pieces(fmt) if fmt else None
    fields = [(k, t) for k, t in pieces or [] if k in ('y', 'm', 'd', 'h', 'n', 's', 'elapsed')]
    if not fields:
        return full
    kinds = {k for k, _ in fields}
    day = value if isinstance(value, datetime.date) else None
    length = value if isinstance(value, datetime.timedelta) else None
    if length is not None:
        if 'elapsed' not in kinds or kinds & {'y', 'm', 'd'} or length < datetime.timedelta():
            return full
        unit = next(t[1] for k, t in fields if k == 'elapsed')
        total = length.days * 86400 + length.seconds
        hour, minute, second = total // 3600, total // 60 % 60, total % 60
        micro = length.microseconds
    else:
        if 'elapsed' in kinds or (day is None and kinds & {'y', 'm', 'd'}):
            return full
        clock = value if day is None else value.time()
        hour, minute, second, micro = clock.hour, clock.minute, clock.second, clock.microsecond
    half = any(k == 'half' for k, _ in pieces)
    places = max((len(t) - 1 for k, t in pieces if k == 'fraction'), default=0)
    out = []
    for kind, text in pieces:
        wide = len(text)
        if kind == 'y':
            out.append(f'{day.year % 100:02d}' if wide <= 2 else str(day.year))
        elif kind == 'm':
            name = MONTHS[day.month - 1]
            out.append(str(day.month) if wide == 1 else f'{day.month:02d}' if wide == 2
                       else name[:3] if wide == 3 else name[0] if wide == 5 else name)
        elif kind == 'd':
            name = DAYS[day.weekday()]
            out.append(str(day.day) if wide == 1 else f'{day.day:02d}' if wide == 2
                       else name[:3] if wide == 3 else name)
        elif kind == 'h':
            out.append(str((hour % 12 or 12) if half else hour).zfill(min(wide, 2)))
        elif kind in ('n', 's'):
            out.append(str(minute if kind == 'n' else second).zfill(min(wide, 2)))
        elif kind == 'elapsed':
            amount = {'h': total // 3600, 'm': total // 60, 's': total}[unit]
            out.append(str(amount).zfill(wide - 2))
        elif kind == 'fraction':
            out.append('.' + f'{micro:06d}'[:wide - 1])
        elif kind == 'half':
            letters = text.split('/')[0 if hour < 12 else 1]
            out.append(letters.upper() if wide > 3 else letters)
        else:
            out.append(text)
    text = ''.join(out).strip()
    if length is not None:  # the leading unit counts everything above it
        covered = {'h': {'h'}, 'm': {'h', 'n'}, 's': {'h', 'n', 's'}}[unit]
    else:
        covered = set()
    hidden = any(amount and kind not in kinds | covered for kind, amount in
                 (('h', hour), ('n', minute), ('s', second)))
    hidden = hidden or (micro and f'{micro:06d}'[places:].strip('0'))
    ambiguous = False
    if day is not None:
        # A two-digit year is read back as 1930 to 2029, as Excel reads it.
        short = all(len(t) <= 2 for k, t in fields if k == 'y')
        hidden = hidden or not {'y', 'm', 'd'} <= kinds or (short and not 1930 <= day.year <= 2029)
        order = [k for k, _ in fields if k in ('y', 'm', 'd')]
        numeric = all(len(t) <= 2 for k, t in fields if k == 'm')
        # Year first is clear with four digits (2025-01-02); with two (25/01/02) any of the three could be the year.
        year_first = order[:1] == ['y']
        ambiguous = (numeric and {'m', 'd'} <= kinds
                     and (short if year_first else day.month != day.day and day.day <= 12))
    return f'{literal(text)} (exact {full})' if hidden or ambiguous else literal(text)


def shown(value, fmt):
    """The value roughly as the spreadsheet displays it."""
    if isinstance(value, (datetime.date, datetime.time, datetime.timedelta)):
        return shown_date(value, fmt)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return literal(value)
    plain = f'{value:.15g}'
    if uncertain_format(fmt):
        return plain + ' (number format: ' + literal(fmt) + '; display not reconstructed)'
    if not fmt or fmt.lower() == 'general' or fmt == '@':
        return plain
    if '%' in fmt:
        places = re.search(r'\.(0+)%', fmt)
        text = rounded(value * 100, len(places[1]) if places else 0) + '%'
        return text if same_number(float(text[:-1]) / 100, value) else f'{text} (exact {plain})'
    text, exact = formatted_number(value, fmt)
    if exact:
        return literal(text)
    return f'{literal(text)} (exact {plain})' if text else plain


def table(rows):
    """rows is {row number: {column number: text}}."""
    columns = sorted({c for cells in rows.values() for c in cells})
    lines = ['| row | ' + ' | '.join(column_letter(c) for c in columns) + ' |',
             '|' + ' --- |' * (len(columns) + 1)]
    for number in sorted(rows):
        lines.append(f'| {number} | ' + ' | '.join(rows[number].get(c, '') for c in columns) + ' |')
    return '\n'.join(lines)


def listed(items, limit):
    return ', '.join(items[:limit]) + (f' and {len(items) - limit} more' if len(items) > limit else '')


def read_sheet(sheet, flags):
    name = sheet.name
    rows, colours, notes, links, uncached, covered = {}, {}, [], [], [], []
    uncertain = []
    cells = [sheet.cells[key] for key in sorted(sheet.cells)]
    cells = [c for c in cells if c.value is not None or c.formula is not None or c.comment is not None or c.link is not None]
    for cell in cells[:MAX_CELLS]:
        if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool) and uncertain_format(cell.number_format):
            uncertain.append(cell.coordinate)
        text = ''
        if cell.formula is not None:
            formula = ' '.join(cell.formula.splitlines()).replace('|', '\\|')
            if not cell.cached:
                uncached.append(cell.coordinate)
                text = f'{{{formula}}}'
            elif cell.value == '':
                text = f'"" {{{formula}}}'
            else:
                text = f'{shown(cell.value, cell.number_format)} {{{formula}}}'
        elif cell.value is not None:
            text = shown(cell.value, cell.number_format)
        if text and sheet.merge_anchor(cell.row, cell.column):
            covered.append(cell.coordinate)
        if cell.comment is not None:
            notes.append(f'{cell.coordinate}: {" ".join(cell.comment.split())}')
        if cell.link is not None:
            links.append(f"{cell.coordinate}: {cell.link or '(no address)'}")
        for kind, code in (('fill', cell.fill), ('font', cell.font_colour)):
            if code is not None and code not in ('FF000000', '00000000', 'theme 1'):
                colours.setdefault(f'{kind} {code}', []).append(cell.coordinate)
        if cell.strike:
            colours.setdefault('struck through', []).append(cell.coordinate)
        rows.setdefault(cell.row, {})[cell.column] = text

    parts = [f'## Sheet: {name}' + ('' if sheet.state == 'visible' else f' (HIDDEN sheet: {sheet.state})')]
    hidden_rows = [str(r) for r in sheet.hidden_rows]
    hidden_columns = [f'{column_letter(a)}-{column_letter(b)}' if b > a else column_letter(a)
                      for a, b in sheet.hidden_columns]
    if hidden_rows:
        parts.append('Hidden rows (still shown below): ' + listed(hidden_rows, 200))
    if hidden_columns:
        parts.append('Hidden columns (still shown below): ' + ', '.join(hidden_columns))
    parts.append(table(rows) if rows else '(no cell values)')
    if sheet.print_text:
        parts.append('Print headers and footers (source formatting and page fields retained):\n' +
                     '\n'.join('- ' + kind + ': ' + literal(text) for kind, text in sheet.print_text))
        flags.append(flag(f'Sheet {name}', coded('other', 'print headers or footers preserved as source; '
                          'formatting, page fields and rendered placement are not reconstructed')))
    if uncertain:
        flags.append(flag(f'Sheet {name}', coded('other', 'number format display not reconstructed; stored values and '
                          'source formats retained (first: ' + uncertain[0] + ')')))
    if sheet.merged:
        parts.append('Merged cells: ' + listed([xlsx_reader.range_text(b) for b in sheet.merged], 100))
    for title, lines in (('Cell notes', notes), ('Links', links)):
        if lines:
            parts.append(f'{title}:\n' + '\n'.join(f'- {line}' for line in lines))
    if colours:
        parts.append('Colours and strike-through (meaning not known):\n' + '\n'.join(
            f"- {kind}: {listed(where, 30)}" for kind, where in colours.items()))
    lists = [f'{where}: {rule}' for where, rule in sheet.validations]
    if lists:
        parts.append('Drop-down or input rules:\n' + '\n'.join(f'- {line}' for line in lists))
    if sheet.conditional:
        parts.append('Conditional formatting on: ' + ', '.join(sheet.conditional))
        flags.append(flag(f'Sheet {name}', coded('other', f'conditional formatting on {", ".join(sheet.conditional)}; the colours it '
                          'produces are not worked out by code'), 'rendered'))
    if uncached:
        flags.append(flag(f'Sheet {name}', coded('other', f'{len(uncached)} formulas have no saved result (first: {uncached[0]}); '
                          'open and save in Excel, or work them out')))
    if covered:
        flags.append(flag(f'Sheet {name}', coded('other', f'{len(covered)} cells inside merged ranges still hold values that Excel '
                          f'does not show (first: {covered[0]}); they are written out')))
    for problem in sheet.problems:
        flags.append(flag(f'Sheet {name}', coded('other', problem)))
    if len(cells) > MAX_CELLS:
        flags.append(flag(f'Sheet {name}', coded('other', f'only the first {MAX_CELLS} of {len(cells)} cells were written out')))
    return '\n\n'.join(parts)


def drawing_content(path, folder, flags):
    """Charts, text boxes, shapes and pictures, which are kept apart from the cells."""
    parts = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for number, name in enumerate(sorted(n for n in names if re.fullmatch(r'xl/charts/chart\d+\.xml', n)), 1):
            root = ElementTree.fromstring(z.read(name))
            title = ' '.join(t.text or '' for t in root.iter(A + 't')) or '(no title)'
            lines = [f'Chart {number}: {title}']
            for series in root.iter(C + 'ser'):
                refs = [f.text for f in series.iter(C + 'f')]
                saved = [v.text for v in series.iter(C + 'v')]
                lines.append(f"- series from {', '.join(refs)}; saved values: {', '.join(saved[:60])}")
            parts.append('\n'.join(lines))
            flags.append(flag(f'Chart {number}', coded('image', 'chart: its data is written out, but its appearance is not read'), 'rendered'))
        for name in (n for n in names if re.fullmatch(r'xl/drawings/drawing\d+\.xml', n)):
            root = ElementTree.fromstring(z.read(name))
            texts = office.paragraphs(root)
            shapes = sum(1 for e in root.iter() if e.tag.endswith('}sp') or e.tag.endswith('}cxnSp'))
            if texts:
                parts.append('Text in boxes and shapes:\n' + '\n'.join(f'- {t}' for t in texts))
            if shapes:
                flags.append(flag(Path(name).stem, coded('diagram', f'{shapes} drawn shapes or arrows; their arrangement is not read'), 'rendered'))
        media = sorted(n for n in names if n.startswith('xl/media/'))
        for number, name in enumerate(media, 1):
            target = folder / f'picture-{number}{Path(name).suffix.lower()}'
            target.write_bytes(z.read(name))
            words = office.ocr_words(target.read_bytes(), name)
            if words:
                parts.append(f'Words read from picture {number} (OCR, may be wrong): {words}')
            flags.append(flag(f'Picture {number}', coded('image', 'picture: code cannot tell what it shows' + office.unread_note(name)), target.name))
        for prefix, reason in (('xl/embeddings/', coded('other', 'embedded file inside the workbook was not opened')),
                               ('xl/diagrams/', coded('diagram', 'SmartArt diagram; only its text is certain')),
                               ('xl/externalLinks/', coded('other', 'links to another workbook; saved values may be out of date')),
                               ('xl/vbaProject', coded('other', 'contains macros, which were not read'))):
            if any(n.startswith(prefix) for n in names):
                flags.append(flag('Workbook', reason))
        smart = [t for n in names if re.fullmatch(r'xl/diagrams/data\d+\.xml', n)
                 for t in office.paragraphs(ElementTree.fromstring(z.read(n)))]
        if smart:
            parts.append('SmartArt text:\n' + '\n'.join(f'- {t}' for t in smart))
    return parts


def read_workbook(path, folder, flags):
    book = xlsx_reader.read(path)
    parts = [read_sheet(sheet, flags) for sheet in book.sheets]
    for problem in book.problems:
        flags.append(flag('Workbook', coded('other', problem)))
    if book.names:
        parts.append('Named ranges:\n' + '\n'.join(
            f'- {name}' + (f' (sheet {scope} only)' if scope is not None else '') + f': {value}'
            for name, value, scope in book.names))
    parts += drawing_content(path, folder, flags)
    return parts


def read_csv(path, flags):
    data = path.read_bytes()
    utf16 = data.startswith((b'\xff\xfe', b'\xfe\xff'))  # byte-order mark
    for encoding in (('utf-16',) if utf16 else ()) + ('utf-8-sig', 'cp1252'):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode('utf-8', errors='replace')
        flags.append(flag('File', coded('other', 'some characters could not be decoded')))
    if '\0' in text:
        flags.append(flag('File', coded('other', 'the text holds null characters, so its encoding was probably read wrongly '
                          '(for example UTF-16 without a byte-order mark)')))
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=',;\t|')
    except csv.Error:
        dialect = csv.excel
    try:
        parsed = list(csv.reader(io.StringIO(text, newline=''), dialect, strict=True))
    except csv.Error as exc:
        flags.append(flag('File', coded('other', f'malformed CSV quoting: {exc}; permissive recovery follows, verify fields')))
        parsed = list(csv.reader(io.StringIO(text, newline=''), dialect))
    rows = {i: {j: literal(v) for j, v in enumerate(row, 1)} for i, row in enumerate(parsed, 1)}
    return [table(rows) if rows else '(empty file)']


def read_old_workbook(path, flags):
    """.xls without LibreOffice: saved values and cell features, read by xlrd."""
    import legacy_office
    book = legacy_office.read_xls(path)
    flags.append(flag('File', coded('other', legacy_office.NOTICE.format(suffix='.xls') + ': cell values and formats only. '
                      'Formulas show only their saved results; charts, pictures, text boxes, drop-down rules, '
                      'conditional formatting, named ranges and macros are not read. Install LibreOffice for a '
                      'fuller reading.')))
    return [read_sheet(sheet, flags) for sheet in book.sheets]


def convert(source, folder):
    flags = []
    suffix = source.suffix.casefold()
    if suffix in ('.csv', '.tsv'):
        parts = read_csv(source, flags)
    elif suffix == '.xls' and not office.find_libreoffice():
        parts = read_old_workbook(source, flags)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            path = source
            if suffix == '.xls':
                soffice = office.find_libreoffice()
                subprocess.run([str(soffice), f'-env:UserInstallation={(Path(tmp) / "profile").as_uri()}', '--headless',
                                '--convert-to', 'xlsx', '--outdir', tmp, str(source)], check=True, capture_output=True, timeout=300)
                path = Path(tmp) / f'{source.stem}.xlsx'
            parts = read_workbook(path, folder, flags)
        if any(f['view'] == 'rendered' for f in flags):
            name = office.render(source, folder)
            for f in flags:
                if f['view'] == 'rendered':
                    f['view'] = name
    return '\n\n'.join(parts), flags
