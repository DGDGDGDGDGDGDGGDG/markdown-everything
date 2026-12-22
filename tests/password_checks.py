"""Protected PDFs: refused clearly without the password, converted like the unlocked file with it."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pymupdf  # test-only: builds the sample PDFs

import convert
import inbox
import pdf_pipeline
import pdfengine

PASSWORD = 'open-sesame-417'
NAME = 'SAMPLE_PDF_PASSWORD'


def build(path, **encryption):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 90), 'Quarterly figures for the orchard', fontsize=16)
    page.insert_text((72, 130), 'Apples sold: 4182 crates in the north field.')
    page.add_text_annot((72, 170), 'Recount the pears.')
    document.save(path, **encryption)


def locked(path, method='PDF_ENCRYPT_AES_256', password=PASSWORD):
    build(path, encryption=getattr(pymupdf, method), user_pw=password, owner_pw='owner-only-secret')


def quiet(function, *args, **kwargs):
    stream = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')  # convert.main reconfigures it
    with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
        try:
            code = function(*args, **kwargs) or 0
        except SystemExit as exc:
            code = exc.code
    stream.flush()
    return code, stream.buffer.getvalue().decode('utf-8')


class PasswordChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        build(self.folder / 'plain.pdf')

    def extracted(self, source, out, password=None):
        quiet(pdf_pipeline.extract_pdf, source, self.folder / out, password=password)
        return (self.folder / out / 'extracted.md').read_text(encoding='utf-8')

    def assert_not_saved(self, secret):
        for path in self.folder.rglob('*'):
            if path.is_file() and path.suffix != '.pdf':
                self.assertNotIn(secret.encode(), path.read_bytes(), path.name)

    def test_right_password_gives_the_unlocked_text(self):
        plain = self.extracted(self.folder / 'plain.pdf', 'plain')
        self.assertIn('4182 crates', plain)
        self.assertIn('Recount the pears.', plain)
        for method in ('PDF_ENCRYPT_RC4_128', 'PDF_ENCRYPT_AES_128', 'PDF_ENCRYPT_AES_256'):
            with self.subTest(method):
                locked(self.folder / f'{method}.pdf', method)
                self.assertEqual(self.extracted(self.folder / f'{method}.pdf', method, PASSWORD), plain)
        self.assert_not_saved(PASSWORD)

    def test_non_ascii_password(self):
        locked(self.folder / 'u.pdf', password='clé-ñandú-7')
        self.assertIn('4182 crates', self.extracted(self.folder / 'u.pdf', 'u', 'clé-ñandú-7'))

    def test_missing_and_wrong_password(self):
        locked(self.folder / 'l.pdf')
        for password, message in ((None, pdfengine.PASSWORD_NEEDED), ('nope', pdfengine.PASSWORD_WRONG)):
            with self.assertRaises(pdfengine.PasswordError) as caught:
                self.extracted(self.folder / 'l.pdf', 'out', password)
            self.assertEqual(str(caught.exception), message)

    def test_permission_restrictions_alone_convert_normally(self):
        build(self.folder / 'r.pdf', encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw='owner-only-secret',
              permissions=0)
        with pdfengine.open(self.folder / 'r.pdf') as document:
            self.assertTrue(document.restricted)
        with pdfengine.open(self.folder / 'plain.pdf') as document:
            self.assertFalse(document.restricted)
        self.assertEqual(self.extracted(self.folder / 'r.pdf', 'r'), self.extracted(self.folder / 'plain.pdf', 'p'))

    def test_commands_take_the_password_from_the_environment(self):
        locked(self.folder / 'l.pdf')
        source = str(self.folder / 'l.pdf')
        with mock.patch.dict(os.environ, {NAME: PASSWORD}):
            code, printed = quiet(convert.main, [source, '--password-env', NAME])
            self.assertEqual(code, 0, printed)
            self.assertEqual(quiet(pdf_pipeline.main, [source, str(self.folder / 'o'), '--password-env', NAME])[0], 0)
        self.assertIn('4182 crates', (self.folder / 'l.md').read_text(encoding='utf-8'))
        self.assertNotIn(PASSWORD, printed)
        self.assert_not_saved(PASSWORD)
        with mock.patch.dict(os.environ, {NAME: 'nope'}):
            for function, args in ((convert.main, [source]), (pdf_pipeline.main, [source, str(self.folder / 'w')])):
                code, printed = quiet(function, args + ['--password-env', NAME])
                self.assertEqual(code, 2, printed)
                self.assertIn(pdfengine.PASSWORD_WRONG, printed)
                self.assertNotIn('Traceback', printed)

    def test_terminal_is_asked_once(self):
        locked(self.folder / 'l.pdf')
        with mock.patch.object(sys, 'stdin') as stdin, mock.patch('getpass.getpass', return_value=PASSWORD) as ask:
            stdin.isatty.return_value = True
            code, printed = quiet(convert.main, [str(self.folder / 'l.pdf')])
        self.assertEqual(code, 0, printed)
        self.assertEqual(ask.call_count, 1)

    def test_inbox_lists_a_protected_file_and_does_not_retry_it(self):
        box = self.folder / 'box'
        box.mkdir()
        locked(box / 'l.pdf')
        retries = {}
        with mock.patch('getpass.getpass') as ask:
            quiet(inbox.scan, box, retries=retries)
            code, printed = quiet(inbox.scan, box, retries=retries)
        ask.assert_not_called()
        self.assertNotIn('Converting', printed)
        self.assertIn('password protected', (box / inbox.LIST).read_text(encoding='utf-8'))
        self.assertEqual(sorted(p.name for p in box.iterdir() if p.is_dir()), [])


if __name__ == '__main__':
    unittest.main()
