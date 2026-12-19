#!/usr/bin/env python3
"""A `names_unified` row is named by the player it belongs to, so the tables lane can publish.

2026-12-19 (parent 03:55): refresh-competition-tables refused its push on every run. The log of run 3799 at
02:00:06Z: "content guard: REFUSED - 1 file(s) hold a row list the guard cannot name ... competition_scorers.json
(rows:names_unified): 4 of 4 row(s) carry none of channel_id, match_key, ys_id, id, id_365, key, name, source,
version, file, sha256, path". The rows are {player_365_id, chosen, rule, variants}; `player_365_id` names the player,
it is stable across a rebuild, and a row that leaves is a player whose spellings were resolved away.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_content_not_lost as G


class TheSpellingRowsAreNamedByThePlayer(unittest.TestCase):
    def test_the_player_id_is_the_row_name(self):
        row = {'player_365_id': '39820', 'chosen': 'كيليان مبابي', 'rule': 'x', 'variants': {}}
        self.assertEqual(G.row_identity(row, 3, path='competition_scorers.json'), 'player_365_id=39820')

    def test_a_row_without_the_id_is_still_reported_as_unnamed(self):
        self.assertIn('row#', G.row_identity({'chosen': 'x'}, 3, path='competition_scorers.json'))


if __name__ == '__main__':
    unittest.main()
