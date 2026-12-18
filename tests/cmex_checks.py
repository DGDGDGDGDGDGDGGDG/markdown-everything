"""TeX extension-font codes ((cid:88) and similar) are written as the symbols they stand for."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import structure  # noqa: E402


class FakePage:
    def __init__(self, fonts):
        self.fonts = fonts

    def get_fonts(self):
        return [(0, 'ext', 'Type1', name, 'F1') for name in self.fonts]


class CmexChecks(unittest.TestCase):
    def test_codes_become_symbols_on_pages_with_the_extension_font(self):
        page = FakePage(['ABCDEF+CMEX10'])
        text = '(cid:88) x (cid:89) y (cid:18) 1 (cid:19)n (cid:80)n (cid:999)'
        self.assertEqual(structure.repair_cmex_codes(page, text), '∑ x ∏ y ( 1 )n ∑n (cid:999)')

    def test_other_pages_are_left_alone(self):
        page = FakePage(['ABCDEF+CMR10'])
        self.assertEqual(structure.repair_cmex_codes(page, '(cid:88)'), '(cid:88)')


if __name__ == '__main__':
    unittest.main()
