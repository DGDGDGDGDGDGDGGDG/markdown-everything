"""Convert the pages of one PDF on several processor cores.

Each worker process opens the PDF itself and runs the same page code as a one-process run on every Nth page.
Pages that need OCR are handed back and read by the first process, so there is only ever one OCR engine.
"""
import contextlib
import io
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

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


def _work(source, output, options, part):
    import pdf_pipeline
    with contextlib.redirect_stdout(io.StringIO()):  # notices about the document are printed by the first process
        return pdf_pipeline.extract_pdf(source, output, _part=part, **options)


def convert(source, output, options, pages, workers, found):
    """What each worker read, or [] when workers cannot run here and every page is left to this process."""
    try:
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context('spawn')) as pool:
            jobs = [pool.submit(_work, source, output, options, (range(first, pages, workers), found))
                    for first in range(workers)]
            return [job.result() for job in jobs]
    except (BrokenProcessPool, MemoryError, OSError) as exc:  # no memory or no permission for more processes
        print(f'Could not convert pages in parallel ({exc}); converting one at a time.', file=sys.stderr)
        return []
