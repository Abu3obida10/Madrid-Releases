"""The dispatch record counted the request and stayed green through five failed runs.

Owner 2026-12-16 (parent 15:32 Cairo): "الحارس يبقى أحمر على النتيجة مش على الطلب... `dispatched: 5 · skipped: 49`
وهو أخضر مش حارس، ده عدّاد في لوج." Measured today: five dispatches went out between 12:22Z and 13:22Z, every one
of them failed at its unit-test step, `health/lineups_dispatch.json` said `decision: dispatched, reason: ""` the
whole time, and `expected_lineups.json` sat at 09:28:37Z with a fixture kicking off at 14:30Z.

Two things are pinned here:
  * the dispatcher records what the lane DID - `last_dispatch_result`, the run number, `last_success_at_utc` - next
    to the counters that record what it asked for;
  * the guard goes red on a failed last run, on no success inside the hour while a kickoff is in the window, and on
    a published file older than the hour; and stays green when a run is queued or in progress, or when no fixture
    kicks off inside the window.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import dispatch_lineups_near_kickoff as D  # noqa: E402
import guard_lineups_dispatch_result as G  # noqa: E402

NOW = '2026-12-16T13:30:00Z'


def record(**over):
    rec = {'checked_at_utc': '2026-12-16T13:22:02Z', 'window_hours': 3.0, 'kickoffs_in_window': 3,
           'decision': 'dispatched', 'reason': '', 'result_checked_at_utc': '2026-12-16T13:22:02Z',
           'last_dispatch_result': 'success', 'last_run_number': 2470, 'last_run_conclusion': 'success',
           'last_success_at_utc': '2026-12-16T13:10:00Z', 'counts': {'dispatched': 5, 'skipped': 49}}
    rec.update(over)
    return rec


def expected(gen='2026-12-16T13:10:00Z'):
    return {'generated_at': gen}


def judge(rec, exp=None, now=NOW):
    import datetime as dt
    at = dt.datetime.strptime(now.replace('Z', '+0000'), '%Y-%m-%dT%H:%M:%S%z')
    return G.judge(rec, exp if exp is not None else expected(), at)


class TheGuardReadsTheResult(unittest.TestCase):

    def test_a_failed_last_run_is_red_even_though_five_asks_went_out(self):
        ok, code, msg = judge(record(last_dispatch_result='failure', last_run_conclusion='failure'))
        self.assertFalse(ok)
        self.assertEqual(code, 'last_run_failed')
        self.assertIn('2470', msg)

    def test_a_record_without_a_result_field_is_red(self):
        rec = record()
        rec.pop('last_dispatch_result')
        rec.pop('result_checked_at_utc')
        ok, code, _ = judge(rec)
        self.assertFalse(ok)
        self.assertEqual(code, 'result_not_recorded')

    def test_no_success_inside_the_hour_with_a_kickoff_in_the_window_is_red(self):
        ok, code, msg = judge(record(last_success_at_utc='2026-12-16T09:28:37Z'))
        self.assertFalse(ok)
        self.assertEqual(code, 'no_success_in_hour')
        self.assertIn('4.0 h', msg)

    def test_a_published_file_older_than_the_hour_is_red(self):
        ok, code, _ = judge(record(), expected('2026-12-16T09:28:37Z'))
        self.assertFalse(ok)
        self.assertEqual(code, 'published_file_stale')

    def test_a_run_that_is_answering_is_green(self):
        ok, code, _ = judge(record(last_dispatch_result='in_progress'))
        self.assertTrue(ok, code)
        self.assertEqual(code, 'a_run_is_answering')

    def test_no_kickoff_in_the_window_is_green_however_old_the_file(self):
        ok, code, _ = judge(record(kickoffs_in_window=0, last_success_at_utc='2026-12-15T20:00:00Z'),
                            expected('2026-12-15T20:00:00Z'))
        self.assertTrue(ok, code)
        self.assertEqual(code, 'no_kickoff_in_window')

    def test_a_fresh_success_and_a_fresh_file_are_green(self):
        ok, code, _ = judge(record())
        self.assertTrue(ok, code)
        self.assertEqual(code, 'published')

    def test_the_cli_exits_non_zero_on_a_failed_run(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rec = os.path.join(tmp, 'lineups_dispatch.json')
        exp = os.path.join(tmp, 'expected_lineups.json')
        with open(rec, 'w', encoding='utf-8') as f:
            json.dump(record(last_dispatch_result='failure'), f)
        with open(exp, 'w', encoding='utf-8') as f:
            json.dump(expected(), f)
        self.assertEqual(G.main(['--record', rec, '--expected', exp, '--now', NOW]), 1)


class TheDispatcherRecordsTheResult(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.centre = os.path.join(self.tmp, 'match_center.json')
        self.record_path = os.path.join(self.tmp, 'health', 'lineups_dispatch.json')
        self._get, self._post = D._get, D._post
        self.addCleanup(setattr, D, '_get', self._get)
        self.addCleanup(setattr, D, '_post', self._post)
        os.environ['GH_TOKEN'] = 'x'

    def test_the_record_carries_the_last_result_next_to_the_counters(self):
        with open(self.centre, 'w', encoding='utf-8') as f:
            json.dump({'matches': [{'match_key': 'k1', 'status': 'not_started',
                                    'kickoff_utc': '2026-12-16T14:30:00Z'}]}, f)
        runs = {'workflow_runs': [
            {'run_number': 2462, 'status': 'completed', 'conclusion': 'failure',
             'created_at': '2026-12-16T13:22:05Z', 'updated_at': '2026-12-16T13:24:00Z'},
            {'run_number': 2457, 'status': 'completed', 'conclusion': 'success',
             'created_at': '2026-12-16T09:24:00Z', 'updated_at': '2026-12-16T09:28:37Z'}]}
        D._get = lambda url: ({'workflow_runs': []} if ('status=' in url) else runs)
        D._post = lambda url: (204, '')
        D.main(['--centre', self.centre, '--record', self.record_path, '--now', '2026-12-16T13:30:00Z', '--write'])
        with open(self.record_path, encoding='utf-8') as f:
            rec = json.load(f)
        self.assertEqual(rec['last_dispatch_result'], 'failure')
        self.assertEqual(rec['last_run_number'], 2462)
        self.assertEqual(rec['last_success_at_utc'], '2026-12-16T09:28:37Z')
        self.assertEqual(rec['counts'], {'dispatched': 1, 'skipped': 0})
        self.assertEqual(rec['result_checked_at_utc'], '2026-12-16T13:30:00Z')

    def test_an_unreadable_api_says_unknown_rather_than_claiming_success(self):
        with open(self.centre, 'w', encoding='utf-8') as f:
            json.dump({'matches': []}, f)
        D._get = lambda url: {'_error': 'HTTPError: 500'}
        D.main(['--centre', self.centre, '--record', self.record_path, '--now', '2026-12-16T13:30:00Z', '--write'])
        with open(self.record_path, encoding='utf-8') as f:
            rec = json.load(f)
        self.assertEqual(rec['last_dispatch_result'], 'unknown')
        self.assertIn('500', rec['result_error'])


if __name__ == '__main__':
    unittest.main()
