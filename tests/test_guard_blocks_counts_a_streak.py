"""The guard-blocks lane's counter says "blocking" only when the failures are the same step, in a row.

The lane exists because a guard that fails in the same place three times in a row is not protecting a mistake, it is
preventing work (owner 2026-12-13). The number it publishes is read on /debug to tell "a source is down" from "a guard
is holding the door shut", so the decision that produces it - how many identical failures in a row - is the thing to
test. `lane_report` reads the Actions API, so the read and the per-run failing step are stood in for here and the
counting is exercised on its own.
"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import record_guard_blocks as R  # noqa: E402


def runs(*conclusions):
    """Newest first, the order the API returns them in."""
    return [{'id': 100 + i, 'conclusion': c, 'created_at': '2026-12-13T0%d:00:00Z' % i}
            for i, c in enumerate(conclusions)]


class TheStreakIsWhatMakesALaneBlocking(unittest.TestCase):
    def report(self, conclusions, step='Unit tests'):
        with mock.patch.object(R, 'get', return_value={'workflow_runs': runs(*conclusions)}), \
                mock.patch.object(R, 'failed_step', return_value=step):
            return R.lane_report({'id': 7})

    def test_three_identical_failures_in_a_row_are_blocking(self):
        got = self.report(['failure', 'failure', 'failure', 'success'])
        self.assertEqual(got['consecutive_failures'], 3)
        self.assertEqual(got['step'], 'Unit tests')
        self.assertTrue(got['blocking'])

    def test_a_lane_whose_last_run_passed_is_not_blocking(self):
        """The whole point: six red runs yesterday are history once the lane runs green."""
        got = self.report(['success', 'failure', 'failure', 'failure'])
        self.assertEqual(got['consecutive_failures'], 0)
        self.assertFalse(got['blocking'])

    def test_two_failures_at_the_same_step_are_not_yet_blocking(self):
        got = self.report(['failure', 'failure', 'success'])
        self.assertEqual(got['consecutive_failures'], 2)
        self.assertFalse(got['blocking'])

    def test_failures_at_different_steps_are_not_one_blocking_guard(self):
        """A lane that fails in three different places is broken in three places, not held shut by one guard."""
        with mock.patch.object(R, 'get', return_value={'workflow_runs': runs('failure', 'failure', 'failure')}), \
                mock.patch.object(R, 'failed_step', side_effect=['Build', 'Unit tests', 'Build']):
            got = R.lane_report({'id': 7})
        self.assertEqual(got['consecutive_failures'], 1)
        self.assertEqual(got['step'], 'Build')
        self.assertFalse(got['blocking'])

    def test_the_window_is_counted_so_a_number_nobody_prints_cannot_hide(self):
        got = self.report(['failure', 'failure', 'failure'])
        self.assertEqual(got['runs_read'], 3)
        self.assertEqual(got['first_failed_at'], '2026-12-13T02:00:00Z')
        self.assertEqual(got['last_failed_at'], '2026-12-13T00:00:00Z')

    def test_an_api_error_is_reported_as_an_error_not_as_a_clean_lane(self):
        import urllib.error
        with mock.patch.object(R, 'get', side_effect=urllib.error.HTTPError('u', 403, 'forbidden', {}, None)):
            got = R.lane_report({'id': 7})
        self.assertEqual(got, {'error': 'runs_HTTPError'})

    def test_no_completed_runs_is_zero_runs_read_and_not_blocking(self):
        # the API leaves `conclusion` null while a run is queued or running; it never puts the status there
        with mock.patch.object(R, 'get', return_value={'workflow_runs': runs(None, None)}):
            got = R.lane_report({'id': 7})
        self.assertEqual(got['runs_read'], 0)
        self.assertFalse(got['blocking'])


if __name__ == '__main__':
    unittest.main()
