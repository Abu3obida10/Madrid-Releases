"""A guard that could not read the served side has not found a difference, and must not say it has.

Owner 2026-12-08 (parent): the run of this guard printed "1434 of 1434 paths differ, 1434 of them a failure" while
every line under it said `served 429 ... the worker does not answer this path`. A comparison that never happened
was reported as 1434 failures, which is the lying green in reverse: a guard that always fails for a reason that
is not the file teaches everyone to ignore it, and then the day a file really lost content nobody believes it.
So the guard has three states - compared and fine, compared and failed, and never compared - and the third one
exits 2 with its own words.
"""
import datetime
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
        self._manifest = C.manifest
        self.addCleanup(self._restore)

    def _restore(self):
        C.get = self._get
        C.served_paths = self._paths
        C.manifest = self._manifest

    @staticmethod
    def _known(*paths):
        return {p: {'served': 'kv', 'sha256': ''} for p in paths}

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

    def test_a_manifest_that_cannot_be_read_costs_one_request(self):
        # Owner 2026-12-09 (parent): the 429 on /v1/files used to send this run down 1,893 single-path fetches, and
        # those fetches are what kept the route at 429 for the app. One request, then stop.
        calls = []

        def boom(url, timeout=60):
            calls.append(url)
            raise _http_error(429)
        C.get = boom
        C.served_paths = lambda: ([('x.json', BIG), ('lineups/a.json', BIG)], [])
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            rc = C.main()
        finally:
            sys.stdout = stdout
        text = out.getvalue()
        self.assertEqual(rc, 2, 'not being able to measure is not a failure of the file, and not a pass either')
        self.assertEqual(len(calls), 1, 'one request only, got %r' % (calls,))
        self.assertIn('no path fetched', text)
        self.assertIn('could not read', text)
        self.assertIn('NOT A PASS', text)

    def test_a_manifest_with_no_rows_does_not_become_a_fetch_per_path(self):
        calls = []

        def empty(url, timeout=60):
            calls.append(url)
            return b'{"ok": true, "files": [], "nested_files": []}'
        C.get = empty
        C.served_paths = lambda: ([('x.json', BIG), ('lineups/a.json', BIG)], [])
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            rc = C.main()
        finally:
            sys.stdout = stdout
        self.assertEqual(rc, 2)
        self.assertEqual(len(calls), 1, 'a listing with no rows is not a licence to fetch every path')

    def test_a_real_content_loss_still_exits_1(self):
        C.get = lambda url, timeout=60: b'{"one": 1}'
        C.manifest = lambda: self._known('x.json')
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
        C.manifest = lambda: self._known('x.json', 'y.json')
        C.served_paths = lambda: ([('x.json', BIG), ('y.json', BIG)], [])
        out = io.StringIO()
        stdout, sys.stdout = sys.stdout, out
        try:
            rc = C.main()
        finally:
            sys.stdout = stdout
        self.assertEqual(rc, 1, 'a failure outranks an unmeasured path')
        self.assertIn('1 could not be read', out.getvalue())


class TheNestedSample(unittest.TestCase):
    """One run costs a fixed number of requests, and every nested path is still compared within a day."""

    @staticmethod
    def _pairs(n=1804):
        return [('lineups/%d.json' % i, 'lineups/%d.json' % i) for i in range(n)]

    def test_one_run_asks_for_a_sample_not_every_nested_path(self):
        pairs = self._pairs()
        got = C.nested_sample(pairs, 0)
        self.assertGreater(len(got), 0)
        self.assertLessEqual(len(got), C.NESTED_SAMPLE)

    def test_every_nested_path_is_compared_within_the_slots(self):
        pairs = self._pairs()
        k = C.nested_slots([p for p, _ in pairs])
        seen = set()
        for slot in range(k):
            seen |= C.nested_sample(pairs, slot)
        self.assertEqual(seen, {p for p, _ in pairs})
        self.assertLessEqual(k, 24, 'a day of hourly runs must cover the whole table')

    def test_a_nested_hash_that_matches_costs_no_fetch(self):
        rel = 'lineups/2026_11_29_01_30_ys_867280_ys_1427963.json'
        local = open(os.path.join(ROOT, rel), 'rb').read()
        sha = __import__('hashlib').sha256(local).hexdigest()
        calls = []
        saved = C.get
        C.get = lambda url, timeout=60: calls.append(url) or b'{}'
        try:
            row, fetched = C.compare_known((rel, rel), {rel: {'path': rel, 'served': 'kv', 'sha256': sha}})
        finally:
            C.get = saved
        self.assertIsNone(row)
        self.assertFalse(fetched)
        self.assertEqual(calls, [], 'the manifest hash is the proof; the file is not fetched again')


