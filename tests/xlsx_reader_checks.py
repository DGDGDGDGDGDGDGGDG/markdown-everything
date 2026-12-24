"""Known-answer checks for the project's own spreadsheet reader (xlsx_reader) and sheets.py output.

The fixture workbooks are written by hand as XML, so every part (shared and rich-text strings,
shared formulas, styles, notes, links, hidden parts) is exactly what the check expects.
openpyxl, when it is installed, is used only as an independent second opinion on shared formulas.
"""
import datetime
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sheets
import xlsx_reader

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
X14 = 'http://schemas.microsoft.com/office/spreadsheetml/2009/9/main'
XM = 'http://schemas.microsoft.com/office/excel/2006/main'
results = []


def check(ok, name, detail=''):
    results.append(bool(ok))
    print('pass' if ok else 'FAIL', name, '' if ok else f'-- {detail!r}'[:600])


def rels(*entries):
    body = ''.join(f'<Relationship Id="{i}" Type="{REL}/{kind}" Target="{target}"'
                   + (' TargetMode="External"' if external else '') + '/>'
                   for i, kind, target, external in entries)
    return f'<Relationships xmlns="{PKG}">{body}</Relationships>'


STYLES = f'''<styleSheet xmlns="{MAIN}">
<numFmts count="4"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/><numFmt numFmtId="165" formatCode="&quot;£&quot;#,##0.00"/>
<numFmt numFmtId="166" formatCode="[h]:mm"/><numFmt numFmtId="167" formatCode="0.0%"/></numFmts>
<fonts count="3"><font><color theme="1"/></font><font><strike/><color rgb="FFFF0000"/></font><font><strike val="0"/></font></fonts>
<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFFF00"/></patternFill></fill>
<fill><gradientFill degree="90"><stop position="0"><color rgb="FF0000FF"/></stop></gradientFill></fill></fills>
<cellXfs count="12">
<xf numFmtId="0" fontId="0" fillId="0"/>
<xf numFmtId="14" fontId="0" fillId="0"/>
<xf numFmtId="164" fontId="0" fillId="0"/>
<xf numFmtId="22" fontId="0" fillId="0"/>
<xf numFmtId="165" fontId="0" fillId="0"/>
<xf numFmtId="10" fontId="0" fillId="0"/>
<xf numFmtId="166" fontId="0" fillId="0"/>
<xf numFmtId="20" fontId="0" fillId="0"/>
<xf numFmtId="0" fontId="1" fillId="2"/>
<xf numFmtId="0" fontId="2" fillId="3"/>
<xf numFmtId="167" fontId="0" fillId="0"/>
<xf numFmtId="31" fontId="0" fillId="0"/>
</cellXfs></styleSheet>'''

STRINGS = f'''<sst xmlns="{MAIN}" count="5" uniqueCount="5">
<si><t>plain</t></si>
<si><r><rPr><b/></rPr><t>Bold</t></r><r><t xml:space="preserve"> and plain</t></r><rPh sb="0" eb="1"><t>PHONETIC</t></rPh></si>
<si><t>line one_x000D_
line two</t></si>
<si><t>literal _x005F_x0041_ kept</t></si>
<si><t></t></si>
</sst>'''


def sheet_xml(rows, extra='', before=''):
    return (f'<worksheet xmlns="{MAIN}" xmlns:r="{REL}" xmlns:x14="{X14}" xmlns:xm="{XM}">{before}'
            f'<sheetData>{rows}</sheetData>{extra}</worksheet>')


