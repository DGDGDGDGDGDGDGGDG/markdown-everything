"""Tables set between horizontal rules keep each row on one Markdown row: word tables, and cells over several lines.
Pages are drawn here; no held-out page is used."""
from pathlib import Path
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import banded_tables  # noqa: E402
import pdfengine  # noqa: E402
import structure  # noqa: E402

LONG = 'The committee reviews each request and records its decision in the register of the office.'


def page_with(folder, name, rows, rules, xs=(80, 230, 400)):
    """rows: (height, [cell, ...]); rules: heights of the horizontal lines."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for y in rules:
        page.draw_line((72, y), (500, y), width=.6)
    for y, cells in rows:
        for x, text in zip(xs, cells):
            if text:
                page.insert_text((x, y), text, fontsize=9)
    doc.save(str(folder / name))
    return pdfengine.open(str(folder / name))[0]


def table_of(page):
    tables = structure.checked_tables(page)[0]
    return [(t['header'], t['rows']) for t in tables]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        names = ['Set', 'Languages', 'Region']
        rows = [(113, names), (133, ['English', 'English only', 'Island']),
                (148, ['Restricted', 'German and Spanish', 'Coast']),
                (163, ['European', 'Polish, Czech,', 'Inland']), (174, ['', 'Danish and Slovene', ''])]
        found = table_of(page_with(folder, 'words.pdf', rows, (100, 118, 182)))
        assert found == [(names, [['English', 'English only', 'Island'], ['Restricted', 'German and Spanish', 'Coast'],
                                  ['European', 'Polish, Czech, Danish and Slovene', 'Inland']])], found

        names = ['Program', 'Agencies', 'Authority']
        rows, rules = [(113, names)], [100, 118]
        wanted = []
        for i in range(5):
            top = rules[-1]
            rows += [(top + 13, [f'Export control {i}', 'Defense, with the', 'Export Act']),
                     (top + 24, ['system', 'State office', 'of 1979'])]
            rules.append(top + 32)
            wanted.append([f'Export control {i} system', 'Defense, with the State office', 'Export Act of 1979'])
        found = table_of(page_with(folder, 'parted.pdf', rows, rules))
        assert found == [(names, wanted)], found

        # running prose between page rules is not a table
        prose = [(130 + 14 * i, [LONG]) for i in range(12)]
        found = table_of(page_with(folder, 'prose.pdf', prose, (100, 118, 320), xs=(80,)))
        assert not found, found

        # a slanted column heading stands over the column at its lower end, not over those it reaches across
        doc = pymupdf.open()
        page = doc.new_page(width=612, height=792)
        for y in (100, 140, 200):
            page.draw_line((72, y), (500, y), width=.6)
        for x, text in zip((250, 300, 350, 400, 450), ('Northern office', 'Southern office', 'Coastal', 'Inland', 'Island')):
            point = pymupdf.Point(x - 12, 134)
            page.insert_text(point, text, fontsize=8, morph=(point, pymupdf.Matrix(30)))
        for i in range(4):
            for x, text in zip((80, 250, 300, 350, 400, 450), (f'Service {i}', 'Yes', 'No', 'Yes', 'No', 'Yes')):
                page.insert_text((x, 153 + 13 * i), text, fontsize=9)
        doc.save(str(folder / 'slanted.pdf'))
        page = pdfengine.open(str(folder / 'slanted.pdf'))[0]
        upright, flat, _ = banded_tables.pieces(page, page.get_drawings())
        found = banded_tables.rows_between_rules(page, structure.placed_words(page), upright, flat)
        assert [t['header'][1:] for t in found] == [['Northern office', 'Southern office', 'Coastal', 'Inland', 'Island']], found
    print('ruled row checks passed')


if __name__ == '__main__':
    main()
