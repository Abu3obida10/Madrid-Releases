"""The alerts mirror: what it must refuse to publish, and what it must leave exactly as it found it.

The lane copies the worker's alerts document into the repo, so a bad read that lands there is a bad read the next
reader has no way to tell from a good one. Every refusal below is one the script claims in its own messages
("the last good file stays in place"); these make the claim testable.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import mirror_alerts as M


def doc(alerts=2, stamp='2026-12-10T14:00:00Z', **kw):
    d = {'alerts': [{'id': 'a%d' % n, 'title': 'خبر %d' % n} for n in range(alerts)],
         'generated_utc': stamp}
    d.update(kw)
    return d


class Mirror(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.out = os.path.join(self.tmp, 'match_alerts.json')
        self.saved = (M.OUT, M.read_worker, list(sys.argv))
        M.OUT = self.out
        sys.argv = ['mirror_alerts.py']

    def tearDown(self):
        M.OUT, M.read_worker, sys.argv = self.saved[0], self.saved[1], self.saved[2]

    def published(self):
        with open(self.out, encoding='utf-8') as f:
            return json.load(f)

    def published_bytes(self):
        with open(self.out, 'rb') as f:
            return f.read()

    def put_published(self, d):
        with open(self.out, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)

    def worker_answers(self, d=None, err=''):
        M.read_worker = lambda url: (d, err)


class ItRefusesWhatTheAppCannotDraw(Mirror):
    def test_an_unreadable_route_leaves_the_last_good_file_in_place(self):
        self.put_published(doc(3, '2026-12-10T13:00:00Z'))
        before = self.published_bytes()
        self.worker_answers(None, 'URLError: timed out')
        sys.argv = ['mirror_alerts.py', '--write']
        self.assertEqual(M.main(), 1)
        self.assertEqual(self.published_bytes(), before)

    def test_a_document_with_no_alerts_is_not_published(self):
        """An empty list is the shape a failed source makes, and it would empty the screen."""
        self.put_published(doc(3))
        before = self.published_bytes()
        self.worker_answers(doc(0))
        sys.argv = ['mirror_alerts.py', '--write']
        self.assertEqual(M.main(), 1)
        self.assertEqual(self.published_bytes(), before)

    def test_a_document_with_no_stamp_is_not_published(self):
        self.put_published(doc(3))
        before = self.published_bytes()
        self.worker_answers({'alerts': [{'id': 'x'}]})
        sys.argv = ['mirror_alerts.py', '--write']
        self.assertEqual(M.main(), 1)
        self.assertEqual(self.published_bytes(), before)

    def test_a_stamp_that_does_not_parse_is_not_published(self):
        self.put_published(doc(3))
        before = self.published_bytes()
        self.worker_answers(doc(2, 'yesterday afternoon'))
        sys.argv = ['mirror_alerts.py', '--write']
        self.assertEqual(M.main(), 1)
        self.assertEqual(self.published_bytes(), before)


class ItOnlyWritesWhenAsked(Mirror):
    def test_a_dry_run_reads_and_writes_nothing(self):
        self.put_published(doc(3, '2026-12-10T13:00:00Z'))
        before = self.published_bytes()
        self.worker_answers(doc(5, '2026-12-10T14:00:00Z'))
        self.assertEqual(M.main(), 0)
        self.assertEqual(self.published_bytes(), before)

    def test_check_never_writes_even_when_the_document_differs(self):
        self.put_published(doc(3, '2026-12-10T13:00:00Z'))
        before = self.published_bytes()
        self.worker_answers(doc(5, '2026-12-10T14:00:00Z'))
        sys.argv = ['mirror_alerts.py', '--check']
        self.assertEqual(M.main(), 0)
        self.assertEqual(self.published_bytes(), before)

    def test_write_publishes_the_worker_document_unchanged(self):
        incoming = doc(4, '2026-12-10T14:00:00Z', total_in_window=9)
        self.worker_answers(incoming)
        sys.argv = ['mirror_alerts.py', '--write']
        self.assertEqual(M.main(), 0)
        self.assertEqual(self.published(), incoming)

    def test_an_identical_document_is_not_rewritten(self):
        same = doc(2, '2026-12-10T14:00:00Z')
        self.put_published(same)
        before = self.published_bytes()
        self.worker_answers(same)
        sys.argv = ['mirror_alerts.py', '--write']
        self.assertEqual(M.main(), 0)
        self.assertEqual(self.published_bytes(), before)


if __name__ == '__main__':
    unittest.main()
