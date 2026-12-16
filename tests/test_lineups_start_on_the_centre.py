"""refresh-lineups also starts when refresh-centre finishes, and the recency gate keeps that cheap.

2026-12-08: the */15 cron fired about hourly (no run between 08:53Z and 09:47Z). A finished centre run is a trigger the
repo already uses for the competition tables.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
from workflow_steps import step_script  # noqa: E402

PATH = os.path.join(ROOT, '.github', 'workflows', 'refresh-lineups.yml')


class StartsOnTheCentre(unittest.TestCase):
    def setUp(self):
        self.text = open(PATH, encoding='utf-8').read()

    def test_a_finished_centre_run_starts_the_lane_and_the_cron_stays(self):
        self.assertIn('workflow_run:\n    workflows: [refresh-centre]\n    types: [completed]', self.text)
        self.assertIn("cron: '*/15 * * * *'", self.text)

    def test_the_centre_fire_and_the_cron_fire_do_not_cancel_each_other(self):
        """The reason the trigger was removed on 2026-12-13, fixed instead of avoided.

        `cancel-in-progress: false` does not protect a PENDING run: GitHub cancels it the moment a
        newer run queues in the same group (49137157520 went 21 s after queueing, and the run that
        replaced it 2 minutes later). One group per event means the two triggers cannot cancel each
        other, which is the only thing the single group was buying.
        """
        self.assertIn('group: lineups-near-kickoff-${{ github.event_name }}', self.text)

    def test_the_time_gate_is_gone_and_the_test_says_why(self):
        """The eight-minute gate reported success for 21 hours while the file was not written.

        On 2026-12-13 it skipped the whole lane when the last successful run was under eight minutes
        old, read from the Actions API. Measured that evening: expected_lineups.json had not been
        written for 21 hours while the lane reported success every few minutes, and not one of 164
        fixtures had been read inside the three hours before its own kickoff. It is not coming back:
        a fire with nothing to read exits on the window gate, which decides on fixtures, not on how
        long ago the lane last said something.
        """
        script = step_script(PATH, 'Is a fixture inside the lineups window around now?')
        self.assertNotIn('-lt 480', script)

    def test_the_window_gate_still_decides_what_is_read(self):
        self.assertEqual(self.text.count("if: steps.gate.outputs.count != '0'"), 2)


if __name__ == '__main__':
    unittest.main()
