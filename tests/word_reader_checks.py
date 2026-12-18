"""Checks for the project's own Word reader (docx_reader) and the missing-text safety net."""
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import docx_reader
import office

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
RELS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'


def run(text, props=''):
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def p(content, props=''):
    return f'<w:p><w:pPr>{props}</w:pPr>{content}</w:p>'


def item(text, level, num='1'):
    return p(run(text), f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num}"/></w:numPr>')


def cell(text, props=''):
    return f'<w:tc><w:tcPr>{props}</w:tcPr>{p(run(text))}</w:tc>'


def level(depth, kind, text, start=1):
    return (f'<w:lvl w:ilvl="{depth}"><w:start w:val="{start}"/><w:numFmt w:val="{kind}"/>'
            f'<w:lvlText w:val="{text}"/></w:lvl>')


NUMBERING = (
    f'<w:numbering {NS}>'
    '<w:abstractNum w:abstractNumId="0">' + level(0, 'decimal', '%1.') + level(1, 'lowerLetter', '%2)') +
    level(2, 'decimal', '%1.%2.%3') + '</w:abstractNum>'
    '<w:abstractNum w:abstractNumId="1">' + level(0, 'bullet', '•') + '</w:abstractNum>'
    '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
    '<w:num w:numId="3"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="7"/></w:lvlOverride></w:num>'
    '</w:numbering>')
STYLES = (
    f'<w:styles {NS}>'
    '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="MyHeading"><w:name w:val="My heading"/><w:basedOn w:val="Heading2"/></w:style>'
    '<w:style w:type="character" w:styleId="Strong"><w:name w:val="Strong"/><w:rPr><w:b/></w:rPr></w:style>'
    '</w:styles>')
NOTES = {
    'footnotes': f'<w:footnotes {NS}><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
                 f'<w:footnote w:id="1">{p(run("FOOT33 kept cold"))}</w:footnote></w:footnotes>',
    'endnotes': f'<w:endnotes {NS}><w:endnote w:id="1">{p(run("END44 see appendix"))}</w:endnote></w:endnotes>',
}


def math(inner):
    return f'<m:oMath>{inner}</m:oMath>'


def mr(text):
    return f'<m:r><m:t>{text}</m:t></m:r>'


