"""LibreOffice is found off Windows, and JSON lists of objects become Markdown tables."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import convert  # noqa: E402
import office  # noqa: E402

ROWS = {'title': 'Report', 'rows': [{'Region': 'North', 'Q1': 120, 'Q2': '135'},
                                    {'Region': 'South', 'Q1': 98, 'Q2': '102', 'Note': 'a|b'}]}


class FindLibreOffice(unittest.TestCase):
    def test_found_on_the_search_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'soffice'
            exe.write_text('')
            with patch('shutil.which', lambda name: str(exe) if name == 'soffice' else None), \
                    patch.object(Path, 'exists', lambda self: self == exe):
                self.assertEqual(office.find_libreoffice(), exe)

    def test_libreoffice_name_is_tried_too(self):
        with patch('shutil.which', lambda name: '/opt/x/libreoffice' if name == 'libreoffice' else None), \
                patch.object(Path, 'exists', lambda self: False):
            self.assertEqual(office.find_libreoffice(), Path('/opt/x/libreoffice'))

    def test_none_when_absent(self):
        with patch('shutil.which', lambda name: None), patch.object(Path, 'exists', lambda self: False):
            self.assertIsNone(office.find_libreoffice())


class JsonTables(unittest.TestCase):
    def convert(self, value):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'data.json'
            source.write_text(value if isinstance(value, str) else json.dumps(value), encoding='utf-8')
            md, folder, _ = convert.convert_file(source)
            return Path(md).read_text(encoding='utf-8')

    def test_list_of_objects_is_a_table(self):
        text = self.convert(ROWS)
        self.assertIn('| Region | Q1 | Q2 | Note |', text)
        self.assertIn('| North | 120 | 135 |  |', text)
        self.assertIn(r'| South | 98 | 102 | a\|b |', text)
        self.assertIn('"title": "Report"', text)  # the source stays in the output

    def test_top_level_list(self):
        self.assertIn('| a | b |\n| --- | --- |\n| 1 | 2 |', self.convert([{'a': 1, 'b': 2}, {'a': 3, 'b': 4}]))

    def test_other_json_is_left_as_before(self):
        text = self.convert({'name': 'x', 'items': [1, 2, 3], 'one': [{'a': 1}]})
        self.assertNotIn('| --- |', text)

    def test_invalid_json_does_not_fail(self):
        self.assertIn('not json', self.convert('{not json'))


if __name__ == '__main__':
    unittest.main()
