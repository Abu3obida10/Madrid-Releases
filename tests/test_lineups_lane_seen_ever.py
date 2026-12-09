"""Every side with an eleven carries the oldest sighting of its sheet, not only the overlay's four.

Owner 2026-12-09 13:47 Cairo (parent): measured on the lane's dataset, `first_seen_ever_utc` was present on 4 of 256
sides and those four were exactly the sides the SofaScore overlay writes; the published document carried it on 106 of
106. The overlay was the only writer. These pin the rule that replaces it: the lane stamps every side, the stamp is the
oldest sighting we hold, and a second build never moves it.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LANE = os.path.join(ROOT, 'scripts', 'lineups_lane')
sys.path.insert(0, LANE)

import seen_ledger  # noqa: E402


def src(name):
    with open(os.path.join(LANE, name), encoding='utf-8') as f:
        return f.read()


class TheEverStampOnlyGrows(unittest.TestCase):

    def test_a_side_seen_for_the_first_time_gets_the_sighting_it_has(self):
        seen, ever = {}, {}
        self.assertEqual(seen_ledger.stamp(seen, ever, 'k|home', 'T1'), 'T1')
        self.assertEqual(seen, {'k|home': 'T1'})
        self.assertEqual(ever, {'k|home': 'T1'})

    def test_a_later_build_does_not_move_the_oldest_sighting(self):
        seen, ever = {'k|home': 'T1'}, {'k|home': 'T1'}
        self.assertEqual(seen_ledger.stamp(seen, ever, 'k|home', 'T9'), 'T1')
        self.assertEqual(ever['k|home'], 'T1')

    def test_a_sheet_that_returns_keeps_its_history(self):
        # the current-sheet ledger was cleared when the sheet was withdrawn; the ever ledger was not
        seen, ever = {}, {'k|home': 'T1'}
        self.assertEqual(seen_ledger.stamp(seen, ever, 'k|home', 'T3'), 'T1')
        self.assertEqual(seen['k|home'], 'T3', 'the current sheet is dated by this sighting')
        self.assertEqual(ever['k|home'], 'T1', 'the oldest sighting is not rewritten')

    def test_a_new_side_inherits_the_sighting_the_builder_already_had(self):
        # a side already in `seen` before the ever ledger existed is stamped with that older time, never with now
        seen, ever = {'k|away': 'T0'}, {}
        self.assertEqual(seen_ledger.stamp(seen, ever, 'k|away', 'T5'), 'T0')


class TheBuilderWritesTheFieldOnEverySide(unittest.TestCase):

    def test_the_side_the_builder_returns_carries_both_stamps(self):
        body = src('build_dataset.py')
        self.assertIn('"first_seen_utc"', body)
        self.assertIn('"first_seen_ever_utc": ever_seen', body)
        self.assertIn('seen_ledger.stamp(', body)

    def test_the_ever_ledger_is_written_beside_the_seen_one(self):
        body = src('build_dataset.py')
        self.assertIn("EVER_PATH = '/tmp/lineups_seen_ever.json'", body)
        self.assertIn('json.dump(ever, open(EVER_PATH,', body)

    def test_the_ledger_is_imported_from_the_repo_not_the_work_directory(self):
        # a lane copy of a repo file goes stale; the rule lives in the tree
        body = src('build_dataset.py')
        self.assertIn("'scripts', 'lineups_lane'", body)


if __name__ == '__main__':
    unittest.main()
