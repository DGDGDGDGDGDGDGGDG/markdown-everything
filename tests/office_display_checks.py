"""Spreadsheet number formats as displayed, and text a slide takes from its layout or master."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import sheets  # noqa: E402

ACCOUNTING = r'_("$"* #,##0.00_);_("$"* \(#,##0.00\);_("$"* "-"??_);_(@_)'


class NumberFormats(unittest.TestCase):
    def test_shown_as_the_spreadsheet_does(self):
        for value, fmt, expected in (
                (198300, ACCOUNTING, '$198,300.00'), (-7627.51, ACCOUNTING, '$(7,627.51)'), (0, ACCOUNTING, '$-'),
                (36399, r'"$"#,##0', '$36,399'), (-1234, '#,##0_);(#,##0)', '(1,234)'), (-5, '0.00', '-5.00'),
                (42, '00000', '00042'), (3, '0.##', '3'), (7, '0 "days"', '7 days'), (5, '[$€-407] #,##0.00', '€ 5.00'),
                (2500, '#,##0.0,"k"', '2.5k'), (0, '#', '0'), (12, 'General', '12'), (12, '@', '12')):
            with self.subTest(value=value, fmt=fmt):
                self.assertEqual(sheets.shown(value, fmt), expected)

    def test_rounding_and_lost_signs_keep_the_stored_value(self):
        self.assertEqual(sheets.shown(6229.362, '#,##0.00'), '6,229.36 (exact 6229.362)')
        self.assertEqual(sheets.shown(1500000, '#,##0,,"M"'), '2M (exact 1500000)')
        self.assertEqual(sheets.shown(-5, '0;[Red]0'), '5 (exact -5)')
        self.assertEqual(sheets.shown(1234567890.5, '#,##0'), '1,234,567,891 (exact 1234567890.5)')
        self.assertEqual(sheets.shown(5e-10, '0.000'), '0.000 (exact 5e-10)')
        self.assertEqual(sheets.shown(5e-13, '0%'), '0% (exact 5e-13)')
        self.assertEqual(sheets.shown(43889.945, '#,##0.00'), '43,889.95 (exact 43889.945)')
        self.assertEqual(sheets.shown(100000, '#,##0,'), '100 (exact 100000)')
        self.assertEqual(sheets.shown(2000000, '#,##0,,"M"'), '2M')
        self.assertEqual(sheets.shown(1100, '0.0,"K"'), '1.1K')
        self.assertEqual(sheets.shown(.1 + .2, '0.0'), '0.3')
        self.assertEqual(sheets.shown(5, ';;;'), '5')

    def test_dates_and_times_are_shown_in_the_cell_format(self):
        from datetime import datetime as at, time, timedelta
        day = at(2025, 1, 31)
        for value, fmt, expected in (
                (day, 'd-mmm-yy', '31-Jan-25'), (day, 'm/d/yyyy', '1/31/2025'), (day, 'dd/mm/yyyy', '31/01/2025'),
                (day, r'[$-409]dddd, mmmm d, yyyy;@', 'Friday, January 31, 2025'), (day, 'yyyy-mm-dd', '2025-01-31'),
                (day, 'd-mmm', '31-Jan (exact 2025-01-31)'), (day, 'mmm-yy', 'Jan-25 (exact 2025-01-31)'),
                (at(2025, 1, 2), 'd/m/yyyy', '2/1/2025 (exact 2025-01-02)'), (at(2025, 1, 2), 'yy/mm/dd', '25/01/02 (exact 2025-01-02)'),
                (at(1925, 1, 31), 'd-mmm-yy', '31-Jan-25 (exact 1925-01-31)'),
                (at(2025, 1, 31, 15, 5), 'm/d/yyyy h:mm', '1/31/2025 15:05'),
                (at(2025, 1, 31, 15, 5), 'd mmm yyyy', '31 Jan 2025 (exact 2025-01-31 15:05)'),
                (time(15, 5), 'h:mm AM/PM', '3:05 PM'), (time(0, 5, 9), 'mm:ss', '05:09'),
                (time(9, 5, 30), 'hh:mm', '09:05 (exact 09:05:30)'), (time(1, 2, 3, 400000), 'h:mm:ss.0', '1:02:03.4'),
                (timedelta(hours=30, minutes=15), '[h]:mm', '30:15'), (timedelta(minutes=90), '[mm]:ss', '90:00'),
                (timedelta(hours=30, seconds=5), '[h]:mm', '30:00 (exact 30:00:05)'),
                (day, '[$-804]d mmmm yyyy', '2025-01-31'), (day, 'ge.m.d', '2025-01-31'), (day, 'General', '2025-01-31')):
            with self.subTest(value=value, fmt=fmt):
                self.assertEqual(sheets.shown(value, fmt), expected)

    def test_formats_that_are_not_understood_say_so(self):
        for fmt in ('# ?/?', '0.00E+00', '[<1000]0;0.0,"k"', '000-0000 000'):
            with self.subTest(fmt=fmt):
                self.assertIn('display not reconstructed', sheets.shown(1234, fmt))


class SlideBackground(unittest.TestCase):
    def test_master_text_is_written_once(self):
        from pptx import Presentation
        from pptx.oxml.ns import qn
        import office

        deck = Presentation()
        box = deck.slide_masters[0].shapes._spTree
        first = deck.slides.add_slide(deck.slide_layouts[6])
        deck.slides.add_slide(deck.slide_layouts[6])
        note = first.shapes.add_textbox(0, 0, 100, 100)
        note.text_frame.text = 'Funded under grant 123'
        note._element.find(qn('p:nvSpPr')).find(qn('p:cNvPr')).set('id', '90')
        box.append(note._element)  # move the text box to the master
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'deck.pptx'
            deck.save(path)
            text, _ = office.convert(path, Path(tmp))
        self.assertIn('Funded under grant 123 (on 2 slides, first: slide 1)', text)
        self.assertEqual(text.count('Funded under grant 123'), 1)


if __name__ == '__main__':
    unittest.main()
