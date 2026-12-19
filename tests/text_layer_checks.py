"""Damaged text layers: symbol-font private-use codes, mojibake, doubled lines, and unreadable codes."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pdf_pipeline  # noqa: E402
import pdfengine  # noqa: E402
import textlayer  # noqa: E402

TO_UNICODE = (b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def /CMapType 2 def '
              b'1 begincodespacerange <00> <FF> endcodespacerange %d beginbfchar %s endbfchar endcmap end end')


def build(content, font, extra=()):
    """A one-page PDF: the content stream, font 1 and any further objects (numbered from 6)."""
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
               b'/Resources << /Font << /F1 5 0 R >> >> >>',
               b'<< /Length %d >>\nstream\n' % len(content) + content + b'\nendstream', font, *extra]
    out, offsets = bytearray(b'%PDF-1.4\n'), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % number + body + b'\nendobj\n'
    start = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    out += b''.join(b'%010d 00000 n \n' % o for o in offsets)
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, start)
    return bytes(out)


def with_map(pairs, content):
    """Helvetica whose ToUnicode sends each code to the given UTF-16 hex string."""
    body = b' '.join(b'<%02X> <%s>' % (code, value) for code, value in pairs)
    cmap = TO_UNICODE % (len(pairs), body)
    stream = b'<< /Length %d >>\nstream\n' % len(cmap) + cmap + b'\nendstream'
    font = b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding /ToUnicode 6 0 R >>'
    return build(content, font, [stream])


def convert(data):
    folder = Path(tempfile.mkdtemp())
    (folder / 'p.pdf').write_bytes(data)
    records = pdf_pipeline.extract_pdf(folder / 'p.pdf', folder / 'out')
    return records[0]


class TextLayer(unittest.TestCase):
    def test_symbol_font_private_use_codes_become_greek_and_math(self):
        data = with_map([(1, b'F061'), (2, b'F062'), (3, b'F0A3')],
                        b'BT /F1 12 Tf 72 700 Td (Angles \\001 and \\002 satisfy x \\003 y.) Tj ET')
        record = convert(data)
        self.assertIn('Angles α and β satisfy x ≤ y.', record['markdown'])
        page = pdfengine.open(stream=data)[0]
        self.assertIn('α and β', page.get_text())

    def test_utf8_read_as_latin1_is_repaired(self):
        data = with_map([(1, b'00C300A9'), (2, b'00E220AC2122'), (3, b'00C300B6')],
                        b'BT /F1 12 Tf 72 700 Td (The caf\\001 owner\\002s sch\\003n garden.) Tj ET')
        record = convert(data)
        self.assertIn('The café owner’s schön garden.', record['markdown'])
        self.assertIn('café owner’s schön', pdfengine.open(stream=data)[0].get_text())

    def test_text_drawn_twice_for_a_bold_look_is_read_once(self):
        font = b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>'
        content = (b'BT /F1 12 Tf 72 700 Td (Total revenue rose sharply) Tj ET '
                   b'BT /F1 12 Tf 72.4 700 Td (Total revenue rose sharply) Tj ET')
        record = convert(build(content, font))
        self.assertEqual(record['markdown'].count('Total revenue rose sharply'), 1)

    def test_a_repeated_line_the_page_really_has_twice_stays(self):
        font = b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>'
        content = (b'BT /F1 12 Tf 72 700 Td (Total revenue rose sharply) Tj ET '
                   b'BT /F1 12 Tf 72 640 Td (Total revenue rose sharply) Tj ET')
        record = convert(build(content, font))
        self.assertEqual(record['markdown'].count('Total revenue rose sharply'), 2)

    def test_codes_with_no_unicode_value_are_flagged(self):
        font = (b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding << /Type /Encoding '
                b'/BaseEncoding /WinAnsiEncoding /Differences [1 /g12 /g13] >> >>')
        record = convert(build(b'BT /F1 12 Tf 72 700 Td (Value \\001 and \\002 here) Tj ET', font))
        self.assertTrue(any('unreadable' in reason for reason in record['reasons']), record['reasons'])

    def test_strings(self):
        self.assertEqual(textlayer.fix_text('\uf0b7 item \uf0a7 other'), '• item ▪ other')
        self.assertEqual(textlayer.fix_text('Â© 2020 â€” done'), '© 2020 — done')
        self.assertEqual(textlayer.fix_text('Ã is a letter'), 'Ã is a letter')
        self.assertEqual(textlayer.repair_lines('Value (cid:5) and x', 'Value ≤ and x'), 'Value ≤ and x')
        # a different line is not a match
        self.assertEqual(textlayer.repair_lines('Value (cid:5) and x', 'Other ≤ and y'), 'Value (cid:5) and x')
        self.assertEqual(textlayer.damage('a (cid:3) \x01 \ufffd \uf0aa')['cid'], 1)


if __name__ == '__main__':
    unittest.main()
