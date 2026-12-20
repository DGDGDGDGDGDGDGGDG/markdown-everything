"""A page rebuilt from its own text because the first extractor wrote false table rows keeps a real table's rows.
The first extractor is a stand-in that writes chosen rows; the pages are drawn here."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pdf_pipeline  # noqa: E402

ROWS = [['Region', 'Houses', 'Males', 'Females'], ['North', '1204', '5531', '4980'], ['South', '2310', '9120', '8042'],
        ['East', '3351', '12874', '11250'], ['West', '1987', '7745', '7201']]


def page_with(rows):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 80), 'Then P(A) = 1 - P(B) holds for any events A and B.', fontsize=12)
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            page.insert_text((72 + c * 90, 140 + r * 40), cell, fontsize=11)  # rows far apart: the page's own words are not read as a table
    return document


def first_reading(rows, extra=''):
    return '\n'.join('| ' + ' | '.join(r) + ' |' for r in rows) + '\n(cid:90)' + extra


def convert(rows, markdown):
    class Fake:
        def convert(self, path):
            class Result:
                text_content = markdown
            return Result()
    with tempfile.TemporaryDirectory() as folder, mock.patch.object(pdf_pipeline, 'MarkItDown', Fake):
        source = Path(folder) / 'in.pdf'
        page_with(rows).save(source)
        return pdf_pipeline.extract_pdf(source, Path(folder) / 'out')[0]


class KeptTable(unittest.TestCase):
    def test_real_table_rows_survive_the_rebuild(self):
        record = convert(ROWS, first_reading(ROWS) + '\n' + '\n'.join(f'| x{i} | y{i} | z |' for i in range(20)))
        self.assertIn('P(A) = 1 - P(B)', record['markdown'])
        self.assertIn('| South | 2310 | 9120 | 8042 |', record['markdown'])
        self.assertNotIn('x3', record['markdown'])
        self.assertNotIn('(cid:', record['markdown'])
        self.assertTrue(any('kept beside the rebuilt text' in r for r in record['reasons']))

    def test_false_rows_ragged_rows_and_foreign_words_are_not_kept(self):
        false_rows = [[f'a{i}', f'b{i}', 'c'] for i in range(20)]  # words the page does not hold
        ragged = [r[:3 + (i % 2)] for i, r in enumerate(ROWS * 2)]  # cell counts differ row to row
        cids = [[c if i != 2 else '(cid:88)' for c in r] for i, r in enumerate(ROWS)]
        wrong = [r[:] for r in ROWS]
        wrong[3][2] = 'invented'
        for rows in (false_rows, ragged, cids, wrong):
            padding = '\n' + '\n'.join(f'| x{i} | y{i} | z |' for i in range(20))
            record = convert(ROWS, first_reading(rows) + padding)
            self.assertNotIn('kept beside the rebuilt text', ' '.join(record['reasons']), rows)
            self.assertNotIn('invented', record['markdown'])
            self.assertNotIn('| a3 |', record['markdown'])
            self.assertIn('first extractor wrote table rows', ' '.join(record['reasons']))


SCORES = [['Method', 'BLEU score'], ['Ensemble of 2 reversed LSTMs, beam size 12', '34.81'], ['Single reversed LSTM, beam size 12', '30.59'],
          ['Baseline system on the same test set', '33.30'], ['Best result of the previous work', '37.00'], ['Rescoring the baseline list', '36.50']]


def score_page(rows):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 80), 'Then P(A) = 1 - P(B) holds for any events A and B.', fontsize=12)
    for r, row in enumerate(rows):
        page.insert_text((72, 140 + r * 20), row[0], fontsize=11)
        page.insert_text((400, 140 + r * 20), row[1], fontsize=11)
    return document


def convert_page(document, markdown):
    class Fake:
        def convert(self, path):
            class Result:
                text_content = markdown
            return Result()
    with tempfile.TemporaryDirectory() as folder, mock.patch.object(pdf_pipeline, 'MarkItDown', Fake):
        source = Path(folder) / 'in.pdf'
        document.save(source)
        return pdf_pipeline.extract_pdf(source, Path(folder) / 'out')[0]


class KeptWideTable(unittest.TestCase):
    padding = '\n(cid:90)\n' + '\n'.join(f'| x{i} | y{i} | z |' for i in range(20))

    def table(self, rows):
        return '\n'.join('| ' + ' | '.join(r) + ' |' for r in rows)

    def test_two_column_table_with_long_labels_is_kept(self):
        record = convert_page(score_page(SCORES), self.table(SCORES) + self.padding)
        self.assertIn('| Ensemble of 2 reversed LSTMs, beam size 12 | 34.81 |', record['markdown'])
        self.assertNotIn('x3', record['markdown'])
        self.assertIn('kept beside the rebuilt text', ' '.join(record['reasons']))

    def test_one_ragged_row_does_not_lose_the_table(self):
        rows = [r[:] for r in SCORES]
        rows[4] = rows[4] + ['']
        document = score_page(rows)
        record = convert_page(document, self.table(rows) + self.padding)
        self.assertIn('| Single reversed LSTM, beam size 12 | 30.59 |', record['markdown'])
        self.assertIn('kept beside the rebuilt text', ' '.join(record['reasons']))

    def test_scores_that_are_not_beside_their_labels_are_not_kept(self):
        swapped = [[r[0], SCORES[(i + 1) % len(SCORES)][1]] for i, r in enumerate(SCORES)]
        record = convert_page(score_page(SCORES), self.table(swapped) + self.padding)
        self.assertNotIn('kept beside the rebuilt text', ' '.join(record['reasons']))

    def test_short_debris_cells_are_not_kept(self):
        rows = [['A', 'B'], ['P', 'A'], ['B', 'P'], ['A', 'A'], ['B', 'B']]
        record = convert_page(score_page(rows), self.table(rows) + self.padding)
        self.assertNotIn('kept beside the rebuilt text', ' '.join(record['reasons']))

    def test_prose_split_into_two_cells_beyond_60_characters_is_not_kept(self):
        long = [['This sentence is far longer than a label would ever be, indeed', 'by a wide margin %d' % i] for i in range(5)]
        record = convert_page(score_page(long), self.table(long) + self.padding)
        self.assertNotIn('kept beside the rebuilt text', ' '.join(record['reasons']))


def column_page(rows, left_x=72, right_x=330):
    """Text set column by column: the page text reads the left cells, then the right cells, in stream order."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 80), 'Then P(A) = 1 - P(B) holds for any events A and B.', fontsize=12)
    for r, row in enumerate(rows):
        page.insert_text((left_x, 140 + r * 20), row[0], fontsize=11)
    for r, row in enumerate(rows):
        page.insert_text((right_x, 140 + r * 20), row[1], fontsize=11)
    return document


