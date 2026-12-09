"""One job, one deadline: each reading stage takes the smaller of its own cap and the time left before the job ends.

Owner 2026-12-09 (parent): the resolver had no time budget of its own, so the only thing that ended it was the job's
25 minute timeout, which killed it mid-work and left the fixes file half-written. The h2h builder's 900 seconds plus
a 700 second resolver was 1600 seconds of work inside a 1500 second job, so raising either cap only changed which
stage got cut. Both read one deadline now, and neither can outlive it.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import resolve_fotmob_ids as r  # noqa: E402
import build_match_h2h as h  # noqa: E402


class TheSharedDeadline(unittest.TestCase):

    def test_no_deadline_leaves_the_cap_alone(self):
        self.assertEqual(r.budget_seconds(700, env={}, clock=lambda: 1000), 700)

    def test_the_time_left_wins_when_it_is_smaller(self):
        self.assertEqual(r.budget_seconds(700, env={'MR_JOB_DEADLINE': '1300'}, clock=lambda: 1000), 300)

    def test_the_cap_wins_when_the_deadline_is_further_away(self):
        self.assertEqual(r.budget_seconds(700, env={'MR_JOB_DEADLINE': '5000'}, clock=lambda: 1000), 700)

    def test_a_passed_deadline_is_zero_not_negative(self):
        self.assertEqual(r.budget_seconds(700, env={'MR_JOB_DEADLINE': '900'}, clock=lambda: 1000), 0)

    def test_a_cap_of_zero_is_no_budget_even_with_time_left(self):
        self.assertEqual(r.budget_seconds(0, env={'MR_JOB_DEADLINE': '1300'}, clock=lambda: 1000), 0)

    def test_a_broken_deadline_is_not_a_crash(self):
        self.assertEqual(r.budget_seconds(700, env={'MR_JOB_DEADLINE': 'not-a-number'}, clock=lambda: 1000), 700)

    def test_an_empty_deadline_is_no_deadline(self):
        self.assertEqual(r.budget_seconds(700, env={'MR_JOB_DEADLINE': '  '}, clock=lambda: 1000), 700)

    def test_the_h2h_builder_reads_the_same_deadline(self):
        self.assertEqual(h.budget_seconds(600, env={'MR_JOB_DEADLINE': '1200'}, clock=lambda: 1000), 200)
        self.assertEqual(h.budget_seconds(600, env={}, clock=lambda: 1000), 600)


class TheStageDefaults(unittest.TestCase):

    def test_the_resolver_stops_itself_at_seven_hundred(self):
        self.assertEqual(r.RESOLVE_SECONDS, 700)

    def test_the_resolver_counts_what_it_deferred_instead_of_dropping_it(self):
        with open(os.path.join(HERE, '..', 'scripts', 'resolve_fotmob_ids.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('deferred %d, reason: %s', src)
        self.assertIn('--resolve-seconds', src)

    def test_the_h2h_stage_is_six_hundred_and_reads_the_deadline_before_it_starts(self):
        with open(os.path.join(HERE, '..', 'scripts', 'build_match_h2h.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('backfill_seconds = 600', src)
        self.assertIn('backfill_seconds = budget_seconds(backfill_seconds)\n    t0 = time.time()', src)


if __name__ == '__main__':
    unittest.main()
