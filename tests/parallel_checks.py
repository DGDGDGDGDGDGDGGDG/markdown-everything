"""Converting pages on several processes writes the same files as converting them in one."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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
