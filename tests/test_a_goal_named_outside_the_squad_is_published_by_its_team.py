"""A goal whose scorer is in neither squad is not published as a name.

Measured on the served document 2026_12_10_17_45_ys_9752_ys_7758: goals[0] carried "محمد ابو فاني" at 60' for a
match whose own players lists do not contain him and whose source names 34' and 90+2. The squad is the full list in
`players`, never the predicted eleven: 1,988 of 2,098 named goals across 666 served documents are absent from the
predicted XI, because a substitute scores.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as b  # noqa: E402


def _doc(goals, home_names, away_names):
    return {'home_ar': 'طرابزون سبور', 'away_ar': 'يابلونك',
            'players': {'home': {'rows': [{'name_ar': n} for n in home_names]},
                        'away': {'rows': [{'name_ar': n} for n in away_names]}},
            'goals': goals}


class OffSquadGoal(unittest.TestCase):
    def test_a_name_in_neither_squad_falls_back_to_the_team_and_says_why(self):
        d = _doc([{'minute': 60, 'team': 'away', 'player_ar': 'محمد ابو فاني'}], ['أوناتشو'], ['فابينيو'])
        moved = b.drop_goals_named_outside_the_squad(d)
        self.assertEqual(len(moved), 1)
        g = d['goals'][0]
        self.assertEqual(g['player_ar'], 'هدف يابلونك')
        self.assertEqual(g['player_absent_reason'], 'player_not_in_squad')
        self.assertEqual(g['player_was'], 'محمد ابو فاني')
        self.assertEqual(d['counts']['goals_player_not_in_squad'], 1)

    def test_a_name_in_his_own_squad_is_untouched(self):
        d = _doc([{'minute': 34, 'team': 'home', 'player_ar': 'أوناتشو'}], ['أوناتشو'], ['فابينيو'])
        self.assertEqual(b.drop_goals_named_outside_the_squad(d), [])
        self.assertEqual(d['goals'][0]['player_ar'], 'أوناتشو')

    def test_a_name_in_the_other_squad_only_is_not_accepted(self):
        d = _doc([{'minute': 34, 'team': 'home', 'player_ar': 'فابينيو'}], ['أوناتشو'], ['فابينيو'])
        self.assertEqual(len(b.drop_goals_named_outside_the_squad(d)), 1)

    def test_a_team_fallback_already_written_is_left_alone(self):
        d = _doc([{'minute': 60, 'team': 'away', 'player_ar': 'هدف يابلونك'}], ['أوناتشو'], ['فابينيو'])
        self.assertEqual(b.drop_goals_named_outside_the_squad(d), [])

    def test_a_document_with_no_squads_is_not_touched(self):
        d = {'goals': [{'minute': 60, 'team': 'away', 'player_ar': 'اسم'}]}
        self.assertEqual(b.drop_goals_named_outside_the_squad(d), [])


if __name__ == '__main__':
    unittest.main()