BODY = ''.join([
    p(run('Report title'), '<w:pStyle w:val="MyHeading"/>'),
    p(run('Plain ') + run('bold', '<w:b/>') + run(' and ') + run('strong', '<w:rStyle w:val="Strong"/>') +
      run(' and ') + run('italic', '<w:i/>') + run(' H') + run('2', '<w:vertAlign w:val="subscript"/>') + run('O x') +
      run('2', '<w:vertAlign w:val="superscript"/>') + run(' ') + run('gone', '<w:strike/>')),
    p(run('Cold') + '<w:r><w:footnoteReference w:id="1"/></w:r>' + run(' and late') +
      '<w:r><w:endnoteReference w:id="1"/></w:r>' + run(' and the site ') +
      '<w:hyperlink r:id="link1">' + run('LINK55') + '</w:hyperlink>' + run(' lists them.')),
    p('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> HYPERLINK "https://example.com/field" </w:instrText></w:r>'
      '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + run('FIELD66') + '<w:r><w:fldChar w:fldCharType="end"/></w:r>'),
    p(run('Shown ') + run('SECRET77', '<w:vanish/>') + '<w:ins>' + run('ADDED88') + '</w:ins>' +
      '<w:del><w:r><w:delText>REMOVED99</w:delText></w:r></w:del>'),
    p(run('Stars * and _under_ and $5 and [^x]')),
    p(run('1. not a list')),
    item('First', 0), item('Sub a', 1), item('Sub b', 1), item('Deep', 2), item('Second', 0),
    p(run('Between lists')),
    item('Dot one', 0, '2'), item('Dot two', 0, '2'),
    p(run('Restarted list')),
    item('Seventh', 0, '3'),
    p(run('Ratio: ') + math('<m:f><m:num>' + mr('n') + '</m:num><m:den>' + mr('V') + '</m:den></m:f>')),
    p('<m:oMathPara>' + math(
        '<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub>' + mr('i=1') + '</m:sub><m:sup>' + mr('n') +
        '</m:sup><m:e><m:sSub><m:e>' + mr('α') + '</m:e><m:sub>' + mr('i') + '</m:sub></m:sSub></m:e></m:nary>' +
        mr('≤') + '<m:rad><m:radPr><m:degHide/></m:radPr><m:deg/><m:e><m:sSup><m:e>' + mr('x') + '</m:e><m:sup>' +
        mr('2') + '</m:sup></m:sSup></m:e></m:rad>' + '<m:d><m:e>' + mr('a+b') + '</m:e></m:d>' +
        '<m:func><m:fName>' + mr('sin') + '</m:fName><m:e>' + mr('θ') + '</m:e></m:func>') + '</m:oMathPara>'),
    p('<w:r><w:drawing><wp:inline><wp:docPr id="1" name="p" descr="Lab photo"/><a:graphic><a:graphicData>'
      '<pic:pic><pic:blipFill><a:blip r:embed="img"/></pic:blipFill></pic:pic></a:graphicData></a:graphic>'
      '</wp:inline></w:drawing></w:r>'),
    '<w:tbl><w:tblGrid>' + '<w:gridCol w:w="2000"/>' * 3 + '</w:tblGrid>'
    '<w:tr><w:trPr><w:tblHeader/></w:trPr>' + cell('Head A') + cell('Head B') + cell('Head C') + '</w:tr>'
    '<w:tr>' + cell('Tall', '<w:vMerge w:val="restart"/>') + cell('1. Step | pipe') + cell('x') + '</w:tr>'
    '<w:tr>' + cell('', '<w:vMerge/>') + cell('Wide', '<w:gridSpan w:val="2"/>') + '</w:tr></w:tbl>',
    p(run('After the table')),
])


def docx(path, body=BODY, numbering=None, extra=None):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>')
        z.writestr('_rels/.rels', f'<Relationships {RELS}><Relationship Id="d" Type="{REL}/officeDocument" '
                   'Target="word/document.xml"/></Relationships>')
        z.writestr('word/_rels/document.xml.rels',
            f'<Relationships {RELS}>'
            f'<Relationship Id="num" Type="{REL}/numbering" Target="numbering.xml"/>'
            f'<Relationship Id="sty" Type="{REL}/styles" Target="styles.xml"/>'
            f'<Relationship Id="fn" Type="{REL}/footnotes" Target="footnotes.xml"/>'
            f'<Relationship Id="en" Type="{REL}/endnotes" Target="endnotes.xml"/>'
            f'<Relationship Id="img" Type="{REL}/image" Target="media/a.png"/>'
            f'<Relationship Id="link1" Type="{REL}/hyperlink" Target="https://example.com/a b" TargetMode="External"/>'
            '</Relationships>')
        z.writestr('word/numbering.xml', numbering or NUMBERING)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
        z.writestr('word/styles.xml', STYLES)
        for name, xml in NOTES.items():
            z.writestr(f'word/{name}.xml', xml)
        z.writestr('word/document.xml', f'<w:document {NS}><w:body>{body}</w:body></w:document>')


def check(condition, message, markdown):
    assert condition, f'{message}\n----\n{markdown}'
    print('pass', message)


# Paragraph reading: a text box is read once, apart from the paragraph that anchors it.
xml = ('<w:body xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
       'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
       '<w:p><w:r><w:t>Anchor</w:t></w:r><w:r><mc:AlternateContent>'
       '<mc:Choice Requires="wps"><w:txbxContent><w:p><w:r><w:t>BOXED55</w:t></w:r></w:p></w:txbxContent></mc:Choice>'
       '<mc:Fallback><w:txbxContent><w:p><w:r><w:t>BOXED55</w:t></w:r></w:p></w:txbxContent></mc:Fallback>'
       '</mc:AlternateContent></w:r></w:p><w:p><w:r><w:t>After</w:t></w:r></w:p></w:body>')
assert office.paragraphs(ElementTree.fromstring(xml)) == ['Anchor', 'BOXED55', 'After']
print('pass text box read once, in order, without its fallback copy')

with tempfile.TemporaryDirectory() as temporary:
    source = Path(temporary) / 'sample.docx'
    docx(source)
    flags = []
    md = office.word_markdown(source, flags)
    lines = md.splitlines()

    check('## Report title' in lines, 'heading level comes from the style it is based on', md)
    check('Plain **bold** and **strong** and *italic* H<sub>2</sub>O x<sup>2</sup> ~~gone~~' in md,
          'bold (direct and character style), italic, subscript, superscript and strike-through', md)
    check('Cold[^1] and late[^2] and the site [LINK55](https://example.com/a%20b) lists them.' in md,
          'footnote and endnote markers numbered in order; link address kept', md)
    check('[^1]: FOOT33 kept cold' in lines and '[^2]: END44 see appendix' in lines and md.count('[^1]') == 2 and '[^3]' not in md,
          'note texts written at the end, separators left out', md)
    check('[FIELD66](https://example.com/field)' in md, 'link fields become links', md)
    check('Shown ADDED88' in md and 'SECRET77' not in md and 'REMOVED99' not in md,
          'hidden text and deletions left out, insertions kept', md)
    check(r'Stars \* and \_under\_ and \$5 and \[^x]' in md and r'1\. not a list' in md,
          'Markdown characters in ordinary text are escaped', md)
    expected = ['1. First', '    - a) Sub a', '    - b) Sub b', '        - 1.b.1 Deep', '2. Second']
    start = lines.index('1. First')
    check(lines[start:start + 5] == expected, 'nested list keeps levels, real numbers and letter labels', md)
    check('- Dot one' in lines and '- Dot two' in lines, 'bulleted list', md)
    check('7. Seventh' in lines, 'list restarted at the number Word shows', md)
    check('Ratio: $\\frac{n}{V}$' in md, 'inline equation as LaTeX', md)
    equation = next(line for line in lines if line.startswith('$$'))
    for part in (r'\sum_{i=1}^{n}', r'\alpha_{i}', r'\le', r'\sqrt{x^{2}}', r'\left( a+b \right)', r'\sin', r'\theta'):
        assert part in equation, (part, equation)
    print('pass display equation: sum with limits, Greek letters, root, powers, brackets and functions')
    check('![Lab photo](picture)' in md, 'picture with its description', md)
    table = [line for line in lines if line.startswith('|')]
    check(table[:2] == ['| Head A | Head B | Head C |', '| --- | --- | --- |'], 'first table row is the header', md)
    check('|  | Wide |  |' in table and '| Tall | 1. Step \\| pipe | x |' in table,
          'merged cells keep their columns; cell text is not list-escaped; pipes escaped', md)
    check([f['where'] for f in flags] == ['Table 1'] and 'merged' in flags[0]['reason'],
          'merged table is flagged for review', md)

    with tempfile.TemporaryDirectory() as out:
        text, _ = office.convert(source, Path(out))
    check('## Other text found in the file' not in text, 'full conversion: the safety net finds nothing missing', text)

    with patch.object(office, 'word_table_grid', side_effect=ValueError('normalization failed')):
        try:
            office.word_markdown(source, [])
        except ValueError:
            print('pass table failures are raised, not hidden')
        else:
            raise AssertionError('a table failure was hidden')

    # The safety net: markup must not hide text that is present, and missing text must be found.
    leftover = office.missing_text(source, md + ' ' + text)
    check(leftover == [] or all('SECRET77' in t or 'REMOVED99' in t for t in leftover),
          'note markers, link addresses and LaTeX names do not cause false missing-text reports', str(leftover))
    check(office.missing_text(source, 'nothing') != [], 'text really missing from the output is reported', '')


# ----- Cases found by an independent review; each once lost or changed content.
UNUSED_NOTES = ('FOOT33 kept cold', 'END44 see appendix')


def convert_body(body, **options):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'case.docx'
        docx(path, body, **options)
        flags = []
        # The fixture's notes are not referenced by these small bodies, so they are expected to be reported.
        missing = [t for t in office.missing_text(path, office.word_markdown(path, [])) if t not in UNUSED_NOTES]
        return office.word_markdown(path, flags), flags, missing


LINKED = (f'<w:numbering {NS}>'
          '<w:abstractNum w:abstractNumId="5"><w:styleLink w:val="MyList"/>' + level(0, 'decimal', '%1.') + '</w:abstractNum>'
          '<w:abstractNum w:abstractNumId="6"><w:numStyleLink w:val="MyList"/></w:abstractNum>'
          '<w:num w:numId="9"><w:abstractNumId w:val="6"/></w:num></w:numbering>')
md, _, _ = convert_body(item('Scope', 0, '9') + item('Terms', 0, '9'), numbering=LINKED)
check('1. Scope' in md and '2. Terms' in md, 'list numbered through a list style (numStyleLink)', md)

md, flags, _ = convert_body(p(run('Answer ') + '<w:r><w:sym w:font="Wingdings" w:char="F0FE"/></w:r>' + run(' yes ') +
                              '<w:r><w:sym w:font="Symbol" w:char="F0B3"/></w:r>' + run(' 5 ') +
                              '<w:r><w:sym w:font="Webdings" w:char="F021"/></w:r>'))
check('Answer ☑ yes ≥ 5 [symbol Webdings F021]' in md and any('Webdings' in f['reason'] for f in flags),
      'symbol-font characters converted; unknown ones shown and flagged', md)

FOOT_RELS = {'word/_rels/footnotes.xml.rels': f'<Relationships {RELS}><Relationship Id="link1" Type="{REL}/hyperlink" '
                                              'Target="https://real.example/x" TargetMode="External"/></Relationships>'}
saved = dict(NOTES)
NOTES['footnotes'] = (f'<w:footnotes {NS}><w:footnote w:id="1"><w:p><w:hyperlink r:id="link1">{run("see site")}'
                      '</w:hyperlink></w:p></w:footnote></w:footnotes>')
md, _, _ = convert_body(p(run('Body') + '<w:r><w:footnoteReference w:id="1"/></w:r>'), extra=FOOT_RELS)
NOTES.update(saved)
check('[^1]: [see site](https://real.example/x)' in md, 'links inside footnotes use the footnotes\' own addresses', md)

CHUNK = {'word/chunk.htm': '<html><body><p>IMPORTED11</p></body></html>',
         'word/_rels/document.xml.rels': f'<Relationships {RELS}><Relationship Id="c1" Type="{REL}/aFChunk" '
                                         'Target="chunk.htm"/></Relationships>'}
md, flags, _ = convert_body(p(run('Before')) + '<w:altChunk r:id="c1"/>' + p(run('After')), extra=CHUNK)
check('IMPORTED11' in md and any('altChunk' in f['reason'] for f in flags), 'imported HTML chunk read and flagged', md)

box = ('<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:checkBox><w:default w:val="0"/>'
       '<w:checked/></w:checkBox></w:ffData></w:fldChar></w:r><w:r><w:instrText> FORMCHECKBOX </w:instrText></w:r>'
       '<w:r><w:fldChar w:fldCharType="end"/></w:r>')
md, _, _ = convert_body(p(run('Agree ') + box))
check('Agree ☒' in md, 'old-style form checkbox keeps its ticked state', md)

md, _, _ = convert_body(p(math(mr('a+') + '<w:del><w:r><w:delText>OLD</w:delText></w:r></w:del>' +
                               '<w:ins>' + mr('b') + '</w:ins>' +
                               '<m:acc><m:accPr><m:chr m:val="⃛"/></m:accPr><m:e>' + mr('x') + '</m:e></m:acc>')))
check('OLD' not in md and r'\overset{⃛}{x}' in md, 'deleted text kept out of equations; unknown accent kept', md)

deleted = p('', '<w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr><w:rPr><w:del/></w:rPr>')
md, _, _ = convert_body(item('Top', 0) + item('one', 1) + deleted + item('two', 1))
check('- b) two' in md, 'a deleted list item takes no number', md)

md, _, missing = convert_body(p(run('Path C:\\Users\\', '<w:b/>') + run(' then Wow!') +
                                '<w:hyperlink r:id="link1">' + run('see') + '</w:hyperlink>') +
                              p(run('Total') + '<w:r><w:br/></w:r>' + run('--')) +
                              p(run('Note:', '<w:b/>') + run('see &amp;copy; here')) +
                              p(run('Issue #'), '<w:pStyle w:val="Heading2"/>'))
check(r'**Path C:\Users\\**' in md and r'Wow\![see]' in md and '\\--' in md and r'\&copy;' in md
      and '<strong>Note:</strong>see' in md and r'## Issue \#' in md,
      'escaping across runs, before links, under lines, for entities and heading ends', md)
check(missing == [], 'none of these cause false missing-text reports', str(missing))

with tempfile.TemporaryDirectory() as folder:
    plain = Path(folder) / 'plain.docx'
    docx(plain, p(run('STRICT12 text')))
    strict = Path(folder) / 'strict.docx'
    with zipfile.ZipFile(plain) as src, zipfile.ZipFile(strict, 'w') as out:
        for entry in src.infolist():
            data = src.read(entry)
            for usual, strict_name in docx_reader.STRICT:
                data = data.replace(strict_name, usual)
            out.writestr(entry, data)
    import convert
    output, _, _ = convert.convert_file(strict)
    check('STRICT12 text' in output.read_text(encoding='utf-8'), 'Strict Open XML file is read', '')

md, _, missing = convert_body(p('<w:r><w:ruby><w:rt>' + run('kan') + '</w:rt><w:rubyBase>' + run('BASEJI') +
                                '</w:rubyBase></w:ruby></w:r>'))
check('BASEJI(kan)' in md and missing == [], 'pronunciation guide (ruby) keeps its base text', md)

md, _, _ = convert_body('<w:tbl><w:tr>' + cell('Data 1') + cell('Data 2') + '</w:tr></w:tbl>' +
                        p(run('Under', '<w:u w:val="single"/>') + run(' and ') +
                          '<w:hyperlink w:anchor="_Toc1">' + run('Contents entry') + '</w:hyperlink>'))
check('|  |  |\n| --- | --- |\n| Data 1 | Data 2 |' in md, 'without a marked header row the header stays empty', md)
check('<u>Under</u> and Contents entry' in md and '_Toc1' not in md,
      'underline kept; links to bookmarks keep only their text', md)