class KeptSortedTable(unittest.TestCase):
    padding = KeptWideTable.padding

    def table(self, rows):
        return KeptWideTable.table(self, rows)

    def test_table_set_column_by_column_is_kept_through_the_sorted_text(self):
        # The stream order reads every label and then every score, so only the text sorted by position has a row side by side.
        record = convert_page(column_page(SCORES), self.table(SCORES) + self.padding)
        self.assertIn('| Single reversed LSTM, beam size 12 | 30.59 |', record['markdown'])
        self.assertIn('kept beside the rebuilt text', ' '.join(record['reasons']))

    def test_two_columns_of_prose_read_across_are_not_kept(self):
        prose = [['The committee met on the first day', 'and the members were all present'],
                 ['to hear the report of the clerk', 'before the vote was taken on it'],
                 ['who had counted every paper by hand', 'since the early hours of the morning'],
                 ['and found the totals to agree with', 'the figures sent in by the districts'],
                 ['those sent in the week before that', 'so the minutes were signed at noon']]
        record = convert_page(column_page(prose), self.table(prose) + self.padding)
        self.assertNotIn('kept beside the rebuilt text', ' '.join(record['reasons']))

    def test_formula_lines_split_into_two_cells_are_not_kept(self):
        formulas = [['f(x) = a x + b', 'g(x) = c x + d'], ['h(x) = e x + f', 'k(x) = m x + n'], ['p(x) = q x + r', 's(x) = t x + u'],
                    ['u(x) = v x + w', 'z(x) = y x + a'], ['w(x) = b x + c', 'r(x) = d x + e']]
        record = convert_page(column_page(formulas), self.table(formulas) + self.padding)
        self.assertNotIn('kept beside the rebuilt text', ' '.join(record['reasons']))


if __name__ == '__main__':
    unittest.main()
