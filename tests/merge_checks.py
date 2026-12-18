"""Markdown merge checks: order, headings, assets, links, anchors, missing files and refusals.

Run: python tests/merge_checks.py
"""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import merge


class Output(io.StringIO):
    def reconfigure(self, **kwargs):
        pass


def run(*args):
    output = Output()
    with contextlib.redirect_stdout(output):
        code = merge.main([str(a) for a in args])
    return code, output.getvalue()


class MergeChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.a = self.base / 'first' / 'a.md'
        self.b = self.base / 'second' / 'b.md'
        self.a.parent.mkdir()
        self.b.parent.mkdir()
        (self.a.parent / 'figure.png').write_bytes(b'first image')
        (self.b.parent / 'figure.png').write_bytes(b'second image')
        (self.a.parent / 'notes.pdf').write_bytes(b'%PDF')
        self.a.write_text(
            '# Intro\n\nSee [later](#details), [the notes](notes.pdf#page=2), [web](https://example.com/x#y) '
            'and [other file](../second/b.md#summary).\n\n![Figure](figure.png "A title")\n\n'
            'Again ![same](./figure.png) and [ref link][Ref] and [Ref].\n\n## Details\n\nFootnote here[^1].\n\n'
            '[^1]: First note.\n[ref]: notes.pdf "Notes"\n\n```\n[not a link](figure.png) #not-anchor\n```\n\n'
            'Inline `[code](figure.png)` stays.\n\n<a id="custom"></a><img src="figure.png">\n',
            encoding='utf-8')
        self.b.write_text(
            '# Intro\n\n## Summary\n\nWarning: unresolved content remains.\n\n![Figure](figure.png)\n'
            '![gone](missing.png)\n![gone again](missing.png)\n\nNote[^1].\n\n[^1]: Second note.\n[ref]: https://example.org\n\n'
            'Back to [first](#intro) and [custom](#custom).\n', encoding='utf-8')
        self.out_dir = self.base / 'merged'
        self.out_dir.mkdir()
        self.output = self.out_dir / 'all.md'

    def tearDown(self):
        self.temporary.cleanup()

    def merged(self):
        return self.output.read_text(encoding='utf-8')

    def test_order_headings_and_content_preserved(self):
        code, output = run(self.b, self.a, '--output', self.output, '--title', 'Course pack')
        self.assertEqual(code, 0, output)
        text = self.merged()
        self.assertTrue(text.startswith('# Course pack\n'))
        self.assertLess(text.index('# Source 1: b.md'), text.index('# Source 2: a.md'))
        self.assertIn('Warning: unresolved content remains.', text)
        self.assertIn('<!-- merged-source 1: ../second/b.md -->', text)
        code, _ = run(self.a, self.b, '--output', self.out_dir / 'plain.md', '--no-source-headings')
        plain = (self.out_dir / 'plain.md').read_text(encoding='utf-8')
        self.assertNotIn('# Source', plain)
        self.assertIn('<!-- merged-source 1: ../first/a.md -->', plain)

    def test_assets_copied_without_collisions(self):
        code, output = run(self.a, self.b, '--output', self.output)
        self.assertEqual(code, 0)
        assets = self.out_dir / 'all_assets'
        self.assertEqual((assets / 'figure.png').read_bytes(), b'first image')
        self.assertEqual((assets / 'figure-2.png').read_bytes(), b'second image')
        self.assertEqual(sorted(p.name for p in assets.iterdir()), ['figure-2.png', 'figure.png'])
        text = self.merged()
        self.assertIn('![Figure](all_assets/figure.png "A title")', text)
        self.assertIn('![same](all_assets/figure.png)', text)  # one copy for the same file
        self.assertIn('<img src="all_assets/figure.png">', text)
        self.assertIn('![Figure](all_assets/figure-2.png)', text)

    def test_links_rebased_and_external_kept(self):
        run(self.a, self.b, '--output', self.output)
        text = self.merged()
        self.assertIn('[the notes](../first/notes.pdf#page=2)', text)
        self.assertIn('[web](https://example.com/x#y)', text)
        self.assertIn('[d2-ref]: https://example.org', text)
        self.assertIn('[d1-ref]: ../first/notes.pdf "Notes"', text)
        self.assertIn('[other file](#d2-summary)', text)  # links between merged inputs stay inside

    def test_anchors_references_and_footnotes_namespaced(self):
        run(self.a, self.b, '--output', self.output)
        text = self.merged()
        self.assertIn('<a id="d1-intro"></a>\n# Intro', text)
        self.assertIn('<a id="d2-intro"></a>\n# Intro', text)
        self.assertIn('[later](#d1-details)', text)
        self.assertIn('[first](#d2-intro)', text)  # b's own heading, not a's
        self.assertIn('[custom](#d2-custom)', text)  # unknown in b: namespaced, never captured by a
        self.assertIn('<a id="d1-custom"></a>', text)
        self.assertIn('[ref link][d1-ref]', text)
        self.assertIn('[Ref][d1-ref]', text)
        self.assertIn('here[^d1-1]', text)
        self.assertIn('[^d1-1]: First note.', text)
        self.assertIn('[^d2-1]: Second note.', text)
        self.assertIn('```\n[not a link](figure.png) #not-anchor\n```', text)
        self.assertIn('`[code](figure.png)`', text)

    def test_missing_files_reported(self):
        code, output = run(self.a, self.b, '--output', self.output)
        self.assertEqual(code, 0)
        self.assertIn('Missing linked files (1 distinct, 2 links)', output)
        self.assertIn('[2 links]', output)
        self.assertIn('missing.png', output)
        self.assertIn('![gone](../second/missing.png)', self.merged())

    def test_refuses_overwrite_and_inputs(self):
        self.output.write_text('keep', encoding='utf-8')
        code, output = run(self.a, self.b, '--output', self.output)
        self.assertEqual(code, 2)
        self.assertIn('already exists', output)
        self.assertEqual(self.output.read_text(encoding='utf-8'), 'keep')
        code, output = run(self.a, self.b, '--output', self.b)
        self.assertEqual(code, 2)
        self.assertIn('is one of the inputs', output)
        self.assertIn('Summary', self.b.read_text(encoding='utf-8'))
        code, output = run(self.a, self.base / 'nope.md', '--output', self.out_dir / 'x.md')
        self.assertEqual(code, 2)
        self.assertIn('input not found', output)
        self.assertFalse((self.out_dir / 'x.md').exists())
        self.assertFalse((self.out_dir / 'x_assets').exists())

    def test_merging_before_and_after_vlm_and_mixed(self):
        """An enriched file merges like any other; its labels and unresolved notes survive unchanged."""
        folder = self.base / 'doc - PDF check'
        folder.mkdir()
        (folder / 'extracted.md').write_text('## Page 1\n\nText.\n', encoding='utf-8')
        (folder / 'enriched.md').write_text(
            '> Enriched copy. VLM review status: incomplete.\n\n## Page 1\n\nText.\n\n'
            '<!-- vlm-review task="page-1" status="succeeded" -->\n'
            '> **[VLM addition: model-processed by qwen3.5:4b, not human-verified. Source: Page 1]**\n\n'
            'A chart.\n\n> Unresolved: axis units\n> **[End of VLM review note for Page 1]**\n<!-- /vlm-review -->\n',
            encoding='utf-8')
        code, _ = run(folder / 'extracted.md', self.a, '--output', self.out_dir / 'before.md')
        self.assertEqual(code, 0)
        code, _ = run(folder / 'enriched.md', self.a, '--output', self.out_dir / 'after.md')
        self.assertEqual(code, 0)
        code, _ = run(folder / 'enriched.md', folder / 'extracted.md', '--output', self.out_dir / 'mixed.md')
        self.assertEqual(code, 0)
        before = (self.out_dir / 'before.md').read_text(encoding='utf-8')
        after = (self.out_dir / 'after.md').read_text(encoding='utf-8')
        mixed = (self.out_dir / 'mixed.md').read_text(encoding='utf-8')
        self.assertNotIn('VLM addition', before)
        self.assertIn('not human-verified. Source: Page 1]**', after)
        self.assertIn('> Unresolved: axis units', after)
        self.assertLess(mixed.index('Source 1: enriched.md'), mixed.index('Source 2: extracted.md'))
        self.assertEqual(mixed.count('<a id="d1-page-1"></a>'), 1)
        self.assertEqual(mixed.count('<a id="d2-page-1"></a>'), 1)

    def test_needs_two_inputs(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run(self.a, '--output', self.output)


if __name__ == '__main__':
    unittest.main(verbosity=2)
