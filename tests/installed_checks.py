"""Check installed wheel entrypoints without importing the checkout's modules."""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import pymupdf
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(add_help=False)
parser.add_argument('--cli', type=Path)
options, remaining = parser.parse_known_args()
CLI = str(options.cli.resolve()) if options.cli else shutil.which('markdown-converter')
sys.argv = [sys.argv[0], *remaining]


class InstalledChecks(unittest.TestCase):
    def run_command(self, command, folder):
        result = subprocess.run(command, cwd=folder, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + '\n' + result.stderr)
        return result.stdout

    def console(self, folder, *args):
        self.assertTrue(CLI, 'markdown-converter is not on PATH; install the wheel or pass --cli')
        return self.run_command([CLI, *map(str, args)], folder)

    def test_imports_use_installed_modules(self):
        for name in ['markdown_converter', 'convert', 'pdf_pipeline', 'parallel', 'pages', 'office', 'docx_reader', 'pptx_reader', 'inbox',
                     'sheets', 'xlsx_reader', 'structure', 'decorations', 'vlm', 'ollama_signin', 'merge', 'conversion_metadata', 'ocr_guard']:
            with self.subTest(module=name):
                module = importlib.import_module(name)
                source = ROOT / (name + '.py') if name != 'markdown_converter' else ROOT / name / '__init__.py'
                self.assertNotEqual(Path(module.__file__).resolve(), source.resolve(),
                                    f'{name} was imported from the checkout rather than the installed wheel')

    def test_console_and_isolated_module_help(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIn('markdown-converter', self.console(directory, '--version'))
            self.assertIn('COMMAND', self.console(directory, '--help'))
            output = self.run_command([sys.executable, '-I', '-m', 'markdown_converter', '--version'], directory)
            self.assertIn('markdown-converter', output)

    def test_pdf_and_csv_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / 'example.pdf'
            with pymupdf.open() as document:
                document.new_page().insert_text((72, 72), 'Known installed package PDF content.')
                document.save(source)
            before = hashlib.sha256(source.read_bytes()).digest()
            self.console(folder, 'pdf', source, folder / 'pdf-output')
            shown = self.console(folder, 'pages', folder / 'pdf-output', '1')
            self.assertIn('Known installed package PDF content.', shown)
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), before)
            (folder / 'sample.csv').write_text('name,value\nSAMPLE42,7\n', encoding='utf-8')
            self.console(folder, 'convert', folder / 'sample.csv')
            self.assertIn('SAMPLE42', (folder / 'sample.md').read_text(encoding='utf-8'))

    def test_office_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            deck = Presentation()
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            slide.shapes.title.text = 'Known installed slide title'
            slide.placeholders[1].text = 'The body must survive conversion.'
            deck.save(folder / 'sample.pptx')
            self.console(folder, 'office', folder / 'sample.pptx', folder / 'office-output')
            records = json.loads((folder / 'office-output/pages.json').read_text(encoding='utf-8'))
            self.assertIn('Known installed slide title', records[0]['text'])
            self.assertIn('The body must survive conversion.', records[0]['text'])
            self.assertTrue((folder / 'office-output/sample.pdf').is_file())

    def test_review_listing_and_merge(self):
        """review without --vlm only lists tasks; merge writes a new combined file."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / 'example.pdf'
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((72, 72), 'Installed review check.')
                page.draw_rect((100, 200, 300, 300))
                document.save(source)
            self.console(folder, 'pdf', source, folder / 'out')
            self.assertTrue((folder / 'out/conversion.json').is_file())
            listed = self.console(folder, 'review', folder / 'out')
            self.assertIn('Nothing is sent without --vlm', listed)
            self.assertFalse((folder / 'out/vlm-review.json').exists())
            (folder / 'b.md').write_text('# Second\n', encoding='utf-8')
            self.console(folder, 'merge', folder / 'out/extracted.md', folder / 'b.md', '--output', folder / 'all.md')
            merged = (folder / 'all.md').read_text(encoding='utf-8')
            self.assertLess(merged.index('Installed review check.'), merged.index('# Second'))


if __name__ == '__main__':
    unittest.main()
