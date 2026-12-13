"""The convention that a lane records its steps is enforced, not assumed.

Owner 2026-12-13 (parent 21:10Z): data/lane_steps/ held 13 files, all from one lane. refresh-lineups recorded
nothing, so a lane that skipped its build for 21 hours while reporting success left no trace, and the file it owns
stood still with nobody able to say whether the lane had run at all.

The guard answers the question statically: which workflows run a script, and which of those record a step. It fails
for the lanes REQUIRED names and prints the rest as a count, so the list can grow without the guard going red for
every lane that has not been converted yet.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_every_lane_records_its_steps as G  # noqa: E402


class EveryLaneRecordsItsSteps(unittest.TestCase):
    def test_the_required_lanes_record(self):
        found = G.lanes()
        for lane in G.REQUIRED:
            self.assertIn(lane, found, '%s is required and is not a workflow' % lane)
            self.assertTrue(found[lane]['records'], '%s is required to record its steps and does not' % lane)

    def test_the_guard_passes_on_this_tree(self):
        self.assertEqual(0, G.main())

    def test_it_is_wired_into_a_lane_that_runs(self):
        src = open(os.path.join(ROOT, '.github', 'workflows', 'guards.yml'), encoding='utf8').read()
        self.assertIn('scripts/guard_every_lane_records_its_steps.py', src)

    def test_the_lineups_gate_writes_its_decision(self):
        wf = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-lineups.yml'), encoding='utf8').read()
        self.assertIn('record_lane_step.py --step refresh_lineups_gate', wf)
        self.assertIn('data/lane_steps/refresh_lineups_gate.json', wf)


if __name__ == '__main__':
    unittest.main()