MAIN_SHEET = sheet_xml(
    '<row r="1">'
    '<c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c>'
    '<c r="E1" t="s"><v>4</v></c></row>'
    '<row r="2"><c r="A2" s="1"><v>46037</v></c><c r="B2" s="2"><v>46037.5</v></c><c r="C2" s="3"><v>46037.75</v></c>'
    '<c r="D2" s="7"><v>0.5</v></c><c r="E2" s="6"><v>1.25</v></c><c r="F2" s="11"><v>46037</v></c></row>'
    '<row r="3"><c r="A3" s="4"><v>1234.5</v></c><c r="B3" s="5"><v>0.125</v></c><c r="C3" s="10"><v>0.0333</v></c>'
    '<c r="D3"><v>7</v></c><c r="E3"><v>2.5E-3</v></c></row>'
    '<row r="4"><c r="A4" t="b"><v>1</v></c><c r="B4" t="b"><v>0</v></c><c r="C4" t="e"><v>#DIV/0!</v></c>'
    '<c r="D4" t="inlineStr"><is><r><t>inline </t></r><r><t>rich</t></r></is></c>'
    '<c r="E4" t="str"><f>"a|b"</f><v>a|b</v></c></row>'
    # shared formulas: master in A5, dependents across and down
    '<row r="5"><c r="A5"><f t="shared" ref="A5:C6" si="0">$D$3*D3+SUM(A$1:B1)+LOG10(D3)+Sheet2!A1+\'My Sheet\'!B$2</f><v>1</v></c>'
    '<c r="B5"><f t="shared" si="0"/><v>1</v></c><c r="C5"><f t="shared" si="0"/><v>1</v></c></row>'
    '<row r="6"><c r="A6"><f t="shared" si="0"/><v>1</v></c><c r="B6"><f t="shared" si="0"/></c>'
    '<c r="C6" t="str"><f t="shared" si="0"/><v></v></c></row>'
    '<row r="7"><c r="A7"><f t="shared" ref="A7:A8" si="1">SUM(1:1)+COUNT(B:C)+"A1"+Table1[Col]</f><v>3</v></c>'
    '<c r="B7"><f t="shared" ref="B7:C7" si="2">A7-1</f><v>2</v></c><c r="C7"><f t="shared" si="2"/><v>1</v></c></row>'
    '<row r="8"><c r="A8"><f t="shared" si="1"/><v>4</v></c>'
    '<c r="B8"><f t="array" ref="B8:B9">TRANSPOSE(A1:B1)</f><v>5</v></c></row>'
    '<row r="9" hidden="1"><c r="A9" s="8" t="s"><v>0</v></c><c r="B9"><v>6</v></c><c r="C9" s="9"/></row>'
    '<row r="10"><c r="A10" s="8"/><c r="B10"><f t="dataTable" ref="B10:B11" dt2D="0" dtr="0" r1="A1"/><v>2</v></c></row>'
    '<row r="11"><c r="A11"><v>1</v></c><c r="B11"><v>2</v></c></row>',
    extra='<mergeCells count="2"><mergeCell ref="A11:B12"/><mergeCell ref="D10:E10"/></mergeCells>'
          '<conditionalFormatting sqref="B3 A3"><cfRule type="cellIs" priority="1" operator="greaterThan"><formula>1</formula></cfRule></conditionalFormatting>'
          '<dataValidations count="1"><dataValidation type="list" sqref="D5:D6"><formula1>"yes,no"</formula1></dataValidation></dataValidations>'
          '<hyperlinks><hyperlink ref="A1" r:id="rId1" location="part"/><hyperlink ref="E10" r:id="rId1"/>'
          '<hyperlink ref="A13" location="Sheet2!A1"/></hyperlinks>'
          '<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}"><x14:dataValidations count="1"><x14:dataValidation type="list">'
          '<x14:formula1><xm:f>Lists!$A$1:$A$4</xm:f></x14:formula1><xm:sqref>F5:F9</xm:sqref></x14:dataValidation></x14:dataValidations></ext>'
          '<ext uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}"><x14:conditionalFormattings><x14:conditionalFormatting>'
          '<x14:cfRule type="dataBar" id="{1}"/><xm:sqref>C3:C9</xm:sqref></x14:conditionalFormatting></x14:conditionalFormattings></ext></extLst>',
    before='<cols><col min="3" max="4" width="9" hidden="1"/><col min="6" max="6" hidden="true"/><col min="7" max="7" width="20"/></cols>')

