"""Text-layer repairs: words broken at a line end, and a tilde-equals drawn for the congruence sign."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import structure  # noqa: E402
import textlayer  # noqa: E402


class Hyphen(unittest.TestCase):
    def test_join_across_blank_line(self):
        self.assertEqual(structure.join_hyphenated('3.2 Batch-Normalized Convolutional Net-\n\nworks\n\nBatch'),
                         '3.2 Batch-Normalized Convolutional Networks\n\nBatch')

    def test_no_join_across_blank_line_in_another_column(self):
        text = 'first column ends with cor-\n\n    second column starts relating'
        self.assertEqual(structure.join_hyphenated(text), text)

    def test_join_prefix_fragment_before_related(self):
        self.assertEqual(structure.join_hyphenated('to the cor-\nrelated sources'), 'to the correlated sources')

    def test_join_continuation_with_digits_or_capitals(self):
        self.assertEqual(structure.join_hyphenated('On Kinet-\nics700, CLIP'), 'On Kinetics700, CLIP')
        self.assertEqual(structure.join_hyphenated('Total Param-\neters=110M) and'), 'Total Parameters=110M) and')
        self.assertEqual(structure.join_hyphenated('with Ima-\ngeNet (Deng'), 'with ImageNet (Deng')

    def test_compounds_and_tables_kept(self):
        for text in ('a self-\ncontained part', 'age-\nrelated change', '| a - |\nb', 'Drell-\nYan'):
            self.assertEqual(structure.join_hyphenated(text), text)


class Congruence(unittest.TestCase):
    def test_tilde_equals_is_congruent_sign(self):
        self.assertEqual(textlayer.fix_text('time DS on HIFOO ∼= 0.74'), 'time DS on HIFOO ≅ 0.74')
        self.assertEqual(textlayer.fix_text('x ∼ y'), 'x ∼ y')


if __name__ == '__main__':
    unittest.main()
