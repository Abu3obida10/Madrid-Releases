"""Two games that match equally well are separated by the competition, or refused.

Owner 2026-12-09: five fixtures on the lineups lane read `two games at that kickoff match equally well` - 0.92
against 0.92 - and the competition was the only thing left that could tell them apart. A tie the competition does
not separate is `tie_unresolved`, never a pick: a wrong match on the screen is worse than a missing one.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import fixture_match as F  # noqa: E402

KEY = '2026-12-08|20:00|ys:8563|ys:8637'


def row(comp='دوري المؤتمر الأوروبي'):
    return {'match_key': KEY, 'home_ar': 'كيرات', 'away_ar': 'كرايوفا', 'competition_ar': comp}


def game(gid, home, away, comp, start='2026-12-08T20:00:00Z'):
    return {'id': gid, 'startTime': start, 'competitionDisplayName': comp,
            'homeCompetitor': {'name': home}, 'awayCompetitor': {'name': away}}


class TheCompetitionBreaksATie(unittest.TestCase):
    def test_the_competition_separates_two_equally_good_games(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي'),
                 game(2, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'الدوري الأوروبي')]
        g, d = F.pick(row(), games)
        self.assertIsNotNone(g)
        self.assertEqual(d['resolved_by'], 'competition_tiebreak')
        self.assertEqual(g['id'], 1)

    def test_a_tie_the_competition_cannot_separate_is_refused(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي'),
                 game(2, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي')]
        g, d = F.pick(row(), games)
        self.assertIsNone(g)
        self.assertEqual(d['state'], F.TIE_UNRESOLVED)
        self.assertEqual(len(d['tie']), 2)

    def test_a_competition_nobody_can_compare_is_not_evidence(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', ''),
                 game(2, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', '')]
        g, d = F.pick(row(), games)
        self.assertIsNone(g)
        self.assertEqual(d['state'], F.TIE_UNRESOLVED)

    def test_a_clear_winner_needs_no_tiebreak(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي'),
                 game(2, 'ريال مدريد', 'برشلونة', 'الدوري الإسباني')]
        g, d = F.pick(row(), games)
        self.assertEqual(g['id'], 1)
        self.assertEqual(d['resolved_by'], 'names_at_kickoff')

    def test_a_single_game_inside_the_wide_window_is_the_same_game_and_says_the_difference(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي',
                      start='2026-12-08T20:30:00Z')]
        g, d = F.pick(row(), games)
        self.assertEqual(g['id'], 1)
        self.assertEqual(d['matched_by'], 'widened_window')
        self.assertEqual(d['kickoff_delta_minutes'], 30.0)

    def test_a_tight_match_is_never_upgraded_to_a_widened_one(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي',
                      start='2026-12-08T20:01:00Z')]
        g, d = F.pick(row(), games)
        self.assertEqual(d['matched_by'], 'tight_window')
        self.assertEqual(d['kickoff_delta_minutes'], 1.0)

    def test_two_games_in_the_wide_window_are_refused(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي',
                      start='2026-12-08T20:30:00Z'),
                 game(2, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي',
                      start='2026-12-08T20:20:00Z')]
        g, d = F.pick(row(), games)
        self.assertIsNone(g)
        self.assertEqual(d['state'], F.TIE_UNRESOLVED)

    def test_a_game_at_another_time_is_not_a_candidate(self):
        games = [game(1, 'كايرات ألماتي', 'أونيفرسيتاتيا كرايوفا', 'دوري المؤتمر الأوروبي',
                      start='2026-12-08T21:30:00Z')]
        g, d = F.pick(row(), games)
        self.assertIsNone(g)
        self.assertEqual(d['state'], F.NOT_FOUND)


if __name__ == '__main__':
    unittest.main()
