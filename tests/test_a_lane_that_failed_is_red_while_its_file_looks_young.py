"""A lane that failed is red even while its file still looks young enough to pass the age guard.

Owner 2026-12-15 02:26 Cairo: "رَن فشل في لاين بيكتب ملف بيغذّي الشاشة = أحمر ... الحارس لازم يبقى على الفشل والملف
مع بعض. لو واحد منهم بس، الصمت بيرجع." Measured that night: refresh-lineups failed every cycle on a `git add` of a
file the reset had deleted, and expected_lineups.json stood three days old while every other guard stayed green.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import lane_failure_guard as G  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 2, 30, tzinfo=dt.timezone.utc)
LANES = {'refresh-lineups.yml': {'files': ['expected_lineups.json'], 'interval_minutes': 15}}


def run(conclusion, number=1, status='completed'):
    return {'conclusion': conclusion, 'status': status, 'run_number': number}


def stamp(minutes_ago):
    return ('updated_at', NOW - dt.timedelta(minutes=minutes_ago))


class TheTwoSignalsTogether(unittest.TestCase):
    def judge(self, conclusions, age, interval=15):
        return G.judge(conclusions, age, interval)

    def test_a_failed_run_over_a_stale_file_is_red(self):
        state, why = self.judge(['failure'], 3 * 24 * 60)
        self.assertEqual(state, 'red')
        self.assertIn('old', why)

    def test_a_failed_run_over_a_fresh_file_is_only_a_warning(self):
        # one flake is not a broken lane, and a guard that reddens on one is ignored
        self.assertEqual(self.judge(['failure'], 10)[0], 'warn')

    def test_two_failures_in_a_row_are_red_even_with_a_fresh_file(self):
        state, why = self.judge(['failure', 'failure'], 10)
        self.assertEqual(state, 'red')
        self.assertIn('two runs', why)

    def test_a_stale_file_under_a_green_lane_is_a_warning_not_a_red(self):
        # the age guard owns that case; this one fails only when the lane also failed
        self.assertEqual(self.judge(['success'], 200)[0], 'warn')

    def test_a_green_lane_over_a_fresh_file_is_green(self):
        self.assertEqual(self.judge(['success'], 5)[0], 'green')

    def test_the_lineups_run_of_that_night_is_red(self):
        # run #2450: failure, and expected_lineups.json from 2026-12-12T22:54Z
        age = (NOW - dt.datetime(2026, 12, 12, 22, 54, tzinfo=dt.timezone.utc)).total_seconds() / 60
        self.assertEqual(self.judge(['failure'], age)[0], 'red')


class ACancelledRunIsTheQueueNotAFailure(unittest.TestCase):
    def test_a_cancelled_run_is_skipped_so_a_success_behind_it_is_the_newest(self):
        # GitHub cancels a pending run when a newer one arrives in the same concurrency group. Measured on the first
        # live run of this guard: refresh-match-details read "two runs in a row did not succeed (cancelled,
        # cancelled)" for doing what its own queue does.
        runs = [run('cancelled', number=394), run('cancelled', number=393), run('success', number=392)]
        self.assertEqual([r['run_number'] for r in G.completed(runs)], [392])

    def test_a_lane_whose_only_runs_are_cancelled_is_not_red_on_that_alone(self):
        stamps = {'refresh-lineups.yml': stamp(5)}
        rows = G.audit(LANES, {'refresh-lineups.yml': [run('cancelled')]}, stamps, NOW)
        self.assertEqual(rows[0][1], 'green')


class TheAuditReadsBoth(unittest.TestCase):
    def test_a_lane_with_no_completed_run_and_no_stamp_is_printed_not_crashed(self):
        rows = G.audit(LANES, {'refresh-lineups.yml': [run(None, status='in_progress')]}, {}, NOW)
        lane, state, why, row = rows[0]
        self.assertEqual(lane, 'refresh-lineups.yml')
        self.assertIsNone(row['conclusion'])
        self.assertIsNone(row['stamp'])

    def test_the_stamp_is_read_from_the_field_the_file_carries(self):
        doc = {'generated_at_utc': '2026-12-15T02:20:00Z'}
        field, at = G.stamp_of(doc)
        self.assertEqual(field, 'generated_at_utc')
        self.assertEqual(at, dt.datetime(2026, 12, 15, 2, 20, tzinfo=dt.timezone.utc))

    def test_a_file_with_no_readable_stamp_says_so_instead_of_guessing(self):
        self.assertEqual(G.stamp_of({'note': 'no clock here'}), (None, None))

    def test_the_red_row_carries_the_run_and_the_age_it_was_judged_on(self):
        stamps = {'refresh-lineups.yml': stamp(3 * 24 * 60)}
        rows = G.audit(LANES, {'refresh-lineups.yml': [run('failure', number=2450)]}, stamps, NOW)
        lane, state, why, row = rows[0]
        self.assertEqual(state, 'red')
        self.assertEqual(row['newest_run'], 2450)
        self.assertEqual(row['conclusion'], 'failure')
        self.assertEqual(row['limit_minutes'], 30)
        self.assertGreater(row['age_minutes'], 30)


if __name__ == '__main__':
    unittest.main()
