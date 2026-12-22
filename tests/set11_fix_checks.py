"""Text kept from heading-only and justified tables, a middle rule under part of a table, signed change columns."""
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402

# 1. A first line that the first reader wrote as a table of nothing but a heading row is kept as text,
#    and a heading row whose words stand elsewhere on the page is still dropped.
lone = '| (d) APPLICATION |  | OF PROVISIONS |\n| --- | --- | --- |\nof this section'
assert structure.drop_empty_tables(lone) == '(d) APPLICATION OF PROVISIONS\nof this section', structure.drop_empty_tables(lone)
repeat = 'Name Total\n\n| Name | Total |\n| --- | --- |\nmore'
assert '|' not in structure.drop_empty_tables(repeat) and structure.drop_empty_tables(repeat).count('Total') == 1

# 2. A fully justified paragraph written as a table becomes its lines again; a table of names stays a table.
assert structure.justified_prose([['in', 'Public', 'Law', 'for', 'the', 'funds', 'of'],
                                  ['sections', '330', 'through', '340', 'of', 'the', 'Act']])
assert not structure.justified_prose([['Model', 'Score', 'CoLA', 'MNLI'], ['ELMo', '68.7', '44.1', '68.6'],
                                      ['BERT-base', '79.5', '56.3', '86.7']])


def page_of(draw):
    doc = pymupdf.open()
    draw(doc.new_page(width=500, height=500))
    return pdfengine.open(stream=doc.tobytes())[0]


def text(page, x, y, value):
    page.insert_text((x, y), value, fontsize=8, fontname='helv')


# 3. Top and bottom rules across the table and a middle rule under the value columns only.
def booktabs(page):
    for y, x in ((60, 100), (92, 170), (140, 100)):
        page.draw_line((x, y), (330, y))
    for x, value in ((100, 'Model'), (190, 'IMDb'), (270, 'SQuAD')):
        text(page, x, 76, value)
    for i, row in enumerate((('BERT base', '93.46', '81.2'), ('DistilBERT', '92.82', '77.7'), ('Distil D', '-', '79.1'))):
        for x, value in zip((100, 190, 270), row):
            text(page, x, 106 + 12 * i, value)


tables = structure.checked_tables(page_of(booktabs))[0]
assert tables and tables[0]['header'] == ['Model', 'IMDb', 'SQuAD'] and len(tables[0]['rows']) == 3, tables


# 4. A signed change in a further column joins the dotted row it belongs to.
def changes(page):
    for i, change in enumerate(('+10,000', '+9,000', '+15,000', '+12,000')):
        y = 80 + 12 * i
        text(page, 60, y, 'MINOR CONSTRUCTION')
        text(page, 170, y, '.' * 40)
        text(page, 270, y, '31,500')
        text(page, 320, y, '41,500')
        text(page, 385, y, change)


assert 'MINOR CONSTRUCTION' in structure.page_text(page_of(changes), [])[0]
assert any('41,500 +10,000' in line for line in structure.page_text(page_of(changes), [])[0].splitlines())
