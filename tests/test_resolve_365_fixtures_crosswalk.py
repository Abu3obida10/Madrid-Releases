#!/usr/bin/env python3
"""A team id the crosswalk proved is the identity, and a spelling is not.

Owner 2026-12-08 (parent 16:41): the name gate refused games the competition page was already carrying, because
365 writes "سيلتا فيجو" where the centre writes "سيلتا فيغو". The crosswalk maps a ys team id to a 365 competitor
id, so both sides matching by id at the fixture's own kickoff is proof. A side the crosswalk does not carry, or an
id it maps to two competitors, is never guessed.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import resolve_365_fixtures as r  # noqa: E402


def game(gid, start, home, away, home_id, away_id):
    return {'id': gid, 'startTime': start,
            'homeCompetitor': {'name': home, 'id': home_id},
            'awayCompetitor': {'name': away, 'id': away_id}}


class TheCrosswalkIsTheIdentity(unittest.TestCase):
    REC = {'match_key': '2026-12-10|17:45|ys:8592|ys:9910', 'home_ar': 'مارسيليا',
           'away_ar': 'سيلتا فيغو', 'kickoff_utc': '2026-12-10T17:45:00Z',
           'home_team_id': 8592, 'away_team_id': 9910}

    def setUp(self):
        self._saved = dict(r._CW)
        r._CW.clear()
        r._CW.update({'ys:8592': '469', 'ys:9910': '158'})

    def tearDown(self):
        r._CW.clear()
        r._CW.update(self._saved)

    def test_both_sides_by_id_at_the_kickoff_resolve_and_say_crosswalk(self):
        games = [game(7, '2026-12-10T19:45:00+02:00', 'أولمبيك مارسيليا', 'سيلتا فيجو', 469, 158)]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'resolved')
        self.assertEqual(out['game_365_id'], 7)
        self.assertEqual(out['identity'], 'crosswalk')
        self.assertEqual(out['identity_ids']['competitor_365_home'], '469')
        self.assertEqual(out['identity_ids']['competitor_365_away'], '158')

    def test_another_kickoff_is_not_the_fixture(self):
        games = [game(8, '2026-12-10T22:00:00+02:00', 'أولمبيك مارسيليا', 'سيلتا فيجو', 469, 158)]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertNotEqual(out.get('game_365_id'), 8)

    def test_a_side_the_crosswalk_does_not_carry_is_not_guessed(self):
        rec = dict(self.REC, home_team_id=999999)
        games = [game(9, '2026-12-10T19:45:00+02:00', 'أولمبيك مارسيليا', 'سيلتا فيجو', 469, 158)]
        out = r.match_one(rec, '573', 'competition page', None, games, None)
        # half a pair never decides: the identity is not the crosswalk. The fixture can still be resolved, but by
        # the shared comparison on the names at the kickoff, which is a route of its own (owner 2026-12-09).
        self.assertNotEqual(out.get('identity'), 'crosswalk')
        self.assertEqual(out.get('resolved_by'), 'exact_window')

    def test_half_a_pair_and_disagreeing_names_still_refuse(self):
        rec = dict(self.REC, home_team_id=999999)
        games = [game(9, '2026-12-10T19:45:00+02:00', 'أولمبيك مارسيليا', 'يوفنتوس', 469, 158)]
        out = r.match_one(rec, '573', 'competition page', None, games, None)
        self.assertEqual(out.get('state'), 'not_found')

    def test_two_games_for_the_same_pair_are_ambiguous(self):
        games = [game(10, '2026-12-10T19:45:00+02:00', 'أولمبيك مارسيليا', 'سيلتا فيجو', 469, 158),
                 game(11, '2026-12-10T19:45:00+02:00', 'أولمبيك مارسيليا', 'سيلتا فيجو', 469, 158)]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'ambiguous')
        self.assertEqual(out['identity'], 'crosswalk')

    def test_an_id_the_crosswalk_maps_twice_maps_to_nothing(self):
        r._CW.clear()
        r._CW.update({'ys:8592': None, 'ys:9910': '158'})
        home, away = r.crosswalk_competitors(self.REC)
        self.assertIsNone(home)
        self.assertEqual(away, '158')
