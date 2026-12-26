"""Converting pages on several processes writes the same files as converting them in one."""
import contextlib
import io
import json
import multiprocessing
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import process as futures_process
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from unittest import mock

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ocr_guard  # noqa: E402
import parallel  # noqa: E402
import pdf_pipeline  # noqa: E402


def document(path):
    pdf = pymupdf.open()
    for number in range(1, 10):
        page = pdf.new_page(width=595, height=842)
        page.insert_text((72, 72), f'{number}. Section heading {number}', fontsize=18)
        for row in range(12):
            page.insert_text((72, 120 + 16 * row), f'Line {row} of page {number} holds ordinary words and the value {row * number}.')
        page.insert_text((72, 800), f'Running footer {number}')
    pdf.save(str(path))


def written(folder):
    # conversion.json holds the time of the run
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.name != 'conversion.json'}


class Sent:
    """An engine for the reading process: says which call it got and from how large a picture."""
    flipped = .25

    def __call__(self, picture):
        return [[[[0, 0], [1, 0], [1, 1], [0, 1]], f'read {picture}', 1.0]], None

    def line(self, picture):
        return f'line {picture}', .5

    def upright(self, picture):
        raise ValueError('cannot read this one')


class SharedReaderChecks(unittest.TestCase):
    """What a worker asks for is answered by the one engine of the first process."""
    def setUp(self):
        built = []
        reader = parallel._Reader()

        def ask(which, method, arguments):
            done, value = reader.answer(which, method, arguments)
            if done:
                return value
            raise value

        def build():
            built.append(1)
            return Sent()

        def broken():
            built.append(1)
            raise OSError('no model')

        for name, stand_in in (('load_engine', build), ('medium_engine', broken)):
            patcher = mock.patch.object(ocr_guard, name, stand_in)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ask, self.built = ask, built

    def test_calls_and_failures_come_back(self):
        engine = parallel.RemoteEngine(self.ask, 'small')
        parallel.RemoteEngine(self.ask, 'small')
        self.assertEqual(len(self.built), 1)
        self.assertEqual(engine('page')[0][0][1], 'read page')
        self.assertEqual(engine.flipped, .25)
        self.assertEqual(engine.line('part'), ('line part', .5))
        with self.assertRaisesRegex(ValueError, 'cannot read this one'):
            engine.upright('part')

    def test_an_engine_that_cannot_be_built_is_tried_once(self):
        for _ in range(2):
            with self.assertRaisesRegex(OSError, 'no model'):
                parallel.RemoteEngine(self.ask, 'medium')
        self.assertEqual(len(self.built), 1)


def ask_without_end(source, output, options, part, number=None):
    """Stands in for parallel._work in a worker: a job that asks for OCR until its process is stopped."""
    parallel._connect(number)
    engine = ocr_guard.load_engine()
    while True:
        engine.line(os.getpid())
        time.sleep(.05)


class LostWorkerChecks(unittest.TestCase):
    """The pool can start its last worker after it has listed the workers to watch, and then never sees it die."""
    def test_a_death_the_pool_does_not_see_ends_the_run(self):
        hidden, killed, asking, results = [], [], set(), []
        manager = futures_process._ExecutorManagerThread
        watch = manager.wait_result_broken_or_wakeup

        def watch_all_but_the_last(thread):
            every = thread.processes
            if len(every) == 3 and not hidden:
                hidden.append(list(every)[-1])
            thread.processes = {pid: worker for pid, worker in list(every.items()) if pid not in hidden}
            try:
                return watch(thread)
            finally:
                thread.processes = every

        class Killer:
            flipped = None

            def line(self, pid):
                asking.add(pid)
                if len(asking) == 3 and not killed:
                    # The last one started has the highest number in its name.
                    killed.append(max(multiprocessing.active_children(), key=lambda w: int(w.name.rsplit('-', 1)[1])))
                    killed[0].kill()
                return 'x', 1.0

        errors = io.StringIO()
        with mock.patch.object(manager, 'wait_result_broken_or_wakeup', watch_all_but_the_last), \
                mock.patch.object(parallel, '_work', ask_without_end), \
                mock.patch.object(ocr_guard, 'installed', return_value=True), \
                mock.patch.object(ocr_guard, 'gpu_params', return_value={'stand-in': True}), \
                mock.patch.object(ocr_guard, 'load_engine', Killer), \
                contextlib.redirect_stderr(errors):
            run = threading.Thread(target=lambda: results.append(parallel.convert('a', 'b', {}, 9, 3, None)),
                                   daemon=True)
            run.start()
            run.join(60)
            stuck = run.is_alive()
            if stuck:  # end the workers so that a failure does not hang the checks
                for worker in multiprocessing.active_children():
                    worker.kill()
                run.join(30)
        self.assertFalse(stuck)
        self.assertEqual(results, [[]])
        self.assertIn('a worker ended early', errors.getvalue())


