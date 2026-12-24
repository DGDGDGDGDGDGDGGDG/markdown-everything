"""Read .xlsx and .xlsm workbooks straight from their XML parts.

read(path) returns a Workbook. Each Sheet holds its cells as {(row, column): Cell}, where a
Cell keeps its value (the last saved result for formulas), its formula, number format,
colours, note and link, plus the sheet's hidden rows and columns, merged ranges, drop-down
rules and conditional-formatting ranges. Anything the reader could not take at face value
is listed in Sheet.problems or Workbook.problems, so the caller can flag it.

Element and attribute names are matched without their namespace, so both the usual
(transitional) files and strict Office Open XML files are read.
"""
import datetime
import posixpath
import re
import zipfile
from xml.etree import ElementTree

MAX_ROW = 1048576
MAX_COLUMN = 16384
MAX_LINK_CELLS = 10000

# Built-in number formats from the Office Open XML standard (ECMA-376 part 1, 18.8.30).
# Other ids below 164 depend on the reader's language (for example East Asian dates).
# 14 and 22 follow the computer's region; they are written as US English Excel shows them.
BUILTIN_FORMATS = {
    0: 'General', 1: '0', 2: '0.00', 3: '#,##0', 4: '#,##0.00',
    5: '"$"#,##0_);("$"#,##0)', 6: '"$"#,##0_);[Red]("$"#,##0)',
    7: '"$"#,##0.00_);("$"#,##0.00)', 8: '"$"#,##0.00_);[Red]("$"#,##0.00)',
    9: '0%', 10: '0.00%', 11: '0.00E+00', 12: '# ?/?', 13: '# ??/??',
    14: 'm/d/yyyy', 15: 'd-mmm-yy', 16: 'd-mmm', 17: 'mmm-yy', 18: 'h:mm AM/PM',
    19: 'h:mm:ss AM/PM', 20: 'h:mm', 21: 'h:mm:ss', 22: 'm/d/yyyy h:mm',
    37: '#,##0_);(#,##0)', 38: '#,##0_);[Red](#,##0)', 39: '#,##0.00_);(#,##0.00)',
    40: '#,##0.00_);[Red](#,##0.00)',
    41: r'_(* #,##0_);_(* \(#,##0\);_(* "-"_);_(@_)',
    42: r'_("$"* #,##0_);_("$"* \(#,##0\);_("$"* "-"_);_(@_)',
    43: r'_(* #,##0.00_);_(* \(#,##0.00\);_(* "-"??_);_(@_)',
    44: r'_("$"* #,##0.00_)_("$"* \(#,##0.00\)_("$"* "-"??_)_(@_)',
    45: 'mm:ss', 46: '[h]:mm:ss', 47: 'mmss.0', 48: '##0.0E+0', 49: '@',
}
WINDOWS_EPOCH = datetime.datetime(1899, 12, 30)
MAC_EPOCH = datetime.datetime(1904, 1, 1)
RESERVED_NAME = re.compile(r'_xlnm\.(Print_Area|Print_Titles|Criteria|_FilterDatabase|Extract|'
                           r'Consolidate_Area|Sheet_Title)')


def local(tag):
    return tag.rsplit('}', 1)[-1]


def children(element, name):
    return [child for child in element if local(child.tag) == name]


def child(element, name):
    return next((c for c in element if local(c.tag) == name), None)


def descendants(element, name):
    return [e for e in element.iter() if local(e.tag) == name]


def rel_id(element):
    """The r:id attribute, whatever prefix its namespace has."""
    return next((v for k, v in element.attrib.items() if k.endswith('}id')), None)


def true(value, default=False):
    if value is None:
        return default
    return value.strip().lower() not in ('0', 'false', 'f', 'off', '')


ESCAPE = re.compile(r'_x([0-9A-Fa-f]{4})_')


def unescape(text):
    """Excel writes characters XML cannot hold as _xHHHH_ (and a literal '_x' as _x005F_x)."""
    return ESCAPE.sub(lambda m: chr(int(m[1], 16)), text) if '_x' in text else text


def plain_text(element):
    """Text of a string item: its own <t> and its runs' <t>, without phonetic guides."""
    parts = []
    for part in element:
        name = local(part.tag)
        if name == 't':
            parts.append(part.text or '')
        elif name == 'r':
            parts.extend(t.text or '' for t in children(part, 't'))
    return unescape(''.join(parts))


