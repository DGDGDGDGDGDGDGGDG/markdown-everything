"""Checks for reading .doc, .ppt and .xls, with and without LibreOffice.

The old-format files are built here with LibreOffice from neutral text, so no
binary samples are kept in the repository.
"""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import convert
import office

SOFFICE = office.find_libreoffice()
FODT = '''<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.text">
<office:styles>
 <style:style style:name="Heading_20_1" style:display-name="Heading 1" style:family="paragraph" style:default-outline-level="1"/>
 <style:style style:name="Heading_20_2" style:display-name="Heading 2" style:family="paragraph" style:default-outline-level="2"/>
</office:styles>
<office:body><office:text>
<text:h text:style-name="Heading_20_1" text:outline-level="1">Orchard report</text:h>
<text:p>Caf\u00e9 prices rose \u2014 \u03a9 mark &lt;tag&gt; kept.<text:note text:note-class="footnote"><text:note-citation>1</text:note-citation><text:note-body><text:p>FOOT33 kept cold</text:p></text:note-body></text:note></text:p>
<text:h text:style-name="Heading_20_2" text:outline-level="2">Stock</text:h>
<table:table table:name="T1"><table:table-column table:number-columns-repeated="3"/>
<table:table-row><table:table-cell><text:p>Fruit</text:p></table:table-cell><table:table-cell><text:p>Count</text:p></table:table-cell><table:table-cell><text:p>Note</text:p></table:table-cell></table:table-row>
<table:table-row><table:table-cell><text:p>Pear</text:p></table:table-cell><table:table-cell><text:p>742</text:p></table:table-cell><table:table-cell><text:p/></table:table-cell></table:table-row>
</table:table>
<text:p>Closing<office:annotation><dc:creator>checker</dc:creator><text:p>COMMENT58 check again</text:p></office:annotation> line END951.<text:note text:note-class="endnote"><text:note-citation>i</text:note-citation><text:note-body><text:p>ENDNOTE44 see back</text:p></text:note-body></text:note></text:p>
</office:text></office:body></office:document>
'''


def make(folder, source, target, name):
    subprocess.run([str(SOFFICE), f'-env:UserInstallation={(folder / "profile").as_uri()}', '--headless',
                    '--convert-to', target, '--outdir', str(folder), str(source)],
                   check=True, capture_output=True, timeout=300)
    made = folder / name
    assert made.exists(), f'LibreOffice did not make {name}'
    return made


def build_doc(folder):
    source = folder / 'report.fodt'
    source.write_text(FODT, encoding='utf-8')
    return make(folder, source, 'doc:MS Word 97', 'report.doc')


def build_ppt(folder):
    from pptx import Presentation
    from pptx.util import Inches
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[1])
    first.shapes.title.text = 'Harvest plan'
    first.placeholders[1].text = 'Pick pears\nStore cold \u03a9'
    box = first.shapes.add_textbox(Inches(1), Inches(6), Inches(4), Inches(1))
    box.text_frame.text = 'BOXTEXT742'
    first.notes_slide.notes_text_frame.text = 'NOTE951 bring ladders'
    second = deck.slides.add_slide(deck.slide_layouts[5])
    second.shapes.title.text = 'Spare slide'
    second._element.set('show', '0')
    source = folder / 'deck.pptx'
    deck.save(source)
    return make(folder, source, 'ppt:MS PowerPoint 97', 'deck.ppt')


def build_xls(folder):
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    book = Workbook()
    sheet = book.active
    sheet.title = 'Stock'
    sheet.append(['Fruit', 'Count', 'Share', 'Picked'])
    sheet.append(['Pear', 742, 0.25, __import__('datetime').date(2024, 3, 5)])
    sheet.append(['Plum', 8.5, 0.5, None])
    sheet['B4'] = '=SUM(B2:B3)'
    sheet['C2'].number_format = sheet['C3'].number_format = '0%'
    sheet['A2'].comment = Comment('CELLNOTE33', 'checker')
    sheet.row_dimensions[3].hidden = True
    sheet.merge_cells('A5:B5')
    sheet['A5'] = 'Merged title'
    hidden = book.create_sheet('Secret')
    hidden['A1'] = 'HIDDEN951'
    hidden.sheet_state = 'hidden'
    source = folder / 'stock.xlsx'
    book.save(source)
    return make(folder, source, 'xls:MS Excel 97', 'stock.xls')


