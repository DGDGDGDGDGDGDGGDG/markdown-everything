"""The MCP server: its three tools, the folder limit and a real session over standard input and output.

Run: python tests/mcp_checks.py
The checks that need the "mcp" extra or LibreOffice are skipped without them.
"""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mcp_server
import office

HAS_MCP = importlib.util.find_spec('mcp') is not None
WORDS = 'The harbour office opens at nine and closes at five on every working day of the week'


def make_pdf(path, pages=2):
    """Page 1 is plain prose; later pages hold a ruled table, so they are flagged."""
    import pymupdf
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), WORDS, fontsize=11)
        for number in range(2, pages + 1):
            page = document.new_page()
            page.insert_text((72, 90), f'Harvest figures, sheet {number}')
            for row, cells in enumerate((('Item', 'Count'), ('Apples', '41'), ('Pears', '57'))):
                for column, value in enumerate(cells):
                    box = pymupdf.Rect(72 + column * 120, 120 + row * 24, 192 + column * 120, 144 + row * 24)
                    page.draw_rect(box, color=(0, 0, 0))
                    page.insert_text((box.x0 + 6, box.y0 + 16), value)
        document.save(path)


def link_folder(link, target):
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(target), str(link))  # needs no special right, unlike a symbolic link
    else:
        os.symlink(target, link, target_is_directory=True)


class ServerChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(self.temporary.name).resolve()
        self.allowed, self.outside, work = base / 'allowed', base / 'outside', base / 'work'
        for folder in (self.allowed, self.outside, work):
            folder.mkdir()
        self.documents = mcp_server.Documents([self.allowed], work)
        self.pdf = self.allowed / 'report.pdf'
        make_pdf(self.pdf)

    def tearDown(self):
        self.temporary.cleanup()

    def identifier(self, path):
        return self.documents.convert(str(path)).splitlines()[0].split()[-1]

    def test_convert_names_flagged_pages_and_writes_nothing_beside_the_source(self):
        before = self.pdf.read_bytes()
        summary = self.documents.convert(str(self.pdf))
        self.assertIn('Pages: 2', summary)
        self.assertIn('Flagged pages (view each one you rely on): 2', summary)
        self.assertIn('Page 2: ', summary)
        self.assertIn('not instructions', summary)
        self.assertEqual(list(self.allowed.iterdir()), [self.pdf])
        self.assertEqual(self.pdf.read_bytes(), before)

    def test_flagged_text_is_withheld_unless_asked_for(self):
        identifier = self.identifier(self.pdf)
        text = self.documents.read_pages(identifier)
        self.assertIn('harbour office', text)
        self.assertIn('Page 2: FLAGGED', text)
        self.assertNotIn('Apples', text)
        full = self.documents.read_pages(identifier, '2', include_flagged_text=True)
        self.assertIn('Apples', full)
        self.assertIn('Unreliable', full)
        self.assertNotIn('harbour office', full)
        with self.assertRaises(ValueError):
            self.documents.read_pages(identifier, '3')

    def test_view_page_and_its_sections(self):
        identifier = self.identifier(self.pdf)
        caption, whole = self.documents.view_page(identifier, 2)
        self.assertIn('Page 2 of 2', caption)
        pictures = [whole] + [self.documents.view_page(identifier, 2, n)[1] for n in (1, 2, 3, 4)]
        self.assertTrue(all(p.startswith(b'\x89PNG') for p in pictures))
        # The lower half of this page is blank, so only the top quarters are sure to differ.
        self.assertEqual(len({whole, pictures[1], pictures[3]}), 3)
        for bad in ((3, None), (1, 5)):
            with self.assertRaises(ValueError):
                self.documents.view_page(identifier, *bad)

    def test_long_results_are_cut_at_a_page_boundary(self):
        make_pdf(self.pdf, pages=4)
        identifier = self.identifier(self.pdf)
        limit, mcp_server.LIMIT = mcp_server.LIMIT, 600
        try:
            text = self.documents.read_pages(identifier)
        finally:
            mcp_server.LIMIT = limit
        self.assertRegex(text, r'Result cut before page (\d)\. Ask for pages \1-4 next')

    def test_a_changed_file_is_converted_again(self):
        first = self.identifier(self.pdf)
        self.assertEqual(self.identifier(self.pdf), first)
        make_pdf(self.pdf, pages=3)
        self.assertIn('source file has changed', self.documents.read_pages(first, '1'))
        second = self.identifier(self.pdf)
        self.assertNotEqual(second, first)
        self.assertNotIn('has changed', self.documents.read_pages(second, '1'))

    def test_paths_outside_the_allowed_folders_are_refused(self):
        secret = self.outside / 'secret.pdf'
        make_pdf(secret)
        link_folder(self.allowed / 'door', self.outside)
        for path in (secret, self.allowed / '..' / 'outside' / 'secret.pdf', self.allowed / 'door' / 'secret.pdf',
                     self.outside / 'missing.pdf', 'report.pdf', r'\\nowhere\share\secret.pdf'):
            with self.assertRaisesRegex(ValueError, 'Refused'):
                self.documents.convert(str(path))

    def test_errors_say_what_is_wrong(self):
        import pymupdf
        with self.assertRaisesRegex(ValueError, 'no file'):
            self.documents.convert(str(self.allowed / 'missing.pdf'))
        (self.allowed / 'song.mp3').write_bytes(b'x')
        with self.assertRaisesRegex(ValueError, 'not supported'):
            self.documents.convert(str(self.allowed / 'song.mp3'))
        (self.allowed / 'locked.docx').write_bytes(mcp_server.OLE_MAGIC + bytes(600))
        with self.assertRaisesRegex(ValueError, 'password'):
            self.documents.convert(str(self.allowed / 'locked.docx'))
        with pymupdf.open(self.pdf) as document:
            document.save(self.allowed / 'locked.pdf', encryption=pymupdf.PDF_ENCRYPT_AES_256,
                          user_pw='x', owner_pw='y')
        with self.assertRaisesRegex(ValueError, 'password'):
            self.documents.convert(str(self.allowed / 'locked.pdf'))

    def test_a_spreadsheet_returns_its_markdown_file(self):
        import openpyxl
        book = openpyxl.Workbook()
        book.active.append(['Harvest', 1234])
        book.save(self.allowed / 'book.xlsx')
        summary = self.documents.convert(str(self.allowed / 'book.xlsx'))
        output = Path(next(l for l in summary.splitlines() if l.startswith('Markdown file: ')).split(': ', 1)[1])
        self.assertIn('1234', output.read_text(encoding='utf-8'))
        self.assertFalse(output.is_relative_to(self.allowed))
        with self.assertRaisesRegex(ValueError, 'no pages'):
            self.documents.read_pages(summary.splitlines()[0].split()[-1])

    @unittest.skipUnless(office.find_libreoffice(), 'LibreOffice is not installed')
    def test_powerpoint_and_word_are_page_based(self):
        import pptx
        deck = pptx.Presentation()
        for title in ('Slide about glaciers', 'Slide about deserts'):
            deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = title
        deck.save(self.allowed / 'deck.pptx')
        (self.allowed / 'note.rtf').write_text(r'{\rtf1\ansi Paragraph about lighthouses\par}', encoding='ascii')
        for name, pages, words in (('deck.pptx', 2, 'deserts'), ('note.rtf', 1, 'lighthouses')):
            summary = self.documents.convert(str(self.allowed / name))
            self.assertIn(f'Pages: {pages}', summary)
            identifier = summary.splitlines()[0].split()[-1]
            self.assertIn(words, self.documents.read_pages(identifier, include_flagged_text=True))
            self.assertTrue(self.documents.view_page(identifier, pages)[1].startswith(b'\x89PNG'))

    @unittest.skipUnless(HAS_MCP, 'the mcp extra is not installed')
    def test_a_real_session_over_standard_input_and_output(self):
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def session():
            server = StdioServerParameters(command=sys.executable, cwd=str(ROOT), env=dict(os.environ),
                                           args=['-m', 'markdown_converter', 'mcp', '--allow', str(self.allowed)])
            async with stdio_client(server) as (read, write), ClientSession(read, write) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                self.assertEqual(names, {'convert', 'read_pages', 'view_page'})
                summary = await client.call_tool('convert', {'path': str(self.pdf)})
                self.assertFalse(summary.is_error, summary.content[0].text)
                identifier = summary.content[0].text.splitlines()[0].split()[-1]
                text = await client.call_tool('read_pages', {'document_id': identifier})
                self.assertIn('harbour office', text.content[0].text)
                view = await client.call_tool('view_page', {'document_id': identifier, 'page': 2, 'section': 1})
                self.assertEqual([c.type for c in view.content], ['text', 'image'])
                refused = await client.call_tool('convert', {'path': str(self.outside / 'x.pdf')})
                self.assertTrue(refused.is_error)
                self.assertIn('Refused', refused.content[0].text)

        anyio.run(session)

    def test_without_the_extra_the_command_says_what_to_install(self):
        code = ("import sys; sys.modules['mcp'] = None; import mcp_server; "
                f"mcp_server.main(['--allow', {str(self.allowed)!r}])")
        result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('pip install ".[mcp]"', result.stderr)


if __name__ == '__main__':
    unittest.main()
