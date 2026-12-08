"""The eight-minute gate of refresh-lineups looks at runs that built, not at runs that exited at the gate.

Owner 2026-12-08 (parent 12:40Z): any successful run counted as the last run, and a run that exits at the gate is a
successful run. Every centre-triggered fire therefore saw a run three minutes old and exited, and nothing built for
the rest of the morning: expected_lineups.json stood at 2026-12-07T20:41Z for sixteen hours.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-lineups.yml'), encoding='utf8').read()
GATE = TEXT.split('- name: Is a fixture inside the lineups window around now?', 1)[1].split('- name:', 1)[0]


class GateCountsBuiltRuns(unittest.TestCase):
    def test_the_last_run_is_the_last_one_whose_build_step_succeeded(self):
        self.assertIn('startswith("Read those XIs")', GATE)
        self.assertIn('[ "$built" = "success" ]', GATE)

    def test_a_plain_successful_run_is_no_longer_the_clock(self):
        self.assertNotIn("[0].created_at", GATE)

    def test_the_build_step_the_gate_looks_for_exists_under_that_name(self):
        self.assertIn('- name: Read those XIs', TEXT)


if __name__ == '__main__':
    unittest.main()