class HalfSentRequestChecks(unittest.TestCase):
    """A worker killed halfway through sending a picture leaves a request that never finishes arriving."""
    def test_serving_ends_with_the_jobs(self):
        release = threading.Event()
        self.addCleanup(release.set)

        class Stuck:
            def get(self, timeout=None):
                release.wait()
                raise queue.Empty

        class Job:
            calls = 0

            def done(self):
                self.calls += 1
                return self.calls > 3

        serving = threading.Thread(target=parallel._serve, args=([Job()], Stuck(), []), daemon=True)
        serving.start()
        serving.join(10)
        self.assertFalse(serving.is_alive())

    def test_a_request_that_cannot_be_read_is_raised(self):
        class Broken:
            def get(self, timeout=None):
                raise OSError('cut off')

        class Job:
            def done(self):
                return False

        with self.assertRaises(OSError):
            parallel._serve([Job()], Broken(), [])

    def test_part_of_a_picture_counts_as_a_lost_worker(self):
        class CutOff:
            def get(self, timeout=None):
                raise EOFError('half a picture')

        class Job:
            def done(self):
                return False

        with self.assertRaisesRegex(BrokenProcessPool, 'half a picture'):
            parallel._serve([Job()], CutOff(), [])


class ParallelChecks(unittest.TestCase):
    def test_same_files_and_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source.pdf'
            document(source)
            runs = []
            for jobs in (1, 3):
                errors = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
                    records = pdf_pipeline.extract_pdf(source, Path(tmp) / str(jobs), jobs=jobs, page_images='all')
                self.assertNotIn('in parallel', errors.getvalue())  # the workers really ran
                runs.append((records, written(Path(tmp) / str(jobs))))
            self.assertEqual(runs[0], runs[1])

    def test_run_as_a_script(self):
        # A worker then loads pdf_pipeline.py twice: as the main script and as a module.
        script = Path(__file__).resolve().parents[1] / 'pdf_pipeline.py'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source.pdf'
            document(source)
            subprocess.run([sys.executable, str(script), str(source), str(Path(tmp) / 'out'), '--jobs', '3'],
                           check=True, capture_output=True)
            report = json.loads((Path(tmp) / 'out' / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual([page['error'] for page in report['pages'] if page['error']], [])

    def test_worker_count(self):
        with mock.patch.object(parallel, 'cores', return_value=16):
            self.assertEqual(parallel.worker_count(0, 7), 1)
            self.assertEqual(parallel.worker_count(0, 8), 2)
            self.assertEqual(parallel.worker_count(0, 500), parallel.MAX_WORKERS)
            self.assertEqual(parallel.worker_count(1, 500), 1)
            self.assertEqual(parallel.worker_count(6, 3), 3)
        with mock.patch.object(parallel, 'cores', return_value=1):
            self.assertEqual(parallel.worker_count(0, 500), 1)


if __name__ == '__main__':
    unittest.main()
