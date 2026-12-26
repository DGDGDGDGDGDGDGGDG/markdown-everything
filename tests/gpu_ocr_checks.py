"""Graphics card OCR is off unless asked for, picks the separate card and falls back to the processor.

Stand-ins replace the OCR library and the card list, so nothing is read and no card is needed."""
import contextlib
import io
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy  # noqa: E402
import ocr_guard  # noqa: E402

CARDS = [(0, 'Built-in', 512), (1, 'Separate', 8192)]
DML = 'EngineConfig.onnxruntime.use_dml'


class Library:
    """Records how it was built; on a card it fails when `broken`."""
    broken = False

    def __init__(self, params=None):
        self.params = params or {}

    def __call__(self, picture, **options):
        if self.broken and self.params.get(DML):
            raise RuntimeError('device removed')
        return types.SimpleNamespace(txts=['card' if self.params.get(DML) else 'processor'], scores=[1.0])


class CardList(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'win32', 'the card list comes from Windows')
    def test_windows_lists_its_cards(self):
        for number, name, memory in ocr_guard.graphics_cards():
            self.assertTrue(name and number >= 0 and memory >= 0)


class GraphicsCard(unittest.TestCase):
    def setUp(self):
        ocr_guard.use_gpu(False)
        self.addCleanup(ocr_guard.use_gpu, False)
        providers = ['DmlExecutionProvider', 'CPUExecutionProvider']
        self.runtime = types.SimpleNamespace(get_available_providers=lambda: providers)
        for patcher in (patch.dict(sys.modules, {'onnxruntime': self.runtime}),
                        patch.dict(os.environ, {'MARKDOWN_OCR_GPU': '', 'MARKDOWN_OCR_GPU_CARD': ''}),
                        patch.object(sys, 'platform', 'win32'),
                        patch.object(ocr_guard, 'graphics_cards', lambda: CARDS)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def build(self):
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            engine = ocr_guard.build(Library)
        return engine, said.getvalue()

    def read(self, engine):
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            text = engine.line(numpy.zeros((40, 80, 3), dtype=numpy.uint8))[0]
        return text, said.getvalue()

    def test_off_unless_asked(self):
        engine, said = self.build()
        self.assertEqual((engine.engine.params, said), ({}, ''))

    def test_asked_uses_the_card_with_most_memory_and_says_so_once(self):
        ocr_guard.use_gpu()
        engine, said = self.build()
        self.assertEqual(engine.engine.params['EngineConfig.onnxruntime.dml_ep_cfg'], {'device_id': 1})
        self.assertIn('Separate', said)
        self.assertEqual(self.build()[1], '')
        self.assertEqual(self.read(engine), ('card', ''))

    def test_only_the_card_reads_more_lines_at_once(self):
        self.assertNotIn('Rec.rec_batch_num', self.build()[0].engine.params)
        ocr_guard.use_gpu()
        params = self.build()[0].engine.params
        self.assertEqual((params['Rec.rec_batch_num'], params['Cls.cls_batch_num']), (16, 16))

    def test_environment_turns_it_on_and_chooses_a_card(self):
        os.environ.update(MARKDOWN_OCR_GPU='1', MARKDOWN_OCR_GPU_CARD='0')
        engine, said = self.build()
        self.assertEqual(engine.engine.params['EngineConfig.onnxruntime.dml_ep_cfg'], {'device_id': 0})
        self.assertIn('Built-in', said)

    def test_unusable_card_stays_on_the_processor(self):
        for name, change in (('a card that is not there', patch.dict(os.environ, {'MARKDOWN_OCR_GPU_CARD': '7'})),
                             ('no card', patch.object(ocr_guard, 'graphics_cards', lambda: [])),
                             ('no DirectML', patch.object(self.runtime, 'get_available_providers', lambda: [])),
                             ('not Windows', patch.object(sys, 'platform', 'linux'))):
            with self.subTest(name), change:
                ocr_guard.use_gpu()
                engine, said = self.build()
                self.assertEqual(engine.engine.params, {})
                self.assertIn('Using the processor', said)

    def test_card_failing_while_reading_moves_to_the_processor(self):
        ocr_guard.use_gpu()
        engine, _ = self.build()
        with patch.object(Library, 'broken', True):
            text, said = self.read(engine)
        self.assertEqual(text, 'processor')
        self.assertIn('failed', said)
        self.assertEqual(self.build()[0].engine.params, {})

    def test_runtime_moving_a_model_to_the_processor_is_said(self):
        ocr_guard.use_gpu()
        engine, _ = self.build()
        session = types.SimpleNamespace(get_providers=lambda: ['CPUExecutionProvider'])
        engine.engine.text_rec = types.SimpleNamespace(session=types.SimpleNamespace(session=session))
        self.assertIn('failed', self.read(engine)[1])


class LibrarySettings(unittest.TestCase):
    @unittest.skipUnless(ocr_guard.installed(), 'needs the OCR library')
    def test_card_settings_reach_onnxruntime_as_a_plain_dict(self):
        from omegaconf import OmegaConf
        from rapidocr.inference_engine.onnxruntime.provider_config import ProviderConfig
        ocr_guard.plain_card_settings()
        config = types.SimpleNamespace(cfg=OmegaConf.create({'dml_ep_cfg': {'device_id': 1}}))
        settings = ProviderConfig.dml_ep_cfg(config)
        self.assertEqual((type(settings), settings), (dict, {'device_id': 1}))


if __name__ == '__main__':
    unittest.main()
