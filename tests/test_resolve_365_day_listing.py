#!/usr/bin/env python3
"""A club name is read as words, and a fixture the club search could not name is read from the day's listing.

Owner 2026-12-09 (parent 00:48): three followed fixtures were written `not_found` with the game sitting in the
day's own listing. The club search answers with nothing for a short transliteration («كيرات» for «كايرات ألماتي»),
and `sim()` compared characters, so the game could never clear NAME_FLOOR. The comparison now reads the words,
and a fixture whose club route named no club is read from the listing before `not_found` is written.

Every gate is unchanged: the kickoff inside a minute, two candidates still a refusal, and no row resolved whose
time differs from the fixture's.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import resolve_365_fixtures as r  # noqa: E402

# the six names the club search could not name, measured on the live listing on 2026-12-09
SHORT_NAMES = [
    ('كيرات', 'كايرات ألماتي'),
    ('كرايوفا', 'أونيفرسيتاتيا كرايوفا'),
    ('ميالبي', 'ميالبو سولفسبورج'),
    ('بافوس', 'أيه.أي. بافوس'),
    ('هارتس', 'هارت اوف ميدلوثيان'),
    ('بوراك', 'بوراك بانيالوكا'),
]


def rec(key='2026-12-10|15:30|ys:8037|ys:480286', home='كيرات', away='كرايوفا',
        comp='دوري المؤتمر الأوروبي'):
    return {'match_key': key, 'home_ar': home, 'away_ar': away, 'competition_ar': comp}


def game(gid, start, home, away, comp='دوري المؤتمر الأوروبي'):
    return {'id': gid, 'startTime': start, 'competitionDisplayName': comp,
            'homeCompetitor': {'id': gid * 10 + 1, 'name': home},
            'awayCompetitor': {'id': gid * 10 + 2, 'name': away}}


class ClubNameIsReadAsWords(unittest.TestCase):
    def test_a_short_transliteration_clears_the_floor(self):
        for short, printed in SHORT_NAMES:
            with self.subTest(name=short):
                self.assertLess(r.sim(short, printed), r.NAME_FLOOR)
                self.assertGreaterEqual(r.team_name_sim(short, printed), r.NAME_FLOOR)

    def test_a_different_club_still_scores_low(self):
        self.assertLess(r.team_name_sim('كيرات', 'ريال مدريد'), r.NAME_FLOOR)


class TheDayListingDecides(unittest.TestCase):
    def test_the_game_at_the_kickoff_is_resolved_and_the_decision_is_recorded(self):
        g = game(4828869, '2026-12-10T15:30:00Z', 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا')
        out = r.match_one(rec(), None, None, None, [g], None, names_read_words=True)
        self.assertEqual(out.get('state'), 'resolved')
        self.assertEqual(out.get('game_365_id'), 4828869)
        self.assertEqual(out.get('resolved_by'), 'exact_window')
        self.assertGreaterEqual(out.get('score'), r.NAME_FLOOR)
        self.assertEqual(out.get('comp'), 1.0)
        self.assertFalse(out.get('comp_unknown'))

    def test_a_zero_comp_from_a_missing_name_says_so(self):
        # the centre row carries no competition name: the zero is "nothing to compare", not "different"
        g = game(4828869, '2026-12-10T15:30:00Z', 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا')
        out = r.match_one(rec(comp=None), None, None, None, [g], None, names_read_words=True)
        self.assertEqual(out.get('state'), 'resolved')
        self.assertEqual(out.get('comp'), 0.0)
        self.assertTrue(out.get('comp_unknown'))

    def test_the_flag_no_longer_changes_the_answer(self):
        """There is one comparison now: the character ratio this lane used to keep for the routes that predate the
        day listing is gone, so the same call with and without the flag answers the same thing."""
        g = game(4828869, '2026-12-10T15:30:00Z', 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا')
        with_flag = r.match_one(rec(), None, None, None, [g], None, names_read_words=True)
        without = r.match_one(rec(), None, None, None, [g], None)
        self.assertEqual(with_flag.get('state'), without.get('state'))
        self.assertEqual(with_flag.get('game_365_id'), without.get('game_365_id'))

    def test_a_game_at_another_time_is_never_accepted(self):
        g = game(1, '2026-12-10T16:30:00Z', 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا')
        out = r.match_one(rec(), None, None, None, [g], None, names_read_words=True)
        self.assertEqual(out.get('state'), 'not_found')

    def test_two_games_at_the_kickoff_are_a_refusal(self):
        games = [game(1, '2026-12-10T15:30:00Z', 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا'),
                 game(2, '2026-12-10T15:30:30Z', 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا')]
        out = r.match_one(rec(), None, None, None, games, None, names_read_words=True)
        self.assertEqual(out.get('state'), 'ambiguous')
        self.assertEqual(len(out.get('candidates') or []), 2)


class WhenTheDayListingIsRead(unittest.TestCase):
    def test_only_a_fixture_whose_club_search_named_nothing(self):
        self.assertTrue(r.needs_day_listing({'state': 'not_found', 'club_route': 'no_club_named'}))
        self.assertFalse(r.needs_day_listing({'state': 'not_found', 'club_route': 'no_club_games'}))
        self.assertFalse(r.needs_day_listing({'state': 'resolved', 'club_route': 'no_club_named'}))
        self.assertFalse(r.needs_day_listing({}))

    def test_the_listing_is_read_by_the_cairo_day(self):
        self.assertEqual(r.cairo_day(rec('2026-12-10|22:30|ys:1|ys:2')), '2026-12-11')
        self.assertEqual(r.cairo_day(rec('2026-12-10|15:30|ys:1|ys:2')), '2026-12-10')


if __name__ == '__main__':
    unittest.main()
