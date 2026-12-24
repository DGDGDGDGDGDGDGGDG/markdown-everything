"""Statements on shaded rows keep one Markdown row a line, and abbreviation lists with no lines keep their pairs.
Pages are drawn here; no held-out page is used."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402

STATEMENT = [('Current items:', '', ''), ('Cash in hand', '$ 8,100', '$ 7,200'), ('Stores', '410', '380'),
             ('Money owed', '1,260', '(1,105)'), ('Plant and tools', '2,900', '2,750'), ('Other items', '-', '95'),
             ('Total items', '$ 12,670', '$ 11,530'), ('Net result', '640', '(32)')]
TERMS = [('ABC', 'Annual Budget Committee'), ('CPI', 'Consumer Price Index'), ('DOT', 'Department of Transport'),
         ('GDP', 'Gross Domestic Product'), ('HR', 'Human Resources'), ('IT', 'Information Technology'),
         ('NGO', 'Non-Governmental Organisation')]


def tables_of(folder, name, draw):
    doc = pymupdf.open()
    draw(doc.new_page(width=612, height=792))
    doc.save(str(folder / name))
    page = pdfengine.open(str(folder / name))[0]
    return [(t['header'], t['rows']) for t in structure.checked_tables(page)[0]]


def statement(page):
    def right(x, y, text):
        page.insert_text((x - pymupdf.get_text_length(text, fontsize=9), y), text, fontsize=9)
    right(430, 80, '2023')
    right(520, 80, '2022')
    for i, (label, now, then) in enumerate(STATEMENT):
        y = 100 + 16 * i
        if not i % 2:
            page.draw_rect(pymupdf.Rect(60, y - 11, 540, y + 4), color=None, fill=(.82, .92, 1))
        page.insert_text((64, y), label, fontsize=9)
        for x, value in ((430, now), (520, then)):
            if value.startswith('$ '):
                page.insert_text((x - 70, y), '$', fontsize=9)
                value = value[2:]
            right(x, y, value)


def terms(page):
    for i, (short, long) in enumerate(TERMS):
        page.insert_text((80, 100 + 13 * i), short, fontsize=10)
        page.insert_text((170, 100 + 13 * i), long, fontsize=10)


def companies(page):
    """Name, trade and country beside two shares: three columns of words, not one label."""
    for i, (name, trade, country) in enumerate([('North Bank', 'Banking', 'Austria'), ('South Leasing', 'Leasing', 'Brazil'),
                                                ('East Broker', 'Broker', 'England'), ('West Holding', 'Holding', 'Canada'),
                                                ('Upper Fund', 'Funds', 'Ireland'), ('Lower Trust', 'Trust', 'Norway'),
                                                ('Middle Union', 'Credit', 'Sweden')]):
        y = 100 + 16 * i
        if not i % 2:
            page.draw_rect(pymupdf.Rect(60, y - 11, 540, y + 4), color=None, fill=(.82, .92, 1))
        for x, text in ((64, name), (220, trade), (300, country), (420, '100%'), (500, '95%')):
            page.insert_text((x, y), text, fontsize=9)


def beside_prose(page):
    """An abbreviation list with a column of prose next to it: the prose is not part of the meanings."""
    for i, (short, long) in enumerate(TERMS):
        for x, text in ((60, short), (110, long), (330, 'the committee met again in spring')):
            page.insert_text((x, 100 + 13 * i), text, fontsize=10)


def tight_space(page):
    """A space drawn on its own, with the letters each side closer than a space is wide."""
    width = pymupdf.get_text_length('Cash', fontsize=10)
    page.insert_text((80, 100), 'Cash', fontsize=10)
    page.insert_text((80 + width - .5, 100), ' ', fontsize=10)
    page.insert_text((80 + width + .8, 100), 'held', fontsize=10)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        found = tables_of(folder, 'statement.pdf', statement)
        assert len(found) == 1, found
        header, rows = found[0]
        assert header == ['', '2023', '2022'], header
        assert rows == [list(row) for row in STATEMENT], rows
        found = tables_of(folder, 'terms.pdf', terms)
        assert len(found) == 1, found
        assert [found[0][0], *found[0][1]] == [list(pair) for pair in TERMS], found
        assert not any(header == ['', '', ''] or 'North Bank Banking' in str(rows)
                       for header, rows in tables_of(folder, 'companies.pdf', companies))
        assert 'committee' not in str(tables_of(folder, 'prose.pdf', beside_prose))
        tables_of(folder, 'space.pdf', tight_space)
        words = [w[4] for w in pdfengine.open(str(folder / 'space.pdf'))[0].get_text('words')]
        assert words == ['Cash', 'held'], words
    print('shaded table checks passed')


if __name__ == '__main__':
    main()