COMMENTS = f'''<comments xmlns="{MAIN}"><authors><author>Ann</author></authors><commentList>
<comment ref="B3" authorId="0"><text><r><rPr><b/></rPr><t>Ann:</t></r><r><t xml:space="preserve">
check   this</t></r></text></comment>
<comment ref="H20" authorId="0"><text><t>note on an empty cell</t></text></comment>
<comment ref="B12" authorId="0"><text><t>note under a merge</t></text></comment>
</commentList></comments>'''


def workbook(path, date1904=False, macro=False, sheets_extra=''):
    content_type = ('application/vnd.ms-excel.sheet.macroEnabled.main+xml' if macro
                    else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   f'<Override PartName="/xl/workbook.xml" ContentType="{content_type}"/></Types>')
        z.writestr('_rels/.rels', rels(('rId1', 'officeDocument', 'xl/workbook.xml', False)))
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{MAIN}" xmlns:r="{REL}">'
                   + (f'<workbookPr date1904="1"/>' if date1904 else '<workbookPr/>') +
                   '<sheets><sheet name="Main" sheetId="1" r:id="rId1"/><sheet name="Secret" sheetId="2" state="hidden" r:id="rId2"/>'
                   '<sheet name="Deep" sheetId="3" state="veryHidden" r:id="rId3"/><sheet name="Macro1" sheetId="4" r:id="rId6"/>' + sheets_extra + '</sheets>'
                   '<definedNames><definedName name="Rate">Main!$B$3</definedName>'
                   '<definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">Main!$A$1:$E$4</definedName>'
                   '<definedName name="Local" localSheetId="1">Secret!$A$1</definedName></definedNames></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', rels(
            ('rId1', 'worksheet', 'worksheets/sheet1.xml', False), ('rId2', 'worksheet', '/xl/worksheets/sheet2.xml', False),
            ('rId3', 'worksheet', 'worksheets/sheet3.xml', False), ('rId4', 'styles', 'styles.xml', False),
            ('rId5', 'sharedStrings', 'sharedStrings.xml', False), ('rId6', 'macrosheet', 'macrosheets/sheet1.xml', False)))
        z.writestr('xl/styles.xml', STYLES)
        z.writestr('xl/sharedStrings.xml', STRINGS)
        z.writestr('xl/worksheets/sheet1.xml', MAIN_SHEET)
        z.writestr('xl/worksheets/_rels/sheet1.xml.rels', rels(
            ('rId1', 'hyperlink', 'https://example.com/a?b=1', True), ('rId2', 'comments', '../comments1.xml', False)))
        z.writestr('xl/comments1.xml', COMMENTS)
        z.writestr('xl/worksheets/sheet2.xml', sheet_xml('<row><c t="inlineStr"><is><t>SECRET1</t></is></c><c><v>2</v></c></row>'))
        z.writestr('xl/worksheets/sheet3.xml', sheet_xml('<row r="2"><c r="B2" t="inlineStr"><is><t>DEEP2</t></is></c></row>'))
        z.writestr('xl/macrosheets/sheet1.xml', '<xm:macrosheet xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"/>')
        if macro:
            z.writestr('xl/vbaProject.bin', b'not a real macro project')


def value(sheet, ref):
    return sheet.cells[xlsx_reader.parse_cell(ref)]


