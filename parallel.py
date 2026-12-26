"""Convert the pages of one PDF on several processor cores.

Each worker process opens the PDF itself and runs the same page code as a one-process run on every Nth page.
There is only ever one OCR engine. With OCR on the processor, a page that needs it is handed back and converted
by the first process. With OCR on the graphics card the workers convert those pages too and send each picture to
the first process to be read, so the rest of the work on them is spread over the cores.
"""
import contextlib
import io
import multiprocessing
import os
import pickle
import queue
import sys
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import ocr_guard

MIN_PAGES = 8  # below this, starting the workers costs more than it saves
MAX_WORKERS = 4  # each worker holds its own copy of the converter, a few hundred MB


class NeedsParent(BaseException):
    """A worker reached a page that needs OCR. Not an Exception, so a page's own error handling lets it through."""


def cores():
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # Windows and macOS
        return os.cpu_count() or 1


def worker_count(jobs, pages):
    """Processes to use for a PDF of this many pages; jobs 0 picks by the pages and cores, 1 means this one only."""
    if sys.platform == 'emscripten' or multiprocessing.current_process().daemon:  # neither can start processes
        return 1
    if jobs:
        return max(1, min(jobs, pages))
    return 1 if pages < MIN_PAGES else min(cores(), MAX_WORKERS, pages // (MIN_PAGES // 2))


def add_jobs_option(parser):
    parser.add_argument('--jobs', type=int, default=0, metavar='N',
                        help='processes that convert PDF pages at once (default: by page count and cores; 1 turns it off)')


class RemoteEngine(ocr_guard.Engine):
    """The first process's OCR engine, as a worker sees it: the same calls, answered over a pair of queues."""
    def __init__(self, ask, which):
        self.ask, self.which, self.flipped = ask, which, None
        ask(which, None, ())  # raises here what building the engine raises

    def __call__(self, picture):
        self.flipped = None
        result, self.flipped = self.ask(self.which, '__call__', (picture,))
        return result

    def line(self, picture):
        return self.ask(self.which, 'line', (picture,))[0]

    def upright(self, picture):
        return self.ask(self.which, 'upright', (picture,))[0]


def _use_queues(requests, replies):
    """In a new worker: send OCR to the first process, which answers on the queue of the asking part."""
    def connect(part):
        def ask(which, method, arguments):
            requests.put((part, which, method, arguments))
            while True:
                try:
                    done, value = replies[part].get(timeout=1)
                    break
                except queue.Empty:
                    if not multiprocessing.parent_process().is_alive():
                        sys.exit(1)
            if done:
                return value
            raise value
        ocr_guard.use_remote(lambda which: RemoteEngine(ask, which))
    global _connect
    _connect = connect


_connect = None


class _Reader:
    """The first process's side: builds the engine when a worker first asks, and answers one call at a time."""
    def __init__(self):
        self.engines = {}

    def answer(self, which, method, arguments):
        try:
            if which not in self.engines:
                try:
                    build = ocr_guard.medium_engine if which == 'medium' else ocr_guard.load_engine
                    self.engines[which] = True, build()
                except Exception as exc:  # noqa: BLE001 - do not try to build it again for every page
                    self.engines[which] = False, exc
            built, engine = self.engines[which]
            if not built:
                raise engine
            if method is None:
                return True, None
            result = getattr(engine, method)(*arguments)
            reply = True, (result, engine.flipped)
        except Exception as exc:  # noqa: BLE001 - goes back to the worker, whose page handles it
            reply = False, exc
        try:
            pickle.loads(pickle.dumps(reply))
        except Exception:  # noqa: BLE001 - an unsendable reply would leave the worker waiting
            return False, RuntimeError(f'{type(reply[1]).__name__}: {reply[1]}')
        return reply


def _take(requests, asked, stop):
    """Move what the workers ask to a queue of this process. A worker killed halfway through sending leaves a get
    that never returns, so it runs on a thread of its own, which can be left behind."""
    while not stop.is_set():
        try:
            asked.put(requests.get(timeout=.05))
        except queue.Empty:
            continue
        except Exception as exc:  # noqa: BLE001 - raised again by the thread that answers
            asked.put(exc)
            return


def _serve(jobs, requests, replies, workers=dict):
    reader = _Reader()
    asked, stop = queue.Queue(), threading.Event()
    threading.Thread(target=_take, args=(requests, asked, stop), daemon=True).start()
    try:
        while not all(job.done() for job in jobs):
            # The pool can miss the death of the worker it started last, and then its job never ends.
            if any(worker.exitcode is not None for worker in list(workers().values())):
                raise BrokenProcessPool('a worker ended early')
            try:
                request = asked.get(timeout=.05)
            except queue.Empty:
                continue
            if isinstance(request, (MemoryError, OSError)):
                raise request
            if isinstance(request, Exception):  # such as part of a picture, from a worker killed while sending it
                raise BrokenProcessPool(f'a request from a worker could not be read: {request}') from request
            part, which, method, arguments = request
            replies[part].put(reader.answer(which, method, arguments))
    finally:
        stop.set()
        for reply in replies:  # an answer nobody will read must not hold up the end of the run
            reply.cancel_join_thread()


def _work(source, output, options, part, number=None):
    import pdf_pipeline
    if number is not None and _connect:
        _connect(number)
    with contextlib.redirect_stdout(io.StringIO()):  # notices about the document are printed by the first process
        return pdf_pipeline.extract_pdf(source, output, _part=part, **options)


def convert(source, output, options, pages, workers, found):
    """What each worker read, or [] when workers cannot run here and every page is left to this process."""
    context = multiprocessing.get_context('spawn')
    try:
        shared, numbers, queues = {}, [None] * workers, None
        if ocr_guard.installed() and ocr_guard.gpu_params():
            queues = context.Queue(), [context.Queue() for _ in range(workers)]
            shared, numbers = {'initializer': _use_queues, 'initargs': queues}, range(workers)
        with ProcessPoolExecutor(workers, mp_context=context, **shared) as pool:
            jobs = [pool.submit(_work, source, output, options, (range(first, pages, workers), found), numbers[first])
                    for first in range(workers)]
            if queues:
                try:
                    _serve(jobs, *queues, workers=lambda: pool._processes or {})
                except BaseException:  # the workers would wait for answers for ever
                    for process in list((pool._processes or {}).values()):
                        process.terminate()
                    raise
            return [job.result() for job in jobs]
    except (BrokenProcessPool, MemoryError, OSError) as exc:  # no memory or no permission for more processes
        print(f'Could not convert pages in parallel ({exc}); converting one at a time.', file=sys.stderr)
        return []
