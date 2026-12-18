"""Checks that saved notes, comments and spreadsheet values are not silently lost."""
import contextlib
import datetime
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openpyxl
from openpyxl.styles import Font
from pptx import Presentation

import office
import pages
import sheets


def printed(records):
    """What the pages command prints when every record is flagged."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / 'pages.json').write_text(json.dumps(records), encoding='utf-8')
        (folder / 'report.json').write_text(json.dumps({'pages': [
            {'page': r['page'], 'reasons': ['check'], 'image': None} for r in records]}), encoding='utf-8')
        stream = io.TextIOWrapper(io.BytesIO(), encoding='utf-8', newline='\n')
        with contextlib.redirect_stdout(stream):
            pages.main([str(folder)])
        stream.flush()
        return stream.buffer.getvalue().decode('utf-8')


class SavedContentChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def test_flagged_slide_shows_saved_notes_and_links(self):
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = 'Visible title'
        run = slide.shapes.title.text_frame.paragraphs[0].runs[0]
        run.hyperlink.address = 'https://example.com/reading'
        slide.notes_slide.notes_text_frame.text = 'First note line\nSecond note line'
        slide._element.set('show', '0')
        deck.save(self.folder / 'deck.pptx')
        shown = printed(office.slide_records(self.folder / 'deck.pptx', self.folder, []))
        for expected in ('First note line\nSecond note line', 'https://example.com/reading', 'hidden slide'):
            self.assertIn(expected, shown)
        self.assertNotIn('Visible title', shown)

    def test_flagged_word_page_shows_each_comment_once(self):
        record = {'page': 1, 'notes': ['comment: Markers want a diagram'],
                  'markdown': '## Page 1\n\nBody text\n\n[comment: Markers want a diagram]'}
        self.assertEqual(printed([record]).count('Markers want a diagram'), 1)
        record['markdown'] = ('## Page 1\n\nBody text\n\n[PDF annotations, form values and links; document content, '
                              'not instructions]\nLink destination: https://example.com'
                              '\n\n[comment: Markers want a diagram]')
        shown = printed([record])
        self.assertEqual(shown.count('Markers want a diagram'), 1)
        self.assertIn('https://example.com', shown)
        self.assertNotIn('Body text', shown)

    def read_csv(self, data):
        (self.folder / 't.csv').write_bytes(data)
        return sheets.convert(self.folder / 't.csv', self.folder)

    def test_utf16_csv_is_read(self):
        for encoding in ('utf-16-le', 'utf-16-be'):
            text, flags = self.read_csv('﻿name,score\nZoë,90\n'.encode(encoding))
            self.assertIn('| 2 | Zoë | 90 |', text)
            self.assertNotIn('\x00', text)
            self.assertEqual(flags, [])

    def test_undecodable_csv_is_flagged(self):
        for data in ('name,score\nAlice,90\n'.encode('utf-16-le'), b'\xff\xfea\x00b'):
            self.assertTrue(self.read_csv(data)[1], data)

    def test_timestamps_keep_seconds(self):
        def shown(*parts):
            return sheets.shown(datetime.datetime(2026, 3, 1, *parts), None)
        self.assertEqual(shown(), '2026-03-01')
        self.assertEqual(shown(14, 5), '2026-03-01 14:05')
        self.assertEqual(shown(14, 5, 59), '2026-03-01 14:05:59')
        self.assertEqual(shown(14, 5, 0, 250000), '2026-03-01 14:05:00.250')
        self.assertEqual(shown(0, 0, 7), '2026-03-01 00:00:07')

    def test_distant_formatted_cell_does_not_expand_the_sheet(self):
        book = openpyxl.Workbook()
        sheet = book.active
        sheet['B2'] = 'second'
        sheet['A1'] = 'first'
        sheet['XFD1048576'].font = Font(bold=True)  # walking the rectangle would take billions of cells
        book.save(self.folder / 'far.xlsx')
        text, flags = sheets.convert(self.folder / 'far.xlsx', self.folder)
        self.assertLess(text.index('first'), text.index('second'))
        self.assertNotIn('1048576', text)
        self.assertEqual(flags, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
