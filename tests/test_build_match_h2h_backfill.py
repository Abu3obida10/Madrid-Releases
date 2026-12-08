"""The h2h backfill reads the whole queue in one run, not ten a cycle.

Owner 2026-12-08 (parent 16:53): ten fixtures a cycle against a queue of 260 is a drip, not a rate. Measured on the
source: 30 real pages, 30x HTTP 200, 0.48s mean, ~1s per fixture with the 0.5s gap, no 429 and no 403. These tests
hold the three things that make one run safe: the cap is a number the caller sets, the window reaches fixtures the
30-day floor could not see, and a time budget stops the step instead of leaving a read half-done.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', 'scripts', 'build_match_h2h.py')


def source():
    with open(SRC, encoding='utf-8') as f:
        return f.read()


class BackfillContract(unittest.TestCase):
    def test_the_cap_is_a_caller_set_number_and_not_ten(self):
        s = source()
        self.assertIn("backfill_limit = 400", s)
        self.assertIn("'--backfill-limit'", s)
        self.assertIn('backfill[:backfill_limit]', s)
        # the old drip: a literal ten on both the print and the slice
        self.assertNotIn('min(len(backfill), 10)', s)
        self.assertNotIn('backfill[:10]', s)

    def test_the_window_is_wider_than_thirty_days(self):
        s = source()
        self.assertIn('backfill_days * 86400', s)
        self.assertIn("backfill_days = 400", s)

    def test_a_spent_budget_defers_a_fixture_instead_of_inventing_it(self):
        s = source()
        self.assertIn('backfill_deferred', s)
        self.assertIn('time.time() - t0 > backfill_seconds', s)
        # the deferral must skip the fixture, never write a row for it
        block = s[s.index('backfill_deferred'):]
        block = block[:block.index('continue') + len('continue')]
        self.assertNotIn("built[key]", block)

    def test_the_politeness_gap_is_kept(self):
        self.assertIn('time.sleep(0.5)', source())


WF = os.path.join(HERE, '..', '.github', 'workflows', 'refresh-match-details.yml')


def workflow():
    with open(WF, encoding='utf-8') as f:
        return f.read()


class TheRunThatReadsIt(unittest.TestCase):
    """A builder nothing runs is a file that never moves: match_h2h.json sat at 05:28Z all day."""

    def test_the_details_cycle_runs_the_h2h_builder(self):
        w = workflow()
        self.assertIn('python3 scripts/build_match_h2h.py --write', w)

    def test_the_step_is_before_the_details_build(self):
        w = workflow()
        self.assertLess(w.index('build_match_h2h.py --write'), w.index('build_match_details_feed.py --write'),
                        'the index must read the meetings this run just wrote, not the last cycle\'s')

    def test_a_failing_builder_fails_the_run(self):
        w = workflow()
        line = [ln for ln in w.splitlines() if 'build_match_h2h.py --write' in ln][0]
        self.assertNotIn('|| true', line)
        self.assertNotIn('|| echo', line)
        # comments in this file discuss the defect; a command line must not carry it
        code = [ln for ln in w.splitlines() if not ln.strip().startswith('#')]
        self.assertFalse([ln for ln in code if 'continue-on-error' in ln])

    def test_the_file_it_writes_is_kept_and_committed(self):
        w = workflow()
        keep = [ln for ln in w.splitlines() if ln.strip().startswith('KEEP=')][0]
        self.assertIn('match_h2h.json', keep)
        add = [ln for ln in w.splitlines() if 'git add ' in ln][0]
        self.assertIn('match_h2h.json', add)

    def test_the_number_is_printed_before_and_after(self):
        s = source()
        self.assertIn('H2H_MEETINGS fixtures_with_meetings before=%d after=%d', s)
        self.assertIn("counts['fixtures_with_meetings_before'] = meetings_before", s)
        self.assertIn("counts['fixtures_with_meetings_after']", s)