@unittest.skipUnless(SOFFICE, 'LibreOffice is needed to build the sample files')
class LegacyOfficeChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.doc, cls.ppt, cls.xls = build_doc(cls.root), build_ppt(cls.root), build_xls(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def without_office(self, source):
        with patch.object(office, 'find_libreoffice', lambda: None):
            output, _, flags = convert.convert_file(source)
        text = output.read_text(encoding='utf-8')
        self.assertTrue(any(f['reason'].startswith('LibreOffice was not found') for f in flags), flags)
        self.assertTrue(all(f['view'] is None for f in flags))
        return text, flags

    def test_doc_without_libreoffice(self):
        text, flags = self.without_office(self.doc)
        for expected in ('# Orchard report', '## Stock', 'Caf\u00e9 prices rose \u2014 \u03a9 mark &lt;tag&gt; kept.',
                         '| Fruit | Count | Note |', '| Pear | 742 |  |', 'Closing line END951.', '## Footnotes',
                         'FOOT33 kept cold', '## Comments', 'COMMENT58 check again', '## Endnotes',
                         'ENDNOTE44 see back'):
            self.assertIn(expected, text)
        self.assertLess(text.index('END951'), text.index('FOOT33'))
        self.assertTrue(any(f['where'] == 'Tables' for f in flags))

    def test_ppt_without_libreoffice(self):
        text, _ = self.without_office(self.ppt)
        for expected in ('## Slide 1', '### Harvest plan', 'Pick pears', 'Store cold \u03a9', 'BOXTEXT742',
                         'Speaker notes:\n- NOTE951 bring ladders', '## Slide 2 (hidden slide)', '### Spare slide'):
            self.assertIn(expected, text)
        self.assertEqual(text.count('Pick pears'), 1)
        self.assertLess(text.index('Harvest plan'), text.index('Spare slide'))

    def test_xls_without_libreoffice(self):
        text, flags = self.without_office(self.xls)
        for expected in ('## Sheet: Stock', '| Pear | 742 | 25% | 2024-03-05 |', '750.5', 'Hidden rows (still shown below): 3',
                         'CELLNOTE33', 'Merged cells: A5:B5', '## Sheet: Secret (HIDDEN sheet: hidden)', 'HIDDEN951'):
            self.assertIn(expected, text)
        self.assertTrue(any('saved results' in f['reason'] for f in flags))

    def test_fallback_is_announced_when_run(self):
        printed = io.StringIO()
        with patch.object(office, 'find_libreoffice', lambda: None), contextlib.redirect_stdout(printed):
            printed.reconfigure = lambda **_: None
            convert.main([str(self.doc)])
        self.assertIn('Note: LibreOffice was not found', printed.getvalue())

    def test_ppt_with_libreoffice(self):
        output, _, flags = convert.convert_file(self.ppt)
        text = output.read_text(encoding='utf-8')
        for expected in ('Harvest plan', 'Pick pears', 'BOXTEXT742', 'NOTE951'):
            self.assertIn(expected, text)
        self.assertIn('.pptx copy that LibreOffice made', flags[0]['reason'])
        self.assertFalse(any('LibreOffice was not found' in f['reason'] for f in flags))

    def test_unsafe_files_are_refused_without_output(self):
        samples = {
            'plain.doc': b'just words', 'rich.doc': b'{\\rtf1 words}', 'plain.xls': b'a,b\n1,2\n',
            'cut.doc': self.doc.read_bytes()[:1500], 'cut.ppt': self.ppt.read_bytes()[:1500],
            'cut.xls': self.xls.read_bytes()[:1500], 'swapped.doc': self.xls.read_bytes(),
        }
        for name, data in samples.items():
            with self.subTest(name=name):
                path = self.root / name
                path.write_bytes(data)
                with patch.object(office, 'find_libreoffice', lambda: None):
                    with self.assertRaises(Exception) as caught:
                        convert.convert_file(path)
                self.assertIsInstance(caught.exception, ValueError, repr(caught.exception))
                self.assertFalse(path.with_suffix('.md').exists())
                self.assertFalse((self.root / f'{path.stem} - PDF check').exists())

    def test_odt_and_rtf_say_what_is_needed(self):
        path = self.root / 'note.rtf'
        path.write_bytes(b'{\\rtf1 words}')
        with patch.object(office, 'find_libreoffice', lambda: None):
            with self.assertRaisesRegex(RuntimeError, 'save a .docx copy'):
                convert.convert_file(path)


if __name__ == '__main__':
    unittest.main(verbosity=2)
