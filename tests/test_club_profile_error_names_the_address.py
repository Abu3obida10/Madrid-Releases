"""A page that carries no team is not the same failure as a page that carries no profile.

`page_carried_nothing` was written for both. On the 2026-12-10T05:07:48Z build all 32 clubs missing from
`club_profile/index.json` carried it, and every one of them had been asked for by an id that is not a FotMob
team id: the 32 exist only in `lineups_index.json`, which carries no FotMob id, so the builder asked
`fotmob.com/teams/<the id the fixture keys on>/overview` and the site answered 200 with its own shell.
The two readings send the next person to different places - fix the address, or go back to the source - so
the reason has to say which one happened.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_club_profile as B


class TheReasonNamesTheAddress(unittest.TestCase):
    def setUp(self):
        self._fetch = B.fetch
        # a page that answers and carries no team: what fotmob.com returns for an id that names none
        B.fetch = lambda url, name, refresh=False: {}

    def tearDown(self):
        B.fetch = self._fetch

    def test_an_id_that_is_not_a_fotmob_id_says_so(self):
        team_id, entry, err = B.build_one(135, 135, from_fotmob=False)
        self.assertIsNone(entry)
        self.assertEqual(err, 'no_fotmob_id')

    def test_a_fotmob_page_that_carries_no_profile_keeps_the_source_reason(self):
        team_id, entry, err = B.build_one(10345, 10345, from_fotmob=True)
        self.assertIsNone(entry)
        self.assertEqual(err, 'page_carried_nothing')

    def test_a_page_that_carries_a_profile_is_an_entry_not_a_reason(self):
        B.fetch = lambda url, name, refresh=False: {'parsed': {'city': 'Barcelona'}, 'read_at_utc': 't'}
        team_id, entry, err = B.build_one(10, 10, from_fotmob=False)
        self.assertIsNone(err)
        self.assertEqual(entry['city'], 'Barcelona')


class TheIdSaysWhereItCameFrom(unittest.TestCase):
    def test_a_centre_row_with_a_fotmob_id_is_marked_and_a_lineup_row_is_not(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as f:
            json.dump({'matches': [{'home_team_id': 10, 'home_fotmob_id': 999,
                                    'away_team_id': 20, 'away_fotmob_id': None}]}, f)
        with open(os.path.join(tmp, 'lineups_index.json'), 'w', encoding='utf-8') as f:
            json.dump({'matches': {'k': {'home_team_id': 30, 'away_team_id': 40}}}, f)
        old = B.ROOT
        B.ROOT = tmp
        try:
            ids, from_fotmob = B.team_ids()
        finally:
            B.ROOT = old
        self.assertEqual(ids, {10: 999, 20: 20, 30: 30, 40: 40})
        self.assertEqual(from_fotmob, {10})


if __name__ == '__main__':
    unittest.main()
