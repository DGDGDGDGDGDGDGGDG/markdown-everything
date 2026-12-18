"""Regression checks for merged Word cells retaining their Markdown columns."""
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import office


def rows(markdown):
    return [[cell.strip() for cell in line.strip().strip('|').split('|')]
            for line in markdown.splitlines() if line.startswith('|')]


with tempfile.TemporaryDirectory() as temporary:
    source = Path(temporary) / 'merged.docx'
    def cell(text='', props=''):
        return f'<w:tc><w:tcPr>{props}</w:tcPr><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>'

    def row(*cells):
        return '<w:tr>' + ''.join(cells) + '</w:tr>'

    def table(*rows):
        return '<w:tbl><w:tblGrid>' + '<w:gridCol w:w="2000"/>' * 3 + '</w:tblGrid>' + ''.join(rows) + '</w:tbl>'

    span = '<w:gridSpan w:val="2"/>'
    start, follow = '<w:vMerge w:val="restart"/>', '<w:vMerge/>'
    body = '<w:p><w:r><w:t>Workflow</w:t></w:r></w:p>'
    body += table(row(cell('Use case'), cell('Buy a phone', span)),
                  row(cell('Flow', start), cell('Actor'), cell('System')),
                  row(cell('', follow), cell('1. Pay'), cell('1.1 Confirm')),
                  row(cell('Exception'), cell('No stock', span)))
    body += table(row(cell('Core goal'), cell('Use case'), cell('Actors')),
                  row(cell('Buying', start), cell('Search'), cell('Buyer')),
                  row(cell('', follow), cell('List'), cell('Buyer')),
                  row(cell('', follow), cell('Handover'), cell('Buyer')))
    body += '<w:p><w:r><w:t>After both tables</w:t></w:r></w:p>'
    with zipfile.ZipFile(source, 'w') as archive:
        archive.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr('_rels/.rels',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>')
        archive.writestr('word/document.xml',
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body>' + body + '</w:body></w:document>')
    flags = []
    markdown = office.word_markdown(source, flags)
    actual = rows(markdown)
    assert ['', '1. Pay', '1.1 Confirm'] in actual, markdown
    assert ['Flow', 'Actor', 'System'] in actual, markdown
    assert ['', 'Handover', 'Buyer'] in actual, markdown
    assert ['Use case', 'Buy a phone', ''] in actual, markdown
    assert all(len(row) == 3 for row in actual), markdown
    assert 'Workflow' in markdown and 'After both tables' in markdown
    assert {f['where'] for f in flags} == {'Table 1', 'Table 2'}, flags
    assert all(f['view'] == 'rendered' for f in flags)
    print('pass real DOCX horizontal and vertical merges retain all three columns')
    with patch.object(office, 'word_table_grid', side_effect=ValueError('normalization failed')):
        try:
            office.word_markdown(source, [])
        except Exception as exc:
            assert 'normalization failed' in str(exc), exc
        else:
            raise AssertionError('Failed table normalization silently used the old converter')
    print('pass table conversion failure cannot silently fall back to shifted cells')

flags = []
html = office.word_table_grid('<table><tr><th>A</th><th>B</th></tr>'
                              '<tr><td>Only one</td></tr></table>', flags)
parsed = BeautifulSoup(html, 'html.parser')
assert len(parsed.find_all('tr')[1].find_all('td')) == 2
assert any('ragged' in f['reason'] for f in flags), flags
print('pass ragged rows padded and explicitly warned about')

flags = []
html = office.word_table_grid('<table><tr><td rowspan="99">Bad span</td>'
                              '<td>B</td></tr></table>', flags)
assert 'Bad span' in html and any('invalid spans' in f['reason'] for f in flags)
print('pass invalid spans retain content and trigger review')

flags = []
office.word_table_grid('<table><tr><th>A</th><th>B</th></tr>'
                       '<tr><td>One</td><td>Two</td></tr></table>', flags)
assert not flags, flags
print('pass ordinary rectangular table needs no extra warning')

flags = []
html = office.word_table_grid('<table><tr><td rowspan="2" colspan="2">Group</td><td>A</td></tr>'
                              '<tr><td>B</td></tr></table>', flags)
parsed = BeautifulSoup(html, 'html.parser')
assert [[c.get_text() for c in r.find_all('td', recursive=False)]
        for r in parsed.find_all('tr')] == [['Group', '', 'A'], ['', '', 'B']]
print('pass combined row and column span reserves every covered position')

flags = []
html = office.word_table_grid('<table><tr><td>Outer<table><tr><td>Inner</td></tr></table>'
                              '</td><td>Right</td></tr></table>', flags)
parsed = BeautifulSoup(html, 'html.parser')
assert len(parsed.table.find_all('tr', recursive=False)) == 1
assert [c.get_text() for c in parsed.table.tr.find_all('td', recursive=False)] == ['OuterInner', 'Right']
assert any('nested table' in f['reason'] for f in flags)
print('pass nested table content retained without treating inner rows as outer rows')
