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

    def test_the_gate_stops_a_centre_fire_inside_eight_minutes_of_the_last_run(self):
        script = step_script(PATH, 'Is a fixture inside the lineups window around now?')
        self.assertIn('"workflow_run"', script)
        self.assertIn('-lt 480', script)
        self.assertIn('count=0', script)
        # the recency exit happens before the window gate is asked
        self.assertLess(script.index('-lt 480'), script.index('lineups_near_kickoff.py'))

    def test_the_recency_check_ignores_the_run_asking(self):
        script = step_script(PATH, 'Is a fixture inside the lineups window around now?')
        self.assertIn('select(.id != ${{ github.run_id }})', script)

    def test_the_window_gate_still_decides_what_is_read(self):
        self.assertEqual(self.text.count("if: steps.gate.outputs.count != '0'"), 2)


if __name__ == '__main__':
    unittest.main()
