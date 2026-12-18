"""Regression checks for print-only content and literal spreadsheet/CSV data."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sheets, xlsx_reader
import openpyxl
SCRATCH = Path(__file__).resolve().parents[1] / "tmp"
SCRATCH.mkdir(exist_ok=True)


class Checks(unittest.TestCase):
    def test_print_text_variants_survive(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            path=Path(tmp)/'headers.xlsx';book=openpyxl.Workbook();sheet=book.active
            sheet['A1']='body'
            for name in ('oddHeader','evenHeader','firstHeader','oddFooter','evenFooter','firstFooter'):
                getattr(sheet,name).center.text=name+'-ONLY &P / &N'
            book.save(path)
            parsed=xlsx_reader.read(path).sheets[0]
            self.assertEqual(len(parsed.print_text),6)
            flags=[];out=sheets.read_sheet(parsed,flags)
            for name in ('oddHeader','evenHeader','firstHeader','oddFooter','evenFooter','firstFooter'):
                self.assertIn(name+'-ONLY',out)
            self.assertIn('&amp;P',out)
            self.assertTrue(any('print headers' in f['reason'] for f in flags))

    def test_custom_percent_is_never_misinterpreted(self):
        for fmt in ('0"% literal"',r'0\%', '0%;[Red]-0%', '[>1]0%;0', '0_%', '0*%', '0%%'):
            with self.subTest(fmt=fmt):
                out=sheets.shown(.15,fmt)
                self.assertTrue(out.startswith('0.15 ('),out)
                self.assertIn('display not reconstructed',out)
        self.assertEqual(sheets.shown(.125,'0.00%'),'12.50%')
        self.assertEqual(sheets.shown(.0333,'0.0%'),'3.3% (exact 0.0333)')
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            p=Path(tmp)/'custom.xlsx';w=openpyxl.Workbook();w.active['A1']=.15;w.active['A1'].number_format='0"% literal"';w.save(p)
            flags=[];out=sheets.read_sheet(xlsx_reader.read(p).sheets[0],flags)
            self.assertIn('0.15',out);self.assertIn('% literal',out)
            self.assertTrue(any('number format display' in f['reason'] for f in flags))

    def test_csv_cr_and_markup_are_literal(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            p=Path(tmp)/'quoted.csv';p.write_bytes(b'a,b\n"left\rright","**bold** [x](u) <script> & `x` \\ path"\n')
            flags=[];out='\n'.join(sheets.read_csv(p,flags))
            self.assertIn('left / right',out);self.assertNotIn('\r',out)
            self.assertIn(r'\*\*bold\*\*',out);self.assertIn(r'\[x\]',out)
            self.assertIn('&lt;script&gt;',out);self.assertIn('&amp;',out)
            self.assertIn(r'\`x\`',out);self.assertIn(r'\\ path',out)
            self.assertEqual(flags,[])

    def test_csv_malformed_warned_and_recovered(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
            p=Path(tmp)/'broken.csv';p.write_text('a,b\n"unterminated,x\n',encoding='utf-8')
            flags=[];out='\n'.join(sheets.read_csv(p,flags))
            self.assertIn('unterminated,x',out)
            self.assertTrue(any('malformed CSV quoting' in f['reason'] for f in flags))
            p.write_text('a,b\n"a""b","first\nsecond"\n',encoding='utf-8')
            flags=[];out='\n'.join(sheets.read_csv(p,flags))
            self.assertIn('a"b',out);self.assertIn('first / second',out);self.assertEqual(flags,[])


if __name__=='__main__':unittest.main()
