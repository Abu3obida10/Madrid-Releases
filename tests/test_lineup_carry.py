"""A match that disappeared from the source's listing stays bound to the game id that produced its XI."""
import os
import sys
import unittest

# the module lives in scripts/, and a test that only imports by bare name passes under one runner and fails under
# the next: `python3 -m unittest tests.test_lineup_carry` from the repo root could not find it at all.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import lineup_carry  # noqa: E402

SIDE = {"starters": [{"player_id": 1, "position": "GK"}]}


class Carry(unittest.TestCase):
    def test_a_row_that_carried_a_lineup_is_carried(self):
        doc = {"fixtures": [{"match_key": "k", "game_365_id": 4828410, "home": SIDE, "away": {}}]}
        self.assertEqual(list(lineup_carry.carry_index(doc)), ["k"])
        self.assertEqual(lineup_carry.carried(lineup_carry.carry_index(doc)["k"])[0], 4828410)

    def test_a_row_with_no_lineup_is_not_carried(self):
        doc = {"fixtures": [{"match_key": "k", "game_365_id": 4828410, "home": {}, "away": {}}]}
        self.assertEqual(lineup_carry.carry_index(doc), {})

    def test_a_row_with_no_game_id_is_not_carried(self):
        doc = {"fixtures": [{"match_key": "k", "home": SIDE}]}
        self.assertEqual(lineup_carry.carry_index(doc), {})

    def test_an_empty_previous_document_carries_nothing(self):
        self.assertEqual(lineup_carry.carry_index({}), {})
        self.assertEqual(lineup_carry.carry_index(None), {})

    def test_a_row_with_no_game_id_is_not_carried_and_does_not_raise(self):
        self.assertIsNone(lineup_carry.carried({}))
        self.assertIsNone(lineup_carry.carried({'match_key': 'k', 'home': SIDE}))
        self.assertIsNone(lineup_carry.carried(None))

    def test_the_reason_is_named(self):
        self.assertEqual(lineup_carry.REASON, 'carried_from_previous_build')


if __name__ == '__main__':
    unittest.main()
