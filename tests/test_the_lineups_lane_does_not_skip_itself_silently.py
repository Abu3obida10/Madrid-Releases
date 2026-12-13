"""The lineups lane does not decide to do nothing from a place nobody can see.

Owner 2026-12-13 (parent 20:46Z): this workflow skipped its whole build when the last successful run was under eight
minutes old, and it read that age from the Actions API. Measured that evening: expected_lineups.json had not been
written for 21 hours while the lane reported success every few minutes, and not one of 164 fixtures had been read
inside the three hours before its own kickoff - so a lineup alert that only fires on a confirmed XI could only fire
after the match had started.

The rule is gone for an experiment: does the file move when the lane is allowed to reach its build? This test pins
that the skip is not in the file, so the experiment cannot be quietly undone by a re-add.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, '.github', 'workflows', 'refresh-lineups.yml')


class TheLaneDoesNotSkipItself(unittest.TestCase):
    def text(self):
        return open(WF, encoding='utf8').read()

    def test_no_eight_minute_skip_reads_the_run_history(self):
        src = self.text()
        self.assertNotIn('if [ "$age" -lt 480 ]', src,
                         'the lane skips its build from the Actions run history again: a decision taken where nobody sees it')
        self.assertNotIn('/runs?per_page=20&status=success', src,
                         'the lane reads the run list to decide whether to build again')

    def test_the_window_gate_still_decides(self):
        src = self.text()
        self.assertIn("steps.gate.outputs.count != '0'", src)
        self.assertIn('scripts/lineups_near_kickoff.py', src)

    def test_the_freeze_guard_still_runs_whatever_happened(self):
        src = self.text()
        i = src.index('scripts/guard_lineups_are_not_frozen.py')
        self.assertIn('if: always()', src[max(0, i - 400):i])


if __name__ == '__main__':
    unittest.main()
