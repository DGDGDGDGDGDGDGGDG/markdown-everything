"""Opt-in VLM review checks against a fake Ollama service; no real model or server is used.

Run: python tests/vlm_checks.py
"""
import os
os.environ['MARKDOWN_OCR_MEDIUM'] = '0'  # these tests use fake engines
import base64
import contextlib
import http.server
import io
import json
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pymupdf
from PIL import Image, ImageDraw

import ollama_signin
import pdf_pipeline
import vlm

WORDS = ('These ordinary document words are all extractable and carry the body content of this page. '
         'This paragraph contains enough words to avoid treating it as a scan or short visual page.')


class FakeOllama:
    """A minimal /api/version, /api/show and /api/chat service with scripted answers."""

    def __init__(self):
        self.requests = []
        self.capabilities = ['completion', 'vision']
        self.models = {'qwen3.5:4b', 'other:1b'}
        self.answer = lambda payload: {'content': 'Chart: sales rise from 1 to 3.', 'unresolved': ['exact axis units']}
        self.delay = 0
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                fake.requests.append(('GET', self.path, None))
                self.reply(200, {'version': '0.0-fake'})

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                fake.requests.append(('POST', self.path, payload))
                if self.path == '/api/show':
                    if payload['model'] not in fake.models:
                        return self.reply(404, {'error': f"model '{payload['model']}' not found"})
                    return self.reply(200, {'capabilities': fake.capabilities})
                if fake.delay:
                    time.sleep(fake.delay)
                answer = fake.answer(payload)
                content = answer if isinstance(answer, str) else json.dumps(answer)
                try:
                    self.reply(200, {'message': {'content': content}, 'done': True})
                except OSError:
                    pass

        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def chats(self):
        return [payload for method, path, payload in self.requests if path == '/api/chat']

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def picture():
    image = Image.new('RGB', (300, 200), 'white')
    ImageDraw.Draw(image).rectangle((20, 20, 280, 180), outline='black', width=4)
    data = io.BytesIO()
    image.save(data, format='PNG')
    return data.getvalue()


def make_pdf(path):
    """Page 1 plain text (unflagged); page 2 text plus a picture; page 3 a vector diagram."""
    with pymupdf.open() as document:
        page = document.new_page(width=600, height=800)
        page.insert_textbox((60, 80, 540, 300), WORDS)
        page = document.new_page(width=600, height=800)
        page.insert_textbox((60, 80, 540, 300), WORDS)
        page.insert_image((150, 350, 450, 550), stream=picture())
        page = document.new_page(width=600, height=800)
        page.insert_textbox((60, 80, 540, 300), WORDS)
        page.draw_rect((100, 400, 250, 480))
        page.draw_rect((350, 400, 500, 480))
        page.draw_line((250, 440), (350, 440))
        document.save(path)


class Output(io.StringIO):
    def reconfigure(self, **kwargs):
        pass


def quiet(function, *args):
    output = Output()
    with contextlib.redirect_stdout(output):
        code = function(*args)
    return code, output.getvalue()


class NoOCR:
    def __call__(self, *args, **kwargs):
        return [], None


class VLMChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temporary.name)
        cls.pdf = cls.base / 'sample.pdf'
        make_pdf(cls.pdf)
        cls.fake = FakeOllama()
        # A clean conversion made once without --vlm, copied for each test.
        cls.clean = cls.base / 'clean'
        with patch.dict(sys.modules, {'rapidocr': types.SimpleNamespace(RapidOCR=NoOCR)}):
            code, cls.clean_output = quiet(pdf_pipeline.main, [str(cls.pdf), str(cls.clean)])
        assert code == 0, cls.clean_output

    @classmethod
    def tearDownClass(cls):
        cls.fake.close()
        cls.temporary.cleanup()

    def setUp(self):
        import shutil
        self.fake.requests.clear()
        self.fake.answer = lambda payload: {'content': 'Chart: sales rise from 1 to 3.', 'unresolved': ['exact axis units']}
        self.fake.capabilities = ['completion', 'vision']
        self.fake.delay = 0
        self.folder = Path(tempfile.mkdtemp(dir=self.base))
        shutil.copytree(self.clean, self.folder, dirs_exist_ok=True)

    def review(self, *extra, folder=None):
        return quiet(vlm.main, [str(folder or self.folder), '--vlm', '--ollama-url', self.fake.url, *extra])

    def results(self):
        return json.loads((self.folder / vlm.RESULTS).read_text(encoding='utf-8'))

    def test_disabled_by_default_and_metadata_recorded(self):
        self.assertEqual(self.fake.requests, [])
        files = {p.name for p in self.clean.iterdir()}
        self.assertNotIn(vlm.ENRICHED, files)
        self.assertNotIn(vlm.RESULTS, files)
        self.assertNotIn(vlm.INPUTS, files)
        meta = json.loads((self.clean / vlm.METADATA).read_text(encoding='utf-8'))
        self.assertEqual((meta['units'], meta['markdown'], meta['source']['type']), ('pages', 'extracted.md', 'pdf'))
        self.assertEqual(len(meta['source']['sha256']), 64)
        # Listing tasks without --vlm sends nothing.
        code, output = quiet(vlm.main, [str(self.folder), '--ollama-url', self.fake.url])
        self.assertEqual(code, 0)
        self.assertIn('Nothing is sent without --vlm', output)
        self.assertEqual(self.fake.requests, [])

    def test_requested_page_is_sent_whole_and_stays_on_the_next_run(self):
        code, output = self.review('--vlm-pages', '1')
        self.assertEqual(code, 0, output)
        sent = [p['messages'][1]['content'] for p in self.fake.chats()]
        self.assertEqual(len(sent), 3)
        self.assertIn('Location: Page 1', sent[0])
        self.assertIn(vlm.REQUESTED, sent[0])
        self.assertIn('The image(s) show: page.', sent[0])
        # Without the option the earlier request is kept, and reused without sending again.
        self.fake.requests.clear()
        code, output = self.review()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.fake.chats(), [])
        self.assertIn('Source: Page 1', (self.folder / vlm.ENRICHED).read_text(encoding='utf-8'))

    def test_requesting_a_flagged_page_sends_it_whole_and_once(self):
        code, output = self.review('--vlm-pages', 'all')
        self.assertEqual(code, 0, output)
        sent = [p['messages'][1]['content'] for p in self.fake.chats()]
        self.assertEqual(len(sent), 3)
        self.assertTrue(all('The image(s) show: page.' in text for text in sent))

    def test_requested_page_out_of_range_is_refused(self):
        code, output = self.review('--vlm-pages', '9')
        self.assertEqual(code, 2, output)
        self.assertIn('this document has pages 1-3', output)
        self.assertEqual(self.fake.requests, [])

    def test_requested_page_of_office_file_with_nothing_flagged(self):
        import convert
        import office
        source = Path(tempfile.mkdtemp(dir=self.base)) / 'plain.docx'
        source.write_bytes(b'not opened: the check list and the review copy are supplied here')

        def fake_render(path, folder):
            shutil.copy(self.pdf, folder / 'plain.pdf')
            return 'plain.pdf'

        with patch.object(convert, 'convert_structured', lambda s: ('Body text', convert.new_folder(s), [])):
            output, folder, flags = convert.convert_file(source, keep_folder=True)
        with patch.object(office, 'render', fake_render):
            code, printed = self.review('--vlm-pages', '2', folder=folder)
        self.assertEqual(code, 0, printed)
        self.assertEqual(len(self.fake.chats()), 1)
        self.assertIn('Location: Page 2', self.fake.chats()[0]['messages'][1]['content'])

    def test_requested_ocr_reads_an_unflagged_page(self):
        class Reads:
            def __call__(self, *args, **kwargs):
                return [[[[0, 0], [9, 0], [9, 9], [0, 9]], 'words only in a picture', 0.99]], None

        out = Path(tempfile.mkdtemp(dir=self.base))
        with patch.dict(sys.modules, {'rapidocr': types.SimpleNamespace(RapidOCR=Reads)}):
            code, printed = quiet(pdf_pipeline.main, [str(self.pdf), str(out), '--ocr-pages', '1'])
        self.assertEqual(code, 0, printed)
        page = json.loads((out / 'report.json').read_text(encoding='utf-8'))['pages'][0]
        self.assertTrue(page['reasons'])
        self.assertIn('words only in a picture', (out / 'extracted.md').read_text(encoding='utf-8'))
        self.assertIn('new text on: 1', printed)

    def test_only_flagged_pages_are_sent_with_valid_requests(self):
        report = json.loads((self.folder / 'report.json').read_text(encoding='utf-8'))
        flagged = [p['page'] for p in report['pages'] if p['reasons']]
        self.assertEqual(flagged, [2, 3])
        code, output = self.review()
        self.assertEqual(code, 0, output)
        chats = self.fake.chats()
        self.assertEqual(len(chats), 2)
        for payload in chats:
            self.assertEqual(payload['model'], 'qwen3.5:4b')
            self.assertFalse(payload['stream'])
            self.assertEqual(payload['format'], vlm.RESPONSE_SCHEMA)
            self.assertNotIn('think', payload)  # the fake model has no thinking capability
            self.assertEqual(payload['messages'][0]['content'], vlm.INSTRUCTIONS)
            self.assertTrue(payload['messages'][1]['images'])
            self.assertIn('<extraction>', payload['messages'][1]['content'])
        self.assertIn('Page 2', chats[0]['messages'][1]['content'])
        self.assertIn('[1/2] Page 2', output)
        data = self.results()
        self.assertEqual(data['status'], 'succeeded')
        self.assertEqual((data['provider'], data['model']), ('ollama', 'qwen3.5:4b'))
        for record in data['tasks']:
            self.assertEqual(record['status'], 'succeeded')
            self.assertFalse(record['human_verified'])
            self.assertTrue(record['input_sha256'])
            self.assertTrue(all(len(i['sha256']) == 64 for i in record['inputs']))
            self.assertEqual(record['unresolved'], ['exact axis units'])
        self.assertIn('not human-verified', data['note'])

    def test_picture_flag_uses_padded_crop_and_diagram_uses_page(self):
        self.review()
        modes = {r['location']: r['mode'] for r in self.results()['tasks']}
        self.assertEqual(modes, {'Page 2': 'crop', 'Page 3': 'page'})
        chats = self.fake.chats()
        crop = Image.open(io.BytesIO(base64.b64decode(chats[0]['messages'][1]['images'][0])))
        # The picture is 300x200 points at zoom 2; the crop must include surrounding context.
        self.assertGreater(crop.width, 600)
        self.assertGreater(crop.height, 400)
        self.assertLess(crop.width, 1200)  # but it is not the whole page

    def test_picture_page_without_recorded_regions_is_cropped_from_pdf(self):
        """Thin-text pages get whole-page OCR and no regions; their pictures are found in the PDF."""
        report_path = self.folder / 'report.json'
        report = json.loads(report_path.read_text(encoding='utf-8'))
        page = report['pages'][1]
        page['regions'] = []
        page['reasons'] = ['embedded image may contain meaningful content',
                           'little extractable text; possible scan or short visual page']
        report_path.write_text(json.dumps(report), encoding='utf-8')
        meta = vlm.read_metadata(self.folder)
        task = vlm.build_tasks(self.folder, meta)[0]
        self.assertEqual((task['location'], task['mode'], len(task['images'])), ('Page 2', 'crop', 1))
        with Image.open(task['images'][0]) as crop:
            self.assertGreater(crop.width, 600)
            self.assertLess(crop.width, 1200)
        # A diagram reason still needs the whole page.
        page['reasons'].append('vector graphics may include charts, diagrams or tables')
        report_path.write_text(json.dumps(report), encoding='utf-8')
        self.assertEqual(vlm.build_tasks(self.folder, meta)[0]['mode'], 'page')

    def test_enriched_file_places_labelled_additions_and_keeps_originals(self):
        before = {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()}
        self.review()
        for name, data in before.items():
            if name != vlm.METADATA:
                self.assertEqual((self.folder / name).read_bytes(), data, name)
        enriched = (self.folder / vlm.ENRICHED).read_text(encoding='utf-8')
        original = (self.folder / 'extracted.md').read_text(encoding='utf-8')
        self.assertIn('not human-verified', enriched.split('\n')[0])
        page2, page3 = enriched.index('## Page 2'), enriched.index('## Page 3')
        first = enriched.index('Chart: sales rise')
        self.assertTrue(page2 < first < page3)
        self.assertEqual(enriched.count('VLM addition: model-processed by qwen3.5:4b'), 2)
        self.assertIn('Unresolved: exact axis units', enriched)
        stripped = enriched
        import re
        stripped = re.sub(r'\n*<!-- vlm-review.*?<!-- /vlm-review -->\n*', '\n\n', stripped, flags=re.DOTALL)
        body = stripped.split('\n\n', 1)[1]
        self.assertEqual(re.sub(r'\s+', ' ', body).strip(), re.sub(r'\s+', ' ', original).strip())

    def test_cache_reuse_refresh_and_model_change(self):
        self.review()
        self.assertEqual(len(self.fake.chats()), 2)
        self.fake.requests.clear()
        code, output = self.review()
        self.assertEqual(code, 0)
        self.assertEqual(self.fake.chats(), [])
        self.assertIn('Reusing 2 earlier result(s)', output)
        self.assertTrue(all(r.get('reused') for r in self.results()['tasks']))
        code, _ = self.review('--refresh')
        self.assertEqual(len(self.fake.chats()), 2)
        self.fake.requests.clear()
        self.review('--vlm-model', 'other:1b')
        self.assertEqual(len(self.fake.chats()), 2)
        # Changed instructions also invalidate earlier results.
        self.fake.requests.clear()
        with patch.object(vlm, 'INSTRUCTIONS_HASH', 'changed'):
            self.review('--vlm-model', 'other:1b')
        self.assertEqual(len(self.fake.chats()), 2)

    def test_changed_input_image_is_not_reused(self):
        self.review()
        self.fake.requests.clear()
        page = self.folder / 'page-3.png'
        Image.new('RGB', (50, 50), 'red').save(page)
        self.review()
        chats = self.fake.chats()
        self.assertEqual(len(chats), 1)
        self.assertIn('Page 3', chats[0]['messages'][1]['content'])

    def test_invalid_response_is_partial_failure_and_rerun_fixes_only_it(self):
        def answer(payload):
            return 'not json' if 'Page 3' in payload['messages'][1]['content'] else {'content': 'ok', 'unresolved': []}
        self.fake.answer = answer
        code, output = self.review()
        self.assertEqual(code, 1)
        data = self.results()
        self.assertEqual(data['status'], 'incomplete')
        status = {r['location']: r['status'] for r in data['tasks']}
        self.assertEqual(status, {'Page 2': 'succeeded', 'Page 3': 'failed'})
        self.assertIn('did not answer with JSON; reply began: not json', output)
        enriched = (self.folder / vlm.ENRICHED).read_text(encoding='utf-8')
        self.assertIn('VLM review failed; this place remains unresolved. Source: Page 3', enriched)
        self.assertIn('status: incomplete', enriched)
        self.fake.answer = lambda payload: {'content': 'fixed', 'unresolved': []}
        self.fake.requests.clear()
        code, _ = self.review()
        self.assertEqual(code, 0)
        self.assertEqual(len(self.fake.chats()), 1)

    def test_cut_off_answer_is_reported(self):
        original = self.fake.answer
        self.fake.answer = lambda payload: ''
        handler = self.fake.server.RequestHandlerClass
        reply = handler.reply

        def cut(self, code, body):
            if isinstance(body, dict) and 'message' in body:
                body = dict(body, done_reason='length', prompt_eval_count=4000)
            return reply(self, code, body)
        with patch.object(handler, 'reply', cut):
            code, output = self.review('--vlm-context', '4096')
        self.fake.answer = original
        self.assertEqual(code, 1)
        self.assertIn('cut off at the 4096-token context limit', output)
        self.assertIn('raise --vlm-context', output)
        with patch.object(handler, 'reply', lambda self_, code, body: reply(
                self_, code, dict(body, done_reason='length', prompt_eval_count=900) if 'message' in body else body)):
            code, output = self.review('--refresh')
        self.assertIn('runaway reasoning', output)

    def test_wrong_shape_is_rejected(self):
        for bad in ({'unresolved': []}, {'content': 3, 'unresolved': []}, {'content': 'x', 'unresolved': [1]}, '[1, 2]'):
            with self.subTest(bad=bad):
                with self.assertRaises(vlm.ProviderError):
                    vlm.validate(bad if isinstance(bad, str) else json.dumps(bad))
        self.assertEqual(vlm.validate('```json\n{"content": " a ", "unresolved": "b"}\n```'),
                         {'content': 'a', 'unresolved': ['b']})

    def test_timeout_is_reported_per_task(self):
        self.fake.delay = 1.5
        code, output = self.review('--vlm-timeout', '0.3')
        self.assertEqual(code, 1)
        errors = [r['error'] for r in self.results()['tasks']]
        self.assertTrue(all('no answer within 0.3 seconds' in e for e in errors), errors)

    def test_unavailable_server_preserves_output(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        before = (self.folder / 'extracted.md').read_bytes()
        code, output = quiet(vlm.main, [str(self.folder), '--vlm', '--ollama-url', f'http://127.0.0.1:{port}'])
        self.assertEqual(code, 1)
        self.assertIn('not reachable', output)
        self.assertEqual((self.folder / 'extracted.md').read_bytes(), before)
        self.assertTrue(all(r['status'] == 'failed' for r in self.results()['tasks']))
        self.assertIn('remains unresolved', (self.folder / vlm.ENRICHED).read_text(encoding='utf-8'))

    def test_missing_and_unsupported_models_are_not_downloaded(self):
        code, output = self.review('--vlm-model', 'absent:7b')
        self.assertEqual(code, 1)
        self.assertIn('never downloaded automatically', output)
        self.assertFalse(any(path in ('/api/pull', '/api/create') for _, path, _ in self.fake.requests))
        self.assertEqual(self.fake.chats(), [])
        self.fake.capabilities = ['completion']
        code, output = self.review('--refresh')
        self.assertEqual(code, 1)
        self.assertIn('does not accept images', output)
        self.fake.capabilities = ['completion', 'vision', 'thinking']
        self.fake.requests.clear()
        self.review('--refresh')
        self.assertTrue(all(p.get('think') is True for p in self.fake.chats()))
        # Turning thinking off is a different setting, so earlier results are not reused.
        self.fake.requests.clear()
        self.review('--vlm-no-think')
        chats = self.fake.chats()
        self.assertEqual(len(chats), 2)
        self.assertTrue(all(p.get('think') is False for p in chats))
        self.assertEqual(self.results()['settings'], {'think': False, 'context_tokens': vlm.DEFAULT_CONTEXT})
        self.assertTrue(all(p['options']['num_ctx'] == vlm.DEFAULT_CONTEXT for p in chats))

    def test_cancellation_keeps_completed_results(self):
        class Cancelling(vlm.OllamaProvider):
            calls = 0

            def review(self, task, images):
                Cancelling.calls += 1
                if Cancelling.calls == 2:
                    raise KeyboardInterrupt
                return super().review(task, images)

        with patch.dict(vlm.PROVIDERS, {'ollama': Cancelling}):
            code, output = self.review()
        self.assertEqual(code, 130)
        self.assertIn('Cancelled', output)
        status = {r['location']: r['status'] for r in self.results()['tasks']}
        self.assertEqual(status, {'Page 2': 'succeeded', 'Page 3': 'cancelled'})
        self.assertEqual(self.results()['status'], 'incomplete')
        self.fake.requests.clear()
        code, _ = self.review()
        self.assertEqual((code, len(self.fake.chats())), (0, 1))

    def test_old_folder_gets_actionable_error(self):
        (self.folder / vlm.METADATA).unlink()
        code, output = self.review()
        self.assertEqual(code, 2)
        self.assertIn('older version', output)
        self.assertIn('Convert the original file again', output)
        self.assertEqual(self.fake.requests, [])

    def test_conversion_command_runs_review_when_asked(self):
        out = self.base / 'with-vlm'
        with patch.dict(sys.modules, {'rapidocr': types.SimpleNamespace(RapidOCR=NoOCR)}):
            code, output = quiet(pdf_pipeline.main, [str(self.pdf), str(out), '--vlm', '--ollama-url', self.fake.url])
        self.assertEqual(code, 0, output)
        self.assertEqual(len(self.fake.chats()), 2)
        for name in ('extracted.md', 'pages.json', 'report.json'):
            self.assertEqual((out / name).read_bytes(), (self.clean / name).read_bytes(), name)
        self.assertTrue((out / vlm.ENRICHED).is_file())

    def test_flag_folder_tasks(self):
        """`convert` check lists: pictures, rendered pages, whole-document flags and unreviewable flags."""
        folder = self.base / 'flags - PDF check'
        folder.mkdir()
        source = self.base / 'deck.pptx'
        source.write_bytes(b'not opened by review')
        (folder / 'picture-1.png').write_bytes(picture())
        with pymupdf.open() as document:
            for number in range(3):
                document.new_page().insert_text((72, 72), f'Slide {number + 1}')
            document.save(folder / 'deck.pdf')
        markdown = self.base / 'deck.md'
        markdown.write_text('> note\n\n<!-- Slide number: 1 -->\n# One\n\n<!-- Slide number: 2 -->\n# Two\n', encoding='utf-8')
        flags = [{'where': 'Slide 1', 'reason': 'picture: code cannot tell what it shows', 'view': 'picture-1.png'},
                 {'where': 'Slide 2', 'reason': '3 drawn shapes', 'view': 'deck.pdf, page 2'},
                 {'where': 'Document', 'reason': 'chart: check its appearance', 'view': 'deck.pdf'},
                 {'where': 'Sheet A', 'reason': 'formulas have no saved result', 'view': None}]
        vlm.write_metadata(folder, source, 'convert', '../deck.md', 'flags', 'deck.pdf', flags)
        code, output = self.review(folder=folder)
        self.assertEqual(code, 0, output)  # unreviewable flags are unresolved, not failures
        data = json.loads((folder / vlm.RESULTS).read_text(encoding='utf-8'))
        tasks = {r['location']: r for r in data['tasks']}
        self.assertEqual(tasks['Slide 1']['mode'], 'picture')
        self.assertEqual(tasks['Slide 2']['mode'], 'page')
        self.assertEqual(len(tasks['Document']['inputs']), 3)
        self.assertEqual(tasks['Sheet A']['status'], 'not_reviewable')
        self.assertEqual(len(self.fake.chats()), 3)
        enriched = (folder / vlm.ENRICHED).read_text(encoding='utf-8')
        self.assertTrue(enriched.index('Source: Slide 1') < enriched.index('<!-- Slide number: 2 -->')
                        < enriched.index('Source: Slide 2'))
        self.assertIn('## VLM review notes', enriched)
        self.assertIn('Not sent for VLM review; this place remains unresolved. Source: Sheet A', enriched)
        # Too many pages for a whole-document flag stays unresolved rather than sending everything.
        code, output = quiet(vlm.main, [str(folder), '--max-pages', '2'])
        self.assertIn('over the 2-page limit', output)


class SignInChecks(unittest.TestCase):
    def test_fallback_signs_in_and_out_without_starting_or_stopping(self):
        with tempfile.TemporaryDirectory() as directory:
            users = Path(directory) / 'users'
            with patch.object(ollama_signin, 'USERS', users), patch.object(ollama_signin, 'CANDIDATES', []):
                with ollama_signin.signed_in():
                    self.assertEqual([p.name for p in users.iterdir()], [str(__import__('os').getpid())])
                self.assertEqual(list(users.iterdir()), [])

    def test_shared_helper_is_used_when_present(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'ollama_service.py').write_text(
                'import contextlib\nEVENTS = []\n@contextlib.contextmanager\ndef ollama():\n'
                '    EVENTS.append("in")\n    yield\n    EVENTS.append("out")\n', encoding='utf-8')
            with patch.object(ollama_signin, 'CANDIDATES', [directory]):
                helper = ollama_signin.shared_helper()
                self.assertIsNotNone(helper)
                with patch.object(ollama_signin, 'shared_helper', return_value=helper):
                    with ollama_signin.signed_in():
                        self.assertEqual(helper.EVENTS, ['in'])
                self.assertEqual(helper.EVENTS, ['in', 'out'])

    def test_only_the_shared_local_server_uses_the_convention(self):
        self.assertTrue(vlm.OllamaProvider('m', url='http://127.0.0.1:11434').shared_server())
        self.assertTrue(vlm.OllamaProvider('m', url='localhost:11434').shared_server())
        self.assertFalse(vlm.OllamaProvider('m', url='http://127.0.0.1:5555').shared_server())


if __name__ == '__main__':
    unittest.main(verbosity=2)
