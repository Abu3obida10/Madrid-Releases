#!/usr/bin/env python3
"""An id is accepted when the source itself names the same fixture, and refused when it does not.

Owner 2026-12-08 (parent 16:36): 140 followed fixtures came back `not_found` while the game sat on the competition
page, because 365 writes "أولمبيك مارسيليا" where the centre writes "مارسيليا". At the fixture's own kickoff one
side named exactly is enough, because a club cannot play two matches at the same instant; anything looser, or two
candidates, is still a refusal.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import resolve_365_fixtures as r  # noqa: E402


def game(gid, start, home, away):
    return {'id': gid, 'startTime': start,
            'homeCompetitor': {'name': home}, 'awayCompetitor': {'name': away}}


class TheSourceHasToNameTheSameFixture(unittest.TestCase):
    REC = {'match_key': '2026-12-10|17:45|ys:8592|ys:9910', 'home_ar': 'مارسيليا',
           'away_ar': 'سيلتا فيغو', 'kickoff_utc': '2026-12-10T17:45:00Z'}

    def test_both_names_close_resolves(self):
        games = [game(1, '2026-12-10T19:45:00+02:00', 'مارسيليا', 'سيلتا فيغو')]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'resolved')
        self.assertEqual(out['game_365_id'], 1)

    def test_a_longer_name_at_the_kickoff_resolves_by_the_shared_comparison(self):
        """«أولمبيك مارسيليا» against «مارسيليا» is 0.93 on both names - over the floor, so the shared comparison
        decides it at the tight window and the lane records that instead of scoring it itself."""
        games = [game(2, '2026-12-10T19:45:00+02:00', 'أولمبيك مارسيليا', 'سيلتا فيغو')]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'resolved')
        self.assertEqual(out['game_365_id'], 2)
        self.assertEqual(out['resolved_by'], 'exact_window')

    def test_another_day_is_not_the_fixture(self):
        games = [game(3, '2026-12-11T19:45:00+02:00', 'مارسيليا', 'سيلتا فيغو')]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'not_found')

    def test_another_hour_on_the_same_day_is_the_fixture_and_records_the_difference(self):
        """Owner 2026-12-08: the kickoff is an attribute of the fixture, the day is its identity."""
        games = [game(3, '2026-12-10T22:00:00+02:00', 'مارسيليا', 'سيلتا فيغو')]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'resolved')
        self.assertEqual(out['resolved_by'], 'widened_day')
        self.assertEqual(out['kickoff_delta_s'], 8100)

    def test_an_unrecognisable_side_is_not_accepted(self):
        games = [game(4, '2026-12-10T19:45:00+02:00', 'مارسيليا', 'يوفنتوس')]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'not_found')

    def test_two_games_at_the_same_kickoff_are_ambiguous(self):
        games = [game(5, '2026-12-10T19:45:00+02:00', 'مارسيليا', 'سيلتا فيغو'),
                 game(6, '2026-12-10T19:45:00+02:00', 'مارسيليا', 'سيلتا فيغو')]
        out = r.match_one(self.REC, '573', 'competition page', None, games, None)
        self.assertEqual(out['state'], 'ambiguous')