# ----- cell references
def column_letter(number):
    letters = ''
    while number > 0:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def column_number(letters):
    number = 0
    for letter in letters.upper():
        number = number * 26 + ord(letter) - 64
    return number


CELL = re.compile(r'\$?([A-Za-z]{1,3})\$?(\d+)')


def parse_cell(ref):
    match = CELL.fullmatch(ref.strip())
    if not match:
        raise ValueError(f'not a cell reference: {ref!r}')
    return int(match[2]), column_number(match[1])


def parse_range(ref):
    """'A1:B2' or 'A1' as (first row, first column, last row, last column)."""
    first, _, last = ref.strip().partition(':')
    r1, c1 = parse_cell(first)
    r2, c2 = parse_cell(last) if last else (r1, c1)
    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def range_text(bounds):
    r1, c1, r2, c2 = bounds
    start = f'{column_letter(c1)}{r1}'
    return start if (r1, c1) == (r2, c2) else f'{start}:{column_letter(c2)}{r2}'


def tidy_sqref(sqref):
    """A space-separated range list, each range tidied and sorted column first."""
    try:
        ranges = [parse_range(part) for part in sqref.split()]
    except ValueError:
        return sqref.strip()
    return ' '.join(range_text(b) for b in sorted(ranges, key=lambda b: (b[1], b[0], b[3], b[2])))


# ----- number formats and dates
STRIP = re.compile(r'".*?"|\[(?!hh?\]|mm?\]|ss?\])[^\]]*\]')
ELAPSED = re.compile(r'\[(?:hh?|mm?|ss?)\]', re.I)


def is_date_format(code):
    """True when the first section of a format code shows days, months, years or times."""
    first = STRIP.sub('', code.split(';')[0])
    return re.search(r'(?<![_\\])[dmhysDMHYS]', first) is not None


def is_elapsed_format(code):
    """[h]:mm and the like show a length of time, not a time of day."""
    return ELAPSED.search(code.split(';')[0]) is not None


