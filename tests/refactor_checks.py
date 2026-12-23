"""Callable extraction, CLI equivalence and metadata dependency boundaries."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pymupdf
import conversion_metadata
import convert
import office
import pdf_pipeline
import vlm


class RefactorChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.source = self.folder / 'sample.pdf'
        with pymupdf.open() as doc:
            for number in range(2):
                page = doc.new_page()
                page.insert_textbox((72, 72, 500, 250),
                    'This is ordinary extractable document text with enough words to avoid '
                    'scan detection. The second sentence preserves the original content and order. '
                    f'This is document page {number + 1}.')
                if number:
                    page.draw_rect((72, 300, 300, 400))
            doc.save(self.source)

    def test_callable_matches_cli_files_and_repeated_calls(self):
        direct, cli = self.folder / 'direct', self.folder / 'cli'
        with contextlib.redirect_stdout(io.StringIO()):
            records = pdf_pipeline.extract_pdf(str(self.source), str(direct))
            self.assertEqual(pdf_pipeline.main([str(self.source), str(cli)]), 0)
        self.assertEqual(records, json.loads((direct / 'pages.json').read_text(encoding='utf-8')))
        names = {p.name for p in direct.iterdir()}
        self.assertEqual(names, {p.name for p in cli.iterdir()})
        for name in names:
            if name == 'conversion.json':
                a, b = [json.loads((out / name).read_text(encoding='utf-8')) for out in (direct, cli)]
                a.pop('created'); b.pop('created')
                self.assertEqual(a, b)
            else:
                self.assertEqual((direct / name).read_bytes(), (cli / name).read_bytes(), name)

    def test_supplied_relative_source_path_is_preserved_in_report(self):
        source = os.path.relpath(self.source)
        out = self.folder / 'relative'
        with contextlib.redirect_stdout(io.StringIO()):
            pdf_pipeline.extract_pdf(source, out)
        report = json.loads((out / 'report.json').read_text(encoding='utf-8'))
        meta = conversion_metadata.read_metadata(out)
        self.assertEqual(report['source'], source)
        self.assertEqual(meta['source']['path'], str(self.source.resolve()))

    def test_unknown_decoration_callable_error_and_cli_status(self):
        with self.assertRaisesRegex(ValueError, 'unknown decoration ID'):
            pdf_pipeline.extract_pdf(self.source, self.folder / 'bad', ignore_decoration=['unknown'])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stopped:
            pdf_pipeline.main([str(self.source), str(self.folder / 'cli-bad'), '--ignore-decoration', 'unknown'])
        self.assertEqual(stopped.exception.code, 2)

    def test_convert_calls_extractor_and_preserves_failure_cleanup(self):
        with patch.object(pdf_pipeline, 'extract_pdf', wraps=pdf_pipeline.extract_pdf) as extract:
            with contextlib.redirect_stdout(io.StringIO()):
                text, folder, flags = convert.convert_pdf(self.source)
            extract.assert_called_once_with(self.source, folder, ocr_pages=(), password=None, jobs=1)
            self.assertIn('document page 1', ' '.join(text.split()))
            self.assertTrue(flags)
        broken = self.folder / 'broken.pdf'
        broken.write_bytes(b'not a PDF')
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, 'PDF workflow failed'):
            convert.convert_pdf(broken)
        self.assertFalse((self.folder / 'broken - PDF check').exists())

    def test_word_pages_calls_extractor_and_keeps_comments(self):
        source = self.folder / 'word.docx'
        with zipfile.ZipFile(source, 'w') as archive:
            archive.writestr('word/comments.xml',
                '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:comment><w:p><w:r><w:t>Keep this comment</w:t></w:r></w:p></w:comment></w:comments>')
        out = self.folder / 'word-output'
        out.mkdir()
        (out / 'word.pdf').write_bytes(self.source.read_bytes())
        with patch.object(office, 'convert', return_value=('', [{'reason': 'review'}])), \
             patch.object(pdf_pipeline, 'extract_pdf', wraps=pdf_pipeline.extract_pdf) as extract, \
             patch.object(office.subprocess, 'run', side_effect=AssertionError('unexpected subprocess')), \
             contextlib.redirect_stdout(io.StringIO()):
            records = office.pages(source, out)
        extract.assert_called_once_with(out / 'word.pdf', out)
        self.assertIn('comment: Keep this comment', records[0]['notes'])
        self.assertIn('[comment: Keep this comment]', (out / 'extracted.md').read_text(encoding='utf-8'))

    def test_metadata_compatibility_and_no_review_dependency(self):
        self.assertIs(vlm.write_metadata, conversion_metadata.write_metadata)
        self.assertIs(vlm.read_metadata, conversion_metadata.read_metadata)
        self.assertIs(vlm.ReviewError, conversion_metadata.MetadataError)
        # An ordinary extraction must work even when importing the review module is forbidden.
        code = ('import sys; sys.path.insert(0, sys.argv[1]); sys.modules["vlm"] = None; '
                'import conversion_metadata, pdf_pipeline, office, convert; '
                'pdf_pipeline.extract_pdf(sys.argv[2], sys.argv[3])')
        result = subprocess.run([sys.executable, '-c', code, str(ROOT), str(self.source),
                                 str(self.folder / 'independent')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.assertRaises(conversion_metadata.MetadataError):
            conversion_metadata.read_metadata(self.folder)


if __name__ == '__main__':
    unittest.main()
