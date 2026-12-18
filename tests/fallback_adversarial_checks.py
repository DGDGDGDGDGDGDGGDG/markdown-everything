"""Known-answer fallback text, MathML and standalone-image repairs."""
import codecs
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import convert
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin


class FallbackChecks(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[1] / 'tmp'
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_file(self, name, data):
        p = self.root / name
        p.write_bytes(data)
        before = p.read_bytes()
        out, folder, flags = convert.convert_file(p)
        if flags:
            self.assertTrue((folder / 'check.txt').is_file())
        self.assertEqual(before, p.read_bytes())
        return out.read_text(encoding='utf-8'), flags, folder

    def test_text_encoding_is_deterministic_and_warned(self):
        for name, data in [('latin.txt', 'café £ 20'.encode('cp1252')),
                           ('utf8.txt', '中文 café £ 20'.encode()),
                           ('utf16.txt', '中文 café £ 20'.encode('utf-16')),
                           ('utf32.txt', '中文 café £ 20'.encode('utf-32'))]:
            with self.subTest(name=name):
                text, flags, _ = self.run_file(name, data)
                self.assertIn('café £ 20', text)
                guessed = any('encoding guess' in f['reason'] for f in flags)
                self.assertEqual(guessed, name == 'latin.txt')
        text, flags, _ = self.run_file('ambiguous.txt', b'a\x00b\x00')
        self.assertTrue(any('null characters' in f['reason'] for f in flags))

    def test_html_declared_encoding(self):
        text, flags, _ = self.run_file('declared.html', '<meta charset="windows-1252"><p>café £ 20</p>'.encode('cp1252'))
        self.assertIn('café £ 20', text)
        self.assertFalse(any('encoding guess' in f['reason'] for f in flags))

    def test_mathml_relations_and_unknown_source_preservation(self):
        html = b'<p>Fraction <math><mfrac><mi>x</mi><mn>2</mn></mfrac></math> End.</p>'
        text, _, _ = self.run_file('fraction.html', html)
        self.assertIn(r'$\frac{x}{2}$', text)
        self.assertIn('End.', text)
        text, flags, _ = self.run_file('complex.html', b'<math><menclose notation="circle"><mi>x</mi></menclose></math>')
        self.assertIn('Unconverted MathML source:', text)
        self.assertIn('<menclose notation="circle">', text)
        self.assertTrue(any('unsupported MathML' in f['reason'] for f in flags))
        text, flags, _ = self.run_file('attributed.html', b'<math><mfrac linethickness="0"><mi>x</mi><mn>2</mn></mfrac></math>')
        self.assertIn('linethickness="0"', text)
        self.assertNotIn(r'$\frac', text)

    def test_mathml_nested_and_placeholder_collision(self):
        text, _, _ = self.run_file('nested.html', b'<p>MATHMLPLACEHOLDER0END</p><math><msup><msub><mi>x</mi><mi>i</mi></msub><mn>2</mn></msup></math>')
        self.assertIn('MATHMLPLACEHOLDER0END', text)
        self.assertIn(r'${{x}_{i}}^{2}$', text)

    def test_mathml_never_discards_uninterpretable_content(self):
        for index, (body, markers) in enumerate(((b'<mi><mglyph src="symbol.png" alt="theta"/></mi>', ('<mglyph', 'symbol.png', 'theta')),
                                      (b'<mfrac>LOST<mi>x</mi><mn>2</mn></mfrac>', ('<mfrac>', 'LOST', '<mi>x</mi>')))):
            text, flags, _ = self.run_file(f'unsupported-{index}.html', b'<math>'+body+b'</math>')
            for marker in markers:
                self.assertIn(marker, text)
            self.assertTrue(any('unsupported MathML' in f['reason'] for f in flags))
        text, _, _ = self.run_file('no-separators.html', b'<math><mfenced separators=""><mi>a</mi><mi>b</mi></mfenced></math>')
        self.assertIn('$(ab)$', text)

    def test_hidden_html_is_separate_and_script_not_document_text(self):
        text, flags, _ = self.run_file('hidden.html', b'<p>VISIBLE742</p><div hidden>HIDDEN951</div><p style="display:none!important">ALSOHIDDEN</p><script>BAD_SCRIPT</script>')
        body, _, hidden = text.partition('Hidden HTML text')
        self.assertIn('VISIBLE742', body)
        self.assertNotIn('HIDDEN951', body)
        self.assertIn('HIDDEN951', hidden)
        self.assertIn('ALSOHIDDEN', hidden)
        self.assertNotIn('BAD_SCRIPT', text)
        self.assertTrue(any('hidden HTML' in f['reason'] for f in flags))

    def test_invalid_epub_and_legacy_powerpoint_rejected(self):
        for name in ('invalid.epub', 'invalid.ppt'):
            p = self.root / name
            p.write_text('not a document', encoding='utf-8')
            q = subprocess.run([sys.executable, str(Path(convert.__file__)), str(p)],
                               capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual(q.returncode, 1)
            self.assertNotIn('Traceback', q.stdout + q.stderr)
            self.assertFalse(p.with_suffix('.md').exists())

    def test_all_raster_formats_use_ocr_with_review_reference(self):
        for ext in ('png', 'jpg', 'gif', 'tiff', 'bmp', 'webp'):
            p = self.root / ('known.' + ext)
            Image.new('RGB', (100, 100), 'white').save(p)
            with self.subTest(ext=ext), patch.object(convert, 'image_ocr', return_value='IMAGE SENTINEL742') as ocr:
                out, folder, flags = convert.convert_file(p)
                self.assertEqual(ocr.call_count, 1)
                self.assertIn('IMAGE SENTINEL742', out.read_text(encoding='utf-8'))
                self.assertTrue((folder / flags[0]['view']).exists())
                self.assertTrue(flags)
                meta = json.loads((folder / 'conversion.json').read_text())
                self.assertEqual(meta['units'], 'flags')

    def test_multi_frame_and_ocr_failure_stay_visible(self):
        p = self.root / 'multi.tiff'
        Image.new('RGB', (100, 100), 'white').save(p, save_all=True, append_images=[Image.new('RGB', (100, 100), 'black')])
        with patch.object(convert, 'image_ocr', side_effect=['FRAMEONE', RuntimeError('engine offline')]) as ocr:
            out, folder, flags = convert.convert_file(p)
        self.assertEqual(ocr.call_count, 2)
        self.assertEqual(len(flags), 2)
        self.assertIn('engine offline', flags[1]['reason'])
        self.assertTrue((folder / 'image-2.png').exists())
        self.assertIn('FRAMEONE', out.read_text(encoding='utf-8'))

    def test_image_metadata_is_retained_and_fences_cannot_close(self):
        p = self.root / 'meta.png';meta = PngImagePlugin.PngInfo();meta.add_text('Description', 'source metadata742')
        Image.new('RGB', (100, 100), 'white').save(p, pnginfo=meta)
        with patch.object(convert, 'image_ocr', return_value='```\n# literal'):
            out, _, _ = convert.convert_file(p)
        text = out.read_text(encoding='utf-8')
        self.assertIn('source metadata742', text)
        self.assertIn('````text', text)

    def test_live_local_ocr_reads_known_image(self):
        image = Image.new('RGB', (1000, 220), 'white')
        try:
            font = ImageFont.truetype('arial.ttf', 48)
        except OSError:
            font = ImageFont.load_default(size=48)
        ImageDraw.Draw(image).text((25, 60), 'IMAGE SENTINEL 742', font=font, fill='black')
        p = self.root / 'actual.png';image.save(p)
        out, _, flags = convert.convert_file(p)
        text = out.read_text(encoding='utf-8')
        for word in ('IMAGE', 'SENTINEL', '742'):
            self.assertIn(word, text)
        self.assertTrue(flags)


if __name__ == '__main__':
    unittest.main()
