"""Inbox checks: failed conversions are retried and checked marks survive a running conversion.

The converter is replaced by a fake; only temporary folders are used.
"""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import inbox

FLAG = {'where': 'Page 1', 'reason': 'picture', 'view': None}


class InboxChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        self.calls = []
        self.broken = set()
        self.during = {}  # file name -> action run while that file is converting
        patcher = mock.patch.object(inbox.convert, 'convert_file', self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake(self, source, jobs=1):
        self.calls.append(source.name)
        self.during.pop(source.name, lambda: None)()
        if source.name in self.broken:
            raise RuntimeError('broken')
        return source.with_suffix('.md'), source.with_name(source.stem + ' - PDF check'), [dict(FLAG)]

    def add(self, name, text='one'):
        (self.folder / name).write_text(text, encoding='utf-8')

    def run_inbox(self, *args):
        with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding='utf-8')):
            inbox.main([str(self.folder), *args])

    def watch(self, retries, now):
        with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding='utf-8')), mock.patch.object(inbox.time, 'monotonic', lambda: now):
            inbox.scan(self.folder, retries=retries)

    def items(self):
        return inbox.load(self.folder)['items']

    def test_failed_file_is_retried_on_next_run(self):
        self.add('a.pdf')
        self.broken.add('a.pdf')
        self.run_inbox()
        self.run_inbox()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual([i['id'] for i in self.items()], [1])  # one item, same number
        self.broken.clear()
        self.run_inbox()
        self.assertEqual([i['reason'] for i in self.items()], ['picture'])
        self.run_inbox()
        self.assertEqual(len(self.calls), 3)  # success is not repeated

    def test_watcher_backs_off_then_stops_until_the_file_changes(self):
        self.add('a.pdf')
        self.broken.add('a.pdf')
        retries, now, expected = {}, 0, 1
        self.watch(retries, now)
        for delay in inbox.RETRY_DELAYS:
            self.watch(retries, now + delay - 1)
            self.assertEqual(len(self.calls), expected)
            now += delay
            expected += 1
            self.watch(retries, now)
            self.assertEqual(len(self.calls), expected)
        self.watch(retries, now + 10 ** 6)
        self.assertEqual(len(self.calls), expected)
        self.add('a.pdf', 'two')
        self.watch(retries, now)
        self.assertEqual(len(self.calls), expected + 1)

    def test_marking_a_failure_checked_stops_retries(self):
        self.add('a.pdf')
        self.broken.add('a.pdf')
        self.run_inbox()
        self.run_inbox('--done', '1')
        self.run_inbox()
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.items()[0]['done'])

    def test_failure_recorded_by_the_previous_version_is_retried(self):
        self.add('a.pdf')
        self.broken.add('a.pdf')
        self.run_inbox()
        state = inbox.load(self.folder)
        self.assertIn('a.pdf', state['files'])
        self.assertEqual((state['items'][0]['output'], state['items'][0]['reason']),
                         ('-', 'could not be converted: broken'))
        self.broken.clear()
        self.run_inbox()
        self.assertEqual(len(self.calls), 2)

    def test_mark_made_during_a_conversion_is_kept(self):
        self.add('a.pdf')
        self.run_inbox()
        self.add('b.pdf')
        self.during['b.pdf'] = lambda: self.run_inbox('--done', '1')
        self.run_inbox()
        self.assertEqual({i['file']: i['done'] for i in self.items()}, {'a.pdf': True, 'b.pdf': False})
        self.assertIn('1 open items', (self.folder / inbox.LIST).read_text(encoding='utf-8'))

    def test_failure_checked_during_its_retry_stays_checked(self):
        self.add('a.pdf')
        self.broken.add('a.pdf')
        self.run_inbox()
        self.during['a.pdf'] = lambda: self.run_inbox('--done', '1')
        self.run_inbox()
        self.assertEqual([(i['id'], i['done']) for i in self.items()], [(1, True)])


if __name__ == '__main__':
    unittest.main()
