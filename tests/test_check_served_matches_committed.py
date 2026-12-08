"""A guard that could not read the served side has not found a difference, and must not say it has.

Owner 2026-12-08 (parent): the run of this guard printed "1434 of 1434 paths differ, 1434 of them a failure" while
every line under it said `served 429 ... the worker does not answer this path`. A comparison that never happened
was reported as 1434 failures, which is the lying green in reverse: a guard that always fails for a reason that
is not the file teaches everyone to ignore it, and then the day a file really lost content nobody believes it.
So the guard has three states - compared and fine, compared and failed, and never compared - and the third one
exits 2 with its own words.
"""
import io
import os
import sys
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import check_served_matches_committed as C  # noqa: E402

# a real committed file with many values in it, so "fewer values served" is a real loss
BIG = 'live_ticks.json'


def _http_error(code=429):
    return urllib.error.HTTPError('https://example.invalid/v1/file/x.json', code, 'Too Many Requests', {}, None)


class TheThirdState(unittest.TestCase):
    def setUp(self):
        self._get = C.get
        self._paths = C.served_paths
        self.addCleanup(self._restore)

    def _restore(self):
        C.get = self._get
        C.served_paths = self._paths

    def test_a_429_is_not_content_lost(self):
        def boom(url, timeout=60):
            raise _http_error(429)
        C.get = boom
        path, verdict, detail = C.compare((BIG, BIG))
        self.assertEqual(verdict, C.UNMEASURED)
        self.assertNotIn(verdict, C.FAILING)
        self.assertIn('429', detail)
        self.assertIn('nothing was compared', detail)

    def test_a_timeout_is_not_unparseable(self):
        def boom(url, timeout=60):
            raise TimeoutError('the read timed out')
        C.get = boom
        _path, verdict, detail = C.compare((BIG, BIG))
        self.assertEqual(verdict, C.UNMEASURED)
        self.assertIn('nothing was compared', detail)

    def test_a_run_that_could_not_read_anything_exits_2_and_says_so(self):
        def boom(url, timeout=60):
            raise _http_error(429)
        C.get = boom
        C.served_paths = lambda: ([('x.json', BIG)], [])
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            rc = C.main()
        finally:
            sys.stdout = stdout
        text = out.getvalue()
        self.assertEqual(rc, 2, 'not being able to measure is not a failure of the file, and not a pass either')
        self.assertIn('could not be read', text)
        self.assertIn('not a pass', text)
        # the count line says zero failures and one unread path, so nothing reads as "1434 failures" again
        self.assertIn('0 differ, 0 of them a failure', text)
        self.assertIn('1 path(s) could not be read', text)

    def test_a_real_content_loss_still_exits_1(self):
        C.get = lambda url, timeout=60: b'{"one": 1}'
        C.served_paths = lambda: ([('x.json', BIG)], [])
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            rc = C.main()
        finally:
            sys.stdout = stdout
        self.assertEqual(rc, 1)
        self.assertIn('content lost', out.getvalue())

    def test_one_unreadable_path_does_not_hide_a_real_failure(self):
        def half(url, timeout=60):
            if url.endswith('x.json'):
                raise _http_error(429)
            return b'{"one": 1}'
        C.get = half
        C.served_paths = lambda: ([('x.json', BIG), ('y.json', BIG)], [])
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            rc = C.main()
        finally:
            sys.stdout = stdout
        self.assertEqual(rc, 1, 'a failure outranks an unmeasured path')
        self.assertIn('1 path(s) could not be read', out.getvalue())


if __name__ == '__main__':
    unittest.main()
