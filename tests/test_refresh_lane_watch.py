"""The refresh-centre lane: is it running, and where did it break.

The signal is the lane's own run history, not the served file's stamp - a content stamp sits still through any quiet
period and would fire on a healthy night. Every test builds its own run list; none calls the API.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import refresh_lane_watch as W  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 18, 30, 0, tzinfo=dt.timezone.utc)


def run(at, conclusion, status='completed', rid=None):
    return {'id': rid or abs(hash(at + str(conclusion))) % 10 ** 9, 'created_at': at,
            'status': status, 'conclusion': conclusion}


class TheHistorySaysWhetherTheLaneIsRunning(unittest.TestCase):
    def test_a_success_a_minute_ago_is_running(self):
        ok, message = W.verdict(W.summarise([run('2026-12-09T18:29:00Z', 'success')]), NOW)
        self.assertTrue(ok, message)
        self.assertIn('1 minutes ago', message)

    def test_two_failures_in_a_row_is_stopped_whatever_the_last_success_says(self):
        runs = [run('2026-12-09T18:29:00Z', 'failure'), run('2026-12-09T18:28:00Z', 'failure'),
                run('2026-12-09T18:27:00Z', 'success')]
        ok, message = W.verdict(W.summarise(runs), NOW)
        self.assertFalse(ok, message)
        self.assertIn('failed 2 runs in a row', message)

    def test_one_failure_is_transient_and_does_not_fail_the_check(self):
        runs = [run('2026-12-09T18:29:00Z', 'failure'), run('2026-12-09T18:28:00Z', 'success')]
        ok, message = W.verdict(W.summarise(runs), NOW)
        self.assertTrue(ok, message)

    def test_a_skipped_fire_does_not_break_a_failure_streak(self):
        runs = [run('2026-12-09T18:29:00Z', 'failure'), run('2026-12-09T18:28:00Z', 'skipped'),
                run('2026-12-09T18:27:00Z', 'failure')]
        ok, message = W.verdict(W.summarise(runs), NOW)
        self.assertFalse(ok, message)
        self.assertIn('failed 2 runs in a row', message)

    def test_a_run_in_flight_has_not_failed_yet(self):
        runs = [run('2026-12-09T18:29:30Z', None, status='in_progress'), run('2026-12-09T18:29:00Z', 'failure'),
                run('2026-12-09T18:20:00Z', 'success')]
        summary = W.summarise(runs)
        self.assertEqual(summary['consecutive_failures'], 0)
        self.assertTrue(W.verdict(summary, NOW)[0])

    def test_no_success_inside_the_window_is_a_failure(self):
        runs = [run('2026-12-09T18:29:00Z', 'failure'), run('2026-12-09T18:28:00Z', 'success'),
                run('2026-12-09T17:00:00Z', 'failure')]
        # the streak is one, but the last success is 2 minutes old, so this one is running
        self.assertTrue(W.verdict(W.summarise(runs), NOW)[0])
        ok, message = W.verdict(W.summarise([run('2026-12-09T17:00:00Z', 'failure')]), NOW)
        self.assertFalse(ok, message)
        self.assertIn('no successful run', message)

    def test_a_stale_success_is_a_stopped_lane(self):
        runs = [run('2026-12-09T18:29:00Z', 'failure'), run('2026-12-09T18:00:00Z', 'success')]
        ok, message = W.verdict(W.summarise(runs), NOW, max_age_min=15)
        self.assertFalse(ok, message)
        self.assertIn('last succeeded 30 minutes ago', message)


if __name__ == '__main__':
    unittest.main()
