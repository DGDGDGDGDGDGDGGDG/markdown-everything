"""Tables of figures with no ruling are read by their rows, and prose that is merely aligned is not."""
from pathlib import Path
import sys
import unittest

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pdfengine
import structure


def make(rows, path):
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=300)
    for r, row in enumerate(rows):
        for x, cell in zip((40, 190, 320), row):
            page.insert_text((x, 60 + r * 14), cell, fontsize=9)
    doc.save(str(path))
    return pdfengine.open(str(path))[0]


class Spaced(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = Path(tempfile.mkdtemp())

    def test_unruled_figure_table_is_found_with_rows_whole(self):
        page = make([('System', 'Test Frame Accuracy', 'WER'), ('Baseline', '58.9%', '10.9%'),
                     ('10xEnsemble', '61.1%', '10.7%'), ('Distilled Single model', '60.8%', '10.7%')], self.dir / 'a.pdf')
        tables, _ = structure.checked_tables(page)
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]['header'], ['System', 'Test Frame Accuracy', 'WER'])
        self.assertEqual(tables[0]['rows'][2], ['Distilled Single model', '60.8%', '10.7%'])

    def test_text_columns_are_not_a_table(self):
        page = make([('Alpha beta', 'gamma delta', 'epsilon'), ('one two', 'three four', 'five'),
                     ('six seven', 'eight nine', 'ten')], self.dir / 'b.pdf')
        self.assertEqual(structure.spaced_tables(page), [])

    def test_dot_leader_rows_are_not_a_table(self):
        page = make([('Item', 'Year', 'Cost'), ('Tax .....', '1990', '1,200'), ('Fee .....', '1991', '3,400'),
                     ('Levy .....', '1992', '5,600')], self.dir / 'c.pdf')
        self.assertEqual(structure.spaced_tables(page), [])


if __name__ == '__main__':
    unittest.main()