with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    path = folder / 'book.xlsx'
    workbook(path)
    book = xlsx_reader.read(path)
    main, secret, deep = book.sheets
    check([s.name for s in book.sheets] == ['Main', 'Secret', 'Deep'], 'worksheets are read in order')
    check((secret.state, deep.state) == ('hidden', 'veryHidden'), 'hidden and very hidden sheets keep their state')
    check(any('macrosheet' in p for p in book.problems), 'an unread macro sheet is reported', book.problems)
    check(value(secret, 'A1').value == 'SECRET1' and value(secret, 'B1').value == 2,
          'cells without r attributes are placed by counting', secret.cells)

    # strings
    check(value(main, 'A1').value == 'plain', 'plain shared string')
    check(value(main, 'B1').value == 'Bold and plain', 'rich-text shared string joins runs and drops phonetic text',
          value(main, 'B1').value)
    check(value(main, 'C1').value == 'line one\r\nline two', '_x000D_ escape becomes a carriage return',
          value(main, 'C1').value)
    check(value(main, 'D1').value == 'literal _x0041_ kept', '_x005F_ escape keeps a literal _x', value(main, 'D1').value)
    check(value(main, 'E1').value == '', 'empty shared string is kept as empty text')
    check(value(main, 'D4').value == 'inline rich', 'inline rich string')

    # numbers, dates and formats
    check(value(main, 'A2').value == datetime.datetime(2026, 1, 15), 'built-in date format 14', value(main, 'A2').value)
    check(value(main, 'B2').value == datetime.datetime(2026, 1, 15, 12), 'custom date format', value(main, 'B2').value)
    check(value(main, 'C2').value == datetime.datetime(2026, 1, 15, 18), 'built-in date-time format 22')
    check(value(main, 'D2').value == datetime.time(12, 0), 'time of day under one day')
    check(value(main, 'E2').value == datetime.timedelta(hours=30), 'elapsed [h]:mm is a length of time',
          value(main, 'E2').value)
    check(value(main, 'F2').value == 46037 and any('format 31' in p for p in main.problems),
          'language-dependent built-in format keeps the number and is reported', main.problems)
    check(value(main, 'A3').number_format == '"£"#,##0.00' and value(main, 'B3').number_format == '0.00%',
          'custom and built-in number format codes')
    check(isinstance(value(main, 'D3').value, int) and value(main, 'E3').value == 0.0025, 'integers and floats')
    check(value(main, 'A4').value is True and value(main, 'B4').value is False, 'booleans')
    check(value(main, 'C4').value == '#DIV/0!', 'error value')
    check(xlsx_reader.serial_to_date(59) == datetime.datetime(1900, 2, 28)
          and xlsx_reader.serial_to_date(61) == datetime.datetime(1900, 3, 1)
          and xlsx_reader.serial_to_date(1) == datetime.datetime(1900, 1, 1),
          'early 1900 serials follow Excel (1 is 1 January 1900; 60 is the false 29 February)')
    check(xlsx_reader.is_date_format('[$-409]d mmm yyyy;@') and not xlsx_reader.is_date_format('"days" 0.00')
          and not xlsx_reader.is_date_format('[Red]#,##0') and not xlsx_reader.is_date_format(r'0\d'),
          'date format detection ignores quoted text, colours and escapes')

    # formulas
    a5 = '$D$3*D3+SUM(A$1:B1)+LOG10(D3)+Sheet2!A1+\'My Sheet\'!B$2'
    expect = {'A5': a5,
              'B5': '$D$3*E3+SUM(B$1:C1)+LOG10(E3)+Sheet2!B1+\'My Sheet\'!C$2',
              'C5': '$D$3*F3+SUM(C$1:D1)+LOG10(F3)+Sheet2!C1+\'My Sheet\'!D$2',
              'A6': '$D$3*D4+SUM(A$1:B2)+LOG10(D4)+Sheet2!A2+\'My Sheet\'!B$2',
              'A8': 'SUM(2:2)+COUNT(B:C)+"A1"+Table1[Col]', 'C7': 'B7-1'}
    for ref, text in expect.items():
        check(value(main, ref).formula == '=' + text, f'shared formula in {ref}', value(main, ref).formula)
    check(value(main, 'B6').cached is False and value(main, 'A5').cached, 'formula without a saved result is marked')
    check(value(main, 'C6').cached and value(main, 'C6').value == '', 'formula whose result is empty text')
    check(value(main, 'B8').formula == '=TRANSPOSE(A1:B1)' and value(main, 'B8').value == 5, 'array formula')
    check(value(main, 'B10').formula == '=TABLE(,A1)', 'data table formula', value(main, 'B10').formula)
    check(xlsx_reader.shift_formula('A1+B2', -1, 0) == '#REF!+B1', 'reference pushed off the sheet becomes #REF!')
    check(xlsx_reader.shift_formula('XYZ2025*2+A1', 1, 1) == 'XYZ2025*2+B2', 'name beyond the last column is not moved')
    try:
        from openpyxl.formula.translate import Translator
    except ImportError:
        print('skip comparison with openpyxl (not installed)')
    else:
        samples = ['=A1+$B$2*C$3+$D4', '=SUM(A1:B5)/COUNT($A:$A)', '=Sheet1!A1+\'Other sheet\'!$B2', '=SUM(3:4)',
                   '=IF(A1>0,"A1 text",B1)', '=LOG10(A2)+ATAN2(1,B2)', '=VLOOKUP(A2,$F$2:$G$9,2,FALSE)',
                   '=A1 B1:C3', '=-A1%+1.5E+3*B1', '=INDEX(Data!$A:$C,ROW(),2)']
        for formula in samples:
            for rows, columns in ((1, 0), (0, 2), (5, 3)):
                mine = '=' + xlsx_reader.shift_formula(formula[1:], rows, columns)
                theirs = Translator(formula, 'A1').translate_formula(row_delta=rows, col_delta=columns)
                check(mine == theirs, f'shared formula shift agrees with openpyxl: {formula} by {rows},{columns}',
                      (mine, theirs))

    # layout, notes, links, colours
    check(main.hidden_rows == [9] and main.hidden_columns == [(3, 4), (6, 6)], 'hidden rows and columns',
          (main.hidden_rows, main.hidden_columns))
    check(main.merged == [(11, 1, 12, 2), (10, 4, 10, 5)], 'merged ranges in file order')
    check(value(main, 'B3').comment.split() == ['Ann:', 'check', 'this'], 'note text from runs', value(main, 'B3').comment)
    check(value(main, 'H20').comment == 'note on an empty cell', 'note on an empty cell is kept')
    check(value(main, 'A1').link == 'https://example.com/a?b=1#part', 'external link keeps its #location')
    check(value(main, 'A13').link == 'Sheet2!A1', 'link to a place in the workbook')
    check(value(main, 'D10').link == 'https://example.com/a?b=1' and not getattr(main.cells.get((10, 5)), 'link', None),
          'link on a cell covered by a merge moves to the merged block', {k: c.link for k, c in main.cells.items() if c.link})
    check(value(main, 'A9').fill == 'FFFFFF00' and value(main, 'A9').font_colour == 'FFFF0000' and value(main, 'A9').strike,
          'fill, font colour and strike-through')
    check(value(main, 'C9').fill == 'gradient' and not value(main, 'C9').strike, 'gradient fill; strike val=0 is off')
    check(main.validations == [('D5:D6', '"yes,no"'), ('F5:F9', 'Lists!$A$1:$A$4')],
          'drop-down rules, including Excel 2010 rules that point to another sheet', main.validations)
    check(main.conditional == ['A3 B3', 'C3:C9'], 'conditional formatting ranges, including Excel 2010 data bars',
          main.conditional)
    check(book.names == [('Rate', 'Main!$B$3', None), ('Local', 'Secret!$A$1', 'Secret')],
          'workbook and sheet names; built-in filter range left out', book.names)

    # the Markdown that sheets.py writes from it
    out = folder / 'out'
    out.mkdir()
    markdown, flags = sheets.convert(path, out)
    reasons = ' '.join(f['reason'] for f in flags)
    for text, what in (('| 1 | plain | Bold and plain | line one / line two | literal \\_x0041\\_ kept |', 'first row'),
                       ('2026-01-15', 'date'), ('2026-01-15 18:00', 'date and time'), ('12:00:00', 'time of day'),
                       ('1 day, 6:00:00', 'elapsed time'), ('£1,234.50', 'currency'), ('12.50%', 'percent'),
                       ('3.3% (exact 0.0333)', 'rounded percent keeps the exact value'), ('| True | False | #DIV/0! |', 'booleans and errors'),
                       ('a\\|b {="a\\|b"}', 'pipe escaped in value and formula result'),
                       ('"" {=$D$3*F4+SUM(C$1:D2)', 'empty-text result is shown as ""'),
                       ('{=$D$3*E4+SUM(B$1:C2)', 'unsaved shared formula'),
                       ('Hidden rows (still shown below): 9', 'hidden rows line'),
                       ('Hidden columns (still shown below): C-D, F', 'hidden columns line'),
                       ('Merged cells: A11:B12, D10:E10', 'merged cells line'),
                       ('- B3: Ann: check this', 'note line'), ('- H20: note on an empty cell', 'note on empty cell'),
                       ('- A1: https://example.com/a?b=1#part', 'link line'),
                       ('- fill FFFFFF00: A9', 'fill colour line'), ('- font FFFF0000: A9', 'font colour line'),
                       ('- struck through: A9', 'strike-through line'),
                       ('- F5:F9: Lists!$A$1:$A$4', 'cross-sheet drop-down'),
                       ('Conditional formatting on: A3 B3, C3:C9', 'conditional formatting line'),
                       ('## Sheet: Secret (HIDDEN sheet: hidden)', 'hidden sheet heading'),
                       ('| 2 | DEEP2 |', 'very hidden sheet content'),
                       ('- Local (sheet Secret only): Secret!$A$1', 'sheet-level name'), ('- Rate: Main!$B$3', 'workbook name')):
        check(text in markdown, f'Markdown: {what}', text)
    check('_FilterDatabase' not in markdown, 'Markdown: built-in filter range is not listed')
    check('1 formulas have no saved result (first: B6)' in reasons, 'flag: unsaved formula', reasons)
    check('cells inside merged ranges still hold values' in reasons and 'B11' in reasons,
          'flag: value hidden under a merged range', reasons)
    check('conditional formatting' in reasons and 'macrosheet' in reasons, 'flags: conditional formatting, macro sheet')

    # 1904 date system
    mac = folder / 'mac.xlsx'
    workbook(mac, date1904=True)
    book = xlsx_reader.read(mac)
    check(book.date1904 and value(book.sheets[0], 'A2').value == datetime.datetime(2030, 1, 16),
          '1904 date system shifts dates by 1462 days', value(book.sheets[0], 'A2').value)

    # .xlsm with macros goes through the same reader and is flagged
    xlsm = folder / 'macro.xlsm'
    workbook(xlsm, macro=True)
    markdown, flags = sheets.convert(xlsm, out)
    check('Bold and plain' in markdown and any('macros' in f['reason'] for f in flags), '.xlsm is read and its macros flagged')

    # strict Office Open XML: same content, other namespaces
    strict = folder / 'strict.xlsx'
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(strict, 'w') as target:
        for entry in source.infolist():
            data = source.read(entry).replace(MAIN.encode(), b'http://purl.oclc.org/ooxml/spreadsheetml/main').replace(
                REL.encode(), b'http://purl.oclc.org/ooxml/officeDocument/relationships')
            target.writestr(entry, data)
    book = xlsx_reader.read(strict)
    check(value(book.sheets[0], 'B1').value == 'Bold and plain' and value(book.sheets[0], 'B5').formula.startswith('=$D$3*E3'),
          'strict Office Open XML workbook is read')

    # damaged parts are reported, not silently dropped
    broken = folder / 'broken.xlsx'
    workbook(broken, sheets_extra='<sheet name="Gone" sheetId="9" r:id="rId99"/>')
    book = xlsx_reader.read(broken)
    check(any('Gone' in p for p in book.problems), 'a sheet whose part is missing is reported', book.problems)

print(f'{sum(results)}/{len(results)} checks passed')
sys.exit(0 if all(results) else 1)