class TwoPeriodsAreNotALoss(unittest.TestCase):
    """Owner 2026-12-09 (parent): `content lost` compared how many values a document carries. ys_lineups.json is
    composed by the worker over its own window (last 12 hours, next 30) and the committed copy is a repo build over
    another window: 609 values against 26,958, printed as a failure, and nothing had been lost. Two documents about
    two periods are not a loss - they are not the same comparison."""

    SERVED = {'window_from_utc': '2026-12-07T16:16:40Z', 'window_to_utc': '2026-12-09T10:16:40Z',
              'count': 1, 'rows': [{'key': 'a', 'score': [1, 0]}]}
    COMMITTED = {'window_from_utc': '2026-12-05T11:53:00Z', 'window_to_utc': '2026-12-07T05:53:00Z',
                 'count': 1, 'rows': [{'key': 'b', 'score': [2, 2]}]}

    def test_two_windows_are_named_and_nothing_is_compared(self):
        line = C.window_mismatch(self.SERVED, self.COMMITTED)
        self.assertIn('different windows', line)
        self.assertIn('2026-12-07T16:16:40Z..2026-12-09T10:16:40Z', line)

    def test_the_same_window_is_compared(self):
        self.assertIsNone(C.window_mismatch(self.SERVED, dict(self.SERVED, count=9)))

    def test_a_document_with_no_window_is_not_accused_of_one(self):
        self.assertIsNone(C.window_mismatch({'rows': []}, self.COMMITTED))

    def test_a_row_the_committed_file_carries_and_the_served_one_does_not_is_still_a_loss(self):
        served = dict(self.COMMITTED, rows=[{'key': 'a'}])
        verdict = C.keyed_verdict(served, self.COMMITTED, 'sizes')
        self.assertEqual(verdict[0], 'content lost')
        self.assertIn('b', verdict[1])

    def test_the_same_keys_with_different_values_are_a_difference(self):
        served = dict(self.COMMITTED, rows=[{'key': 'b', 'score': [0, 0]}])
        verdict = C.keyed_verdict(served, self.COMMITTED, 'sizes')
        self.assertEqual(verdict[0], 'content differs')
        self.assertIn('different values', verdict[1])

    def test_the_same_keys_and_values_leave_nothing_to_report(self):
        self.assertIsNone(C.keyed_verdict(self.COMMITTED, self.COMMITTED, 'sizes'))

    def test_a_window_mismatch_does_not_fail_the_run(self):
        self.assertNotIn('window mismatch', C.FAILING)

    def test_rows_without_keys_fall_back_to_the_value_count(self):
        self.assertIsNone(C.keyed_rows({'rows': [{'score': [1, 0]}]}))


if __name__ == '__main__':
    unittest.main()


class ARefusalIsNotAnOutage(unittest.TestCase):
    """Owner 2026-12-09 (parent): a 404 whose body says `unknown_file` is not an outage. The worker answered and
    refused a file that is committed - published and invisible, which the app draws as a match with no details. A
    429 or a timeout is the worker not answering. Different causes, different words, different exit code - and a
    refusal is printed with the file's own path, because the reader a month from now needs to know which file."""

    def setUp(self):
        self._get = C.get
        self.addCleanup(self._restore)

    def _restore(self):
        C.get = self._get

    @staticmethod
    def _error(code=404, body=b'{"ok":false,"error":"unknown_file"}'):
        return urllib.error.HTTPError('https://example.invalid/v1/file/x.json', code, 'Not Found', {},
                                      io.BytesIO(body))

    def test_a_404_that_says_unknown_file_is_a_refusal_and_names_the_file(self):
        def refuse(url, timeout=60):
            raise self._error()
        C.get = refuse
        verdict = C.compare((BIG, BIG))
        self.assertEqual(verdict[1], 'not served')
        self.assertIn(BIG, verdict[2])

    def test_a_429_stays_not_measured(self):
        def throttled(url, timeout=60):
            raise _http_error(429)
        C.get = throttled
        self.assertEqual(C.compare((BIG, BIG))[1], C.UNMEASURED)

    def test_a_404_with_no_body_is_not_an_accusation(self):
        def bare(url, timeout=60):
            raise self._error(body=b'')
        C.get = bare
        self.assertEqual(C.compare((BIG, BIG))[1], C.UNMEASURED)

    def test_a_refusal_fails_the_run(self):
        self.assertIn('not served', C.FAILING)


