"""CLI dispatch and wheel layout checks; no conversion dependencies required.

Run: python tests/package_checks.py [path/to/package.whl]
"""
import contextlib
import importlib
import io
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from markdown_converter import cli

WHEEL = Path(sys.argv.pop()) if len(sys.argv) > 1 and sys.argv[-1].endswith('.whl') else None


class PackageChecks(unittest.TestCase):
    def test_dispatch_preserves_arguments(self):
        before = sys.argv[:]
        for command, (module_name, _) in cli.COMMANDS.items():
            captured = []
            module = types.SimpleNamespace(main=lambda args: captured.append(args) or 17)
            with patch.object(cli.importlib, 'import_module', return_value=module) as load:
                self.assertEqual(cli.main([command, 'file with spaces', '--watch']), 17)
            load.assert_called_once_with(module_name)
            self.assertEqual(captured, [['file with spaces', '--watch']])
        self.assertEqual(sys.argv, before)

    def test_help_does_not_load_conversion_dependencies(self):
        with patch.object(cli.importlib, 'import_module') as load, contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as stopped:
                cli.main(['--help'])
            self.assertEqual(stopped.exception.code, 0)
            self.assertIn('office', output.getvalue())
            load.assert_not_called()

    def test_invalid_command_fails(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stopped:
            cli.main(['unknown'])
        self.assertEqual(stopped.exception.code, 2)

    @unittest.skipUnless(WHEEL, 'pass a wheel path to check the built distribution')
    def test_wheel_contains_subprocess_scripts_and_entrypoint(self):
        with zipfile.ZipFile(WHEEL) as wheel:
            names = wheel.namelist()
            for module in ['convert', 'pdf_pipeline', 'pages', 'office', 'docx_reader', 'pptx_reader', 'inbox', 'sheets', 'xlsx_reader', 'structure', 'decorations', 'vlm', 'ollama_signin', 'merge', 'conversion_metadata', 'cross_check', 'ocr_guard', 'ocr_prepare', 'legacy_office', 'pdfengine', 'pdftext', 'pdfgeometry', 'parallel', 'code_listing', 'first_reading']:
                self.assertIn(module + '.py', names)
                self.assertEqual(wheel.read(module + '.py'), (ROOT / (module + '.py')).read_bytes())
            self.assertIn('markdown_converter/__main__.py', names)
            entry = next(n for n in names if n.endswith('.dist-info/entry_points.txt'))
            self.assertIn('markdown-converter = markdown_converter.cli:main', wheel.read(entry).decode())


if __name__ == '__main__':
    unittest.main()
