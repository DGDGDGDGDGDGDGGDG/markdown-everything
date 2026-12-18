"""Literal preservation and invalid output-metadata regression checks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import merge
import conversion_metadata as metadata


class SurfaceChecks(unittest.TestCase):
    def test_literal_blocks_and_escape_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            p = base / 'a.md'
            merger = merge.Merger([], base / 'out' / 'all.md', base / 'assets')
            for text in ['    - [x](a.txt)', '\t[x](a.txt)', '<pre>\n[x](a.txt)\n</pre>',
                         '<script>\n"[x](a.txt)"\n</script>', '<!--\n[x](a.txt)\n-->',
                         r'\[x](a.txt)', '```\n[x](a.txt)\n```']:
                with self.subTest(text=text):
                    p.write_text(text, encoding='utf-8')
                    self.assertEqual(merger.render(merge.Document(p, 1)), text)
            for text in ['- item\n    - [x](a.txt)', r'\\[x](a.txt)', '[x](a.txt)']:
                with self.subTest(text=text):
                    p.write_text(text, encoding='utf-8')
                    self.assertIn('../a.txt', merger.render(merge.Document(p, 1)))

    def test_invalid_metadata_and_page_output_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for data in [[], None, 1, {}, {'format': 1, 'units': 'flags', 'markdown': []}]:
                (base / 'conversion.json').write_text(json.dumps(data))
                with self.subTest(data=data), self.assertRaises(metadata.MetadataError):
                    metadata.read_metadata(base)
                r = subprocess.run([sys.executable, str(ROOT / 'vlm.py'), str(base)], capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn('Traceback', r.stdout + r.stderr)
            for report, pages in [([], []), ({'pages': [{}]}, [{}]), ({'pages': []}, {}),
                                  ({'pages': [{'page': 1, 'reasons': []}]}, [{'markdown': None}])]:
                (base / 'report.json').write_text(json.dumps(report))
                (base / 'pages.json').write_text(json.dumps(pages))
                r = subprocess.run([sys.executable, str(ROOT / 'pages.py'), str(base)], capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn('Traceback', r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