def serial_to_date(value, date1904=False, elapsed=False):
    """An Excel date serial number as datetime, time (under one day) or timedelta (elapsed)."""
    if elapsed:
        length = datetime.timedelta(days=value)
        if length.microseconds:
            length = datetime.timedelta(seconds=length.total_seconds() // 1,
                                        microseconds=round(length.microseconds, -3))
        return length
    day, fraction = divmod(value, 1)
    within = datetime.timedelta(milliseconds=round(fraction * 86400000))
    if 0 <= value < 1 and within.days == 0:
        minutes, seconds = divmod(within.seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return datetime.time(hours, minutes, seconds, within.microseconds)
    if 0 < value < 60 and not date1904:
        day += 1  # Excel counts a 29 February 1900 that never existed
    return (MAC_EPOCH if date1904 else WINDOWS_EPOCH) + datetime.timedelta(days=day) + within


def iso_date(text):
    """A t="d" cell, stored as ISO 8601 text."""
    text = text.strip().rstrip('Z')
    try:
        return datetime.datetime.fromisoformat(text)
    except ValueError:
        return datetime.time.fromisoformat(text)


def number(text):
    text = text.strip()
    return float(text) if any(c in text for c in '.eE') else int(text)


# ----- shared formulas
FORMULA_TOKEN = re.compile(r'''
    (?P<string>"(?:[^"]|"")*")
  | (?P<quoted>'(?:[^']|'')*')
  | (?P<bracket>\[)
  | (?P<error>\#[A-Za-z0-9/]+[!?]?)
  | (?P<rows>\$?\d+:\$?\d+)(?![\w.(!])
  | (?P<number>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
  | (?P<columns>\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3})(?![\w.(!])
  | (?P<cell>\$?[A-Za-z]{1,3}\$?\d+)(?![\w.(!\[])
  | (?P<name>(?:[^\W\d]|\\)[\w.\\?]*)
  | (?P<other>.)
''', re.X | re.S)


def shift_formula(formula, rows, columns):
    """Move the relative references of a formula by rows and columns, as Excel does when
    it fills a shared formula across cells. References pushed off the sheet become #REF!."""

    def move_row(text):
        if text.startswith('$'):
            return text
        moved = int(text) + rows
        if not 1 <= moved <= MAX_ROW:
            raise OverflowError
        return str(moved)

    def move_column(text):
        if text.startswith('$'):
            return text
        moved = column_number(text) + columns
        if not 1 <= moved <= MAX_COLUMN:
            raise OverflowError
        return column_letter(moved)

    out, at = [], 0
    while at < len(formula):
        match = FORMULA_TOKEN.match(formula, at)
        kind, text = match.lastgroup, match[0]
        if kind == 'bracket':  # external book [1], or a table reference Table1[[#This Row],[Cost]]
            depth, end = 0, at
            while end < len(formula):
                depth += {'[': 1, ']': -1}.get(formula[end], 0)
                end += 1
                if depth == 0:
                    break
            text = formula[at:end]
        else:
            end = match.end()
            try:
                if kind == 'rows':
                    first, last = text.split(':')
                    text = f'{move_row(first)}:{move_row(last)}'
                elif kind == 'columns':
                    first, last = text.split(':')
                    text = f'{move_column(first)}:{move_column(last)}'
                elif kind == 'cell':
                    part = re.fullmatch(r'(\$?[A-Za-z]{1,3})(\$?\d+)', text)
                    if column_number(part[1].lstrip('$')) <= MAX_COLUMN and 1 <= int(part[2].lstrip('$')) <= MAX_ROW:
                        text = move_column(part[1]) + move_row(part[2])
                    # otherwise it is a name such as TAX2025, not a cell
            except OverflowError:
                text = '#REF!'
        out.append(text)
        at = end
    return ''.join(out)


# ----- the workbook
class Cell:
    __slots__ = ('row', 'column', 'value', 'formula', 'cached', 'number_format', 'fill', 'font_colour',
                 'strike', 'comment', 'link', 'style')

    def __init__(self, row, column):
        self.row, self.column = row, column
        self.value = self.formula = self.comment = self.link = None
        self.cached = True
        self.number_format, self.fill, self.font_colour, self.strike, self.style = 'General', None, None, False, 0

    @property
    def coordinate(self):
        return f'{column_letter(self.column)}{self.row}'


class Sheet:
    def __init__(self, name, state):
        self.name, self.state = name, state
        self.cells = {}
        self.hidden_rows, self.hidden_columns, self.merged = [], [], []
        self.validations, self.conditional = [], []
        self.print_text = []
        self._problems = {}

    def problem(self, key, message):
        """Keep the first message of each kind and count the rest."""
        first, count = self._problems.get(key, (message, 0))
        self._problems[key] = (first, count + 1)

    @property
    def problems(self):
        return [first + (f' (and {count - 1} more like it)' if count > 1 else '')
                for first, count in self._problems.values()]

    def cell(self, row, column):
        if (row, column) not in self.cells:
            self.cells[(row, column)] = Cell(row, column)
        return self.cells[(row, column)]

    def merge_anchor(self, row, column):
        """The top-left cell of the merged range covering (row, column), if it is covered but not top-left."""
        if getattr(self, '_merged_count', None) != len(self.merged):  # index the ranges by row once
            self._merged_count, self._merged_by_row, self._merged_tall = len(self.merged), {}, []
            for bounds in self.merged:
                if bounds[2] - bounds[0] > 10000:
                    self._merged_tall.append(bounds)  # rare: checked one by one
                    continue
                for r in range(bounds[0], bounds[2] + 1):
                    self._merged_by_row.setdefault(r, []).append(bounds)
        for r1, c1, r2, c2 in self._merged_by_row.get(row, []) + self._merged_tall:
            if r1 <= row <= r2 and c1 <= column <= c2 and (row, column) != (r1, c1):
                return r1, c1
        return None


class Workbook:
    def __init__(self):
        self.sheets, self.names, self.problems = [], [], []
        self.date1904 = False


class Package:
    """The zip file and its relationship parts."""

    def __init__(self, path):
        self.zip = zipfile.ZipFile(path)
        self.parts = {name.lower(): name for name in self.zip.namelist()}

    def exists(self, part):
        return part is not None and part.lower() in self.parts

    def read(self, part):
        return self.zip.read(self.parts[part.lower()])

    def xml(self, part):
        return ElementTree.fromstring(self.read(part))

    def open(self, part):
        return self.zip.open(self.parts[part.lower()])

    def rels(self, part):
        """{id: (type, target part or URL, external)} for a part."""
        folder, name = posixpath.split(part)
        rels_part = posixpath.join(folder, '_rels', name + '.rels')
        found = {}
        if not self.exists(rels_part):
            return found
        for rel in self.xml(rels_part):
            target = rel.get('Target', '')
            external = rel.get('TargetMode', '').lower() == 'external'
            if not external:
                target = posixpath.normpath(target.lstrip('/') if target.startswith('/')
                                            else posixpath.join(folder, target))
            found[rel.get('Id')] = (rel.get('Type', '').rsplit('/', 1)[-1], target, external)
        return found


def read_styles(package, part):
    """Per cell style (xf index): number format code, whether it is a date, colours, strike-through."""
    styles = []
    if not package.exists(part):
        return [{'format': 'General', 'format_id': 0, 'fill': None, 'font_colour': None, 'strike': False}]
    root = package.xml(part)
    custom = {}
    for block in children(root, 'numFmts'):
        for fmt in children(block, 'numFmt'):
            custom[int(fmt.get('numFmtId'))] = fmt.get('formatCode', '')
    fonts, fills = [], []
    for block in children(root, 'fonts'):
        for font in children(block, 'font'):
            strike = child(font, 'strike')
            fonts.append((colour_code(child(font, 'color')), strike is not None and true(strike.get('val'), True)))
    for block in children(root, 'fills'):
        for fill in children(block, 'fill'):
            pattern, gradient = child(fill, 'patternFill'), child(fill, 'gradientFill')
            if gradient is not None:
                fills.append('gradient')
            elif pattern is not None and pattern.get('patternType', 'none') != 'none':
                fills.append(colour_code(child(pattern, 'fgColor')) or '00000000')
            else:
                fills.append(None)
    for block in children(root, 'cellXfs'):
        for xf in children(block, 'xf'):
            fmt_id = int(xf.get('numFmtId', 0))
            code = custom.get(fmt_id, BUILTIN_FORMATS.get(fmt_id))
            font_id, fill_id = int(xf.get('fontId', 0)), int(xf.get('fillId', 0))
            colour, strike = fonts[font_id] if font_id < len(fonts) else (None, False)
            styles.append({'format': code or 'General', 'format_id': fmt_id,
                           'unknown_format': code is None,
                           'date': code is not None and is_date_format(code),
                           'elapsed': code is not None and is_elapsed_format(code),
                           'fill': fills[fill_id] if fill_id < len(fills) else None,
                           'font_colour': colour, 'strike': strike})
    return styles or [{'format': 'General', 'format_id': 0, 'fill': None, 'font_colour': None, 'strike': False}]


def colour_code(element):
    """'FFRRGGBB', 'theme N', 'indexed N' or 'auto True', as the colour is stored (tint ignored)."""
    if element is None:
        return None
    if element.get('indexed') is not None:
        return f"indexed {int(element.get('indexed'))}"
    if element.get('theme') is not None:
        return f"theme {int(element.get('theme'))}"
    if element.get('auto') is not None:
        return f"auto {true(element.get('auto'))}"
    rgb = element.get('rgb', '00000000')
    return '00' + rgb if len(rgb) == 6 else rgb


def read_shared_strings(package, part):
    strings = []
    if not package.exists(part):
        return strings
    with package.open(part) as stream:
        for _, element in ElementTree.iterparse(stream):
            if local(element.tag) == 'si':
                strings.append(plain_text(element))
                element.clear()
    return strings


def read(path):
    package = Package(path)
    book = Workbook()
    start = {kind: target for kind, target, _ in package.rels('').values()}
    workbook_part = start.get('officeDocument', 'xl/workbook.xml')
    if not package.exists(workbook_part):
        raise ValueError('no workbook part found; this is not an Excel workbook')
    root = package.xml(workbook_part)
    properties = child(root, 'workbookPr')
    book.date1904 = properties is not None and true(properties.get('date1904'))
    rels = package.rels(workbook_part)
    by_kind = {}
    for kind, target, _ in rels.values():
        by_kind.setdefault(kind, target)
    folder = posixpath.dirname(workbook_part)
    strings = read_shared_strings(package, by_kind.get('sharedStrings', posixpath.join(folder, 'sharedStrings.xml')))
    styles = read_styles(package, by_kind.get('styles', posixpath.join(folder, 'styles.xml')))

    sheet_list = [s for block in children(root, 'sheets') for s in children(block, 'sheet')]
    sheet_names = [s.get('name', '') for s in sheet_list]
    for entry in sheet_list:
        name, state = entry.get('name', ''), entry.get('state', 'visible')
        kind, target, _ = rels.get(rel_id(entry), (None, None, False))
        if kind == 'chartsheet':
            continue  # its chart is read with the other charts
        if kind != 'worksheet':
            book.problems.append(f'sheet {name} is a {kind or "missing"} sheet, which was not read')
            continue
        if not package.exists(target):
            book.problems.append(f'sheet {name}: its part {target} is missing from the file')
            continue
        sheet = Sheet(name, state)
        read_sheet(package, target, sheet, strings, styles, book.date1904)
        book.sheets.append(sheet)

    for block in children(root, 'definedNames'):
        for defined in children(block, 'definedName'):
            name, value = defined.get('name', ''), defined.text or ''
            scope = defined.get('localSheetId')
            if scope is None:
                book.names.append((name, value, None))
            elif not RESERVED_NAME.match(name):
                index = int(scope)
                book.names.append((name, value, sheet_names[index] if index < len(sheet_names) else f'#{index}'))
    package.zip.close()
    return book


def read_sheet(package, part, sheet, strings, styles, date1904):
    shared, row_number, column_counter = {}, 0, 0
    validations, conditional = [], []
    links = []
    in_ext = 0
    with package.open(part) as stream:
        for event, element in ElementTree.iterparse(stream, events=('start', 'end')):
            name = local(element.tag)
            if event == 'start':
                if name == 'extLst':
                    in_ext += 1
                elif name == 'row':
                    row_number = int(float(element.get('r'))) if element.get('r') else row_number + 1
                    column_counter = 0
                    if true(element.get('hidden')):
                        sheet.hidden_rows.append(row_number)
                continue
            if name == 'extLst':
                in_ext -= 1
            elif name in ('oddHeader', 'evenHeader', 'firstHeader', 'oddFooter', 'evenFooter', 'firstFooter'):
                if element.text:
                    sheet.print_text.append((name, element.text))
            elif name == 'c':
                try:
                    row, column = parse_cell(element.get('r'))
                except (ValueError, AttributeError):
                    row, column = row_number, column_counter + 1
                column_counter = column
                read_cell(element, sheet, row, column, strings, styles, date1904, shared)
                element.clear()
            elif name == 'row':
                element.clear()
            elif name == 'col' and true(element.get('hidden')):
                sheet.hidden_columns.append((int(element.get('min', 1)), int(element.get('max', element.get('min', 1)))))
            elif name == 'mergeCell' and element.get('ref'):
                try:
                    sheet.merged.append(parse_range(element.get('ref')))
                except ValueError:
                    sheet.problem('merge', f'merged range {element.get("ref")!r} could not be read')
            elif name == 'hyperlink':
                links.append(element.attrib.copy() | {'id': rel_id(element)})
            elif name == 'dataValidation' and not in_ext:
                formula = child(element, 'formula1')
                if formula is not None and formula.text:
                    validations.append((tidy_sqref(element.get('sqref', '')), formula.text))
            elif name == 'dataValidation' and in_ext:  # Excel 2010 rules, often lists on another sheet
                formula, where = child(element, 'formula1'), child(element, 'sqref')
                text = formula is not None and ''.join(e.text or '' for e in formula.iter() if local(e.tag) == 'f')
                if text and where is not None:
                    validations.append((tidy_sqref(where.text or ''), text))
            elif name == 'conditionalFormatting':
                where = element.get('sqref') or (child(element, 'sqref').text if child(element, 'sqref') is not None else '')
                if children(element, 'cfRule') and where.strip():
                    tidy = tidy_sqref(where)
                    if tidy not in conditional:
                        conditional.append(tidy)
    sheet.validations, sheet.conditional = validations, conditional

    rels = package.rels(part)
    for kind, target, external in rels.values():
        if kind == 'comments' and not external and package.exists(target):
            for comment in descendants(package.xml(target), 'comment'):
                text = child(comment, 'text')
                try:
                    row, column = parse_cell(comment.get('ref', ''))
                except ValueError:
                    sheet.problem('note', f'a note at {comment.get("ref")!r} could not be placed')
                    continue
                sheet.cell(row, column).comment = plain_text(text) if text is not None else ''

    for link in links:
        target = rels.get(link['id'], (None, None, None))[1] if link.get('id') else None
        location = link.get('location')
        address = f'{target}#{location}' if target and location else target or location or ''
        try:
            bounds = parse_range(link.get('ref', ''))
        except ValueError:
            sheet.problem('link', f'a link at {link.get("ref")!r} could not be placed')
            continue
        r1, c1, r2, c2 = bounds
        if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_LINK_CELLS:
            sheet.cell(r1, c1).link = f'{address} (for all of {range_text(bounds)})'
            continue
        for row in range(r1, r2 + 1):
            for column in range(c1, c2 + 1):
                anchor = sheet.merge_anchor(row, column)
                if anchor and bounds == (row, column, row, column):
                    sheet.cell(*anchor).link = address  # a link on a covered cell belongs to the merged block
                elif not anchor:
                    sheet.cell(row, column).link = address


def read_cell(element, sheet, row, column, strings, styles, date1904, shared):
    kind = element.get('t', 'n')
    style_index = int(element.get('s', 0) or 0)
    style = styles[style_index] if style_index < len(styles) else styles[0]
    value_element = child(element, 'v')
    formula = child(element, 'f')
    raw = value_element.text if value_element is not None else None
    if formula is None and raw is None and kind != 'inlineStr':
        if style.get('fill') is None and style.get('font_colour') is None and not style.get('strike'):
            return  # an empty cell with no colour; nothing is kept for it
    cell = sheet.cell(row, column)
    cell.number_format, cell.fill, cell.font_colour = style['format'], style.get('fill'), style.get('font_colour')
    cell.strike, cell.style = style.get('strike', False), style_index

    if formula is not None:
        cell.formula = formula_text(formula, cell, shared, sheet)
        if value_element is None or (not raw and kind != 'str'):
            cell.cached = False  # never calculated, or saved without results
            return
        if not raw:
            cell.value = ''  # the formula's result is empty text
            return
    if not raw and kind != 'inlineStr':
        return
    if kind == 'n':
        try:
            value = number(raw)
        except ValueError:
            sheet.problem('nan', f'{cell.coordinate} holds {raw!r}, which is marked as a number but is not one; '
                                 'shown as stored')
            cell.value = raw
            return
        if style.get('unknown_format'):
            sheet.problem(f'format {style["format_id"]}',
                          f'{cell.coordinate} uses built-in number format {style["format_id"]}, whose look depends '
                          'on the language Excel is set to (it may be a date); the stored number is shown')
        if style.get('date'):
            try:
                value = serial_to_date(value, date1904, style.get('elapsed'))
            except (OverflowError, ValueError):
                sheet.problem('date', f'{cell.coordinate} is formatted as a date but {raw} is outside the dates '
                                      'Excel can show; the number is shown')
        cell.value = value
    elif kind == 's':
        try:
            cell.value = strings[int(raw)]
        except (IndexError, ValueError):
            sheet.problem('string', f'{cell.coordinate} points to shared text {raw!r}, which is missing from the file')
    elif kind == 'b':
        cell.value = raw.strip() not in ('0', 'false', '')
    elif kind in ('str', 'e'):
        cell.value = unescape(raw)
    elif kind == 'inlineStr':
        text = child(element, 'is')
        if text is not None:
            cell.value = plain_text(text)
    elif kind == 'd':
        try:
            cell.value = iso_date(raw)
        except ValueError:
            sheet.problem('iso', f'{cell.coordinate} has a date {raw!r} that could not be read; shown as stored')
            cell.value = raw
    else:
        sheet.problem('type', f'{cell.coordinate} has unknown cell type {kind!r}; shown as stored')
        cell.value = raw


def formula_text(formula, cell, shared, sheet):
    """The formula with a leading '=' (an array formula is shown inside the caller's braces)."""
    kind = formula.get('t', 'normal')
    text = formula.text or ''
    if kind == 'shared':
        index = formula.get('si')
        if text:
            if formula.get('ref') or index not in shared:
                shared[index] = (text, cell.row, cell.column)
            return '=' + text
        if index in shared:
            master, row, column = shared[index]
            return '=' + shift_formula(master, cell.row - row, cell.column - column)
        sheet.problem('shared', f'{cell.coordinate} shares a formula that is not in the file')
        return '='
    if kind == 'dataTable':  # a what-if data table, shown the way Excel shows it
        first, second = formula.get('r1', ''), formula.get('r2', '')
        if true(formula.get('dt2D')):
            return f'=TABLE({first},{second})'
        return f'=TABLE({first},)' if true(formula.get('dtr')) else f'=TABLE(,{first})'
    return '=' + text