class ALiveFileIsMeasuredByItsAge(unittest.TestCase):
    """Owner 2026-12-09 (parent): live_ticks.json is rebuilt every three minutes, so comparing its content differs
    every single run and means nothing - and a warning that fires forever teaches the reader to ignore the one that
    matters. A live file is measured by how old it is, with a ceiling that comes from its own cadence."""

    NOW = datetime.datetime(2026, 12, 9, 0, 20, tzinfo=datetime.timezone.utc)

    def _doc(self, minutes_ago):
        return {'generated_utc': (self.NOW - datetime.timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')}

    def test_a_fresh_live_file_is_not_a_difference(self):
        verdict = C.live_verdict('live_ticks.json', self._doc(2), self._doc(2), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'live snapshot')

    def test_a_served_live_file_past_its_ceiling_is_a_failure(self):
        verdict = C.live_verdict('live_ticks.json', self._doc(45), self._doc(2), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'snapshot stale')
        self.assertIn('served', verdict[2])
        self.assertIn('10-minute ceiling', verdict[2])

    def test_a_stale_committed_side_counts_too(self):
        verdict = C.live_verdict('live_ticks.json', self._doc(2), self._doc(45), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'snapshot stale')
        self.assertIn('committed', verdict[2])

    def test_a_live_file_with_no_readable_stamp_cannot_prove_it_is_fresh(self):
        verdict = C.live_verdict('live_ticks.json', {'rows': []}, self._doc(2), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'snapshot stale')

    def test_the_slower_live_files_get_an_hour(self):
        verdict = C.live_verdict('cycle_stamp.json', self._doc(45), self._doc(45), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'live snapshot')

    def test_a_file_that_is_not_live_is_compared_as_before(self):
        self.assertIsNone(C.live_verdict('match_center.json', self._doc(45), self._doc(2), 'sizes', self.NOW))

    def test_a_stale_snapshot_fails_the_run(self):
        self.assertIn('snapshot stale', C.FAILING)


class ACycleStampIsMeasuredByItsOwnField(unittest.TestCase):
    """cycle_stamp.json carries one instant and it is `cycle_at`. A list of stamps that does not name it makes the
    file carry no readable stamp at all, and a live file with no readable stamp is reported stale on every run -
    a guard that fires forever over a file that is fine."""
    NOW = datetime.datetime(2026, 12, 10, 3, 0, 0, tzinfo=datetime.timezone.utc)

    def _doc(self, minutes_ago):
        when = self.NOW - datetime.timedelta(minutes=minutes_ago)
        return {'lanes': {'news': 'ok'}, 'cycle_at': when.strftime('%Y-%m-%dT%H:%M:%SZ')}

    def test_a_fresh_cycle_stamp_is_a_live_snapshot(self):
        verdict = C.live_verdict('cycle_stamp.json', self._doc(2), self._doc(2), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'live snapshot')

    def test_a_cycle_stamp_past_its_hour_is_a_failure(self):
        verdict = C.live_verdict('cycle_stamp.json', self._doc(90), self._doc(2), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'snapshot stale')
        self.assertIn('served', verdict[2])


class ADerivedFileIsNotACopy(unittest.TestCase):
    """Owner 2026-12-09 (parent): match_alerts.json and ys_lineups.json are built by the route from live state and
    written into KV - they are not copies of the repo's file, so comparing their content compares two different
    artifacts. What does mean something is the age of the repo's own copy: a lane that stopped writing shows up
    there and nowhere else."""

    NOW = datetime.datetime(2026, 12, 9, 2, 25, tzinfo=datetime.timezone.utc)

    def _doc(self, hours_ago):
        return {'generated_utc': (self.NOW - datetime.timedelta(hours=hours_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')}

    def test_a_derived_file_is_not_compared_by_content(self):
        verdict = C.derived_verdict('match_alerts.json', {'rows': [1]}, self._doc(2), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'derived by the route')
        self.assertIn('not comparable', verdict[2])

    def test_a_repo_copy_past_the_line_is_a_stale_lane(self):
        verdict = C.derived_verdict('ys_lineups.json', {'rows': [1]}, self._doc(50), 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'repo copy stale')
        self.assertIn('24-hour line', verdict[2])

    def test_an_undated_repo_copy_cannot_prove_it_is_current(self):
        verdict = C.derived_verdict('match_alerts.json', {}, {'rows': []}, 'sizes', self.NOW)
        self.assertEqual(verdict[1], 'repo copy stale')

    def test_an_ordinary_file_is_left_to_the_content_comparison(self):
        self.assertIsNone(C.derived_verdict('match_center.json', {}, self._doc(50), 'sizes', self.NOW))

    def test_a_stale_repo_copy_warns_and_does_not_fail(self):
        self.assertNotIn('repo copy stale', C.FAILING)
        self.assertNotIn('derived by the route', C.FAILING)
