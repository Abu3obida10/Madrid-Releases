"""`team_ar_previous` is a change notice, and a spelling is not a change.

2026-12-10: the Arabic scorer table writes `team_ar_previous` when a row's club moves, so the screen can
say the club changed. Three places wrote it, and none of them asked whether the two names were the same
club printed two ways - «الإتحاد» and «الاتحاد» are one club, and a row moving between those spellings
would have been published as a club change that never happened.

Measured on the file of 2026-12-10 before this guard: 0 of 838 scorer and assist rows carry
`team_ar_previous`, and the player->club cache holds exactly one pair that folds equal out of 280 entries
(`الإتحاد` / `الاتحاد`). So the number today is zero rows - this is a guard for the build where that one
pair flips, not a fix for a row on screen.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

WASLA, PLAIN = 'الإتحاد', 'الاتحاد'


class ASpellingIsNotAClubChange(unittest.TestCase):

    def test_the_one_pair_the_cache_carries_is_one_club(self):
        import build_league_scorers_ar as L
        self.assertTrue(L.spelling_only(WASLA, PLAIN))
        self.assertTrue(L.spelling_only('الأهلي', 'الاهلي'))
        self.assertTrue(L.spelling_only('العُماني', 'العماني'))

    def test_two_clubs_are_two_clubs(self):
        import build_league_scorers_ar as L
        self.assertFalse(L.spelling_only('الأهلي', 'الزمالك'))
        self.assertFalse(L.spelling_only('', PLAIN))
        self.assertFalse(L.spelling_only(None, PLAIN))

    def test_the_cache_refill_does_not_raise_a_change_notice_for_a_spelling(self):
        import build_league_scorers_ar as L
        name = 'محمد صلاح'
        row = {'player_ar': name, 'team_ar': PLAIN, 'team_ar_source': 'teams_cache'}
        moved = L.refill_club(row, {L.norm(name): WASLA})
        self.assertTrue(moved)
        self.assertEqual(row['team_ar'], WASLA)
        self.assertNotIn('team_ar_previous', row)

    def test_the_cache_refill_still_raises_it_for_a_real_move(self):
        import build_league_scorers_ar as L
        name = 'محمد صلاح'
        row = {'player_ar': name, 'team_ar': 'الأهلي', 'team_ar_source': 'teams_cache'}
        moved = L.refill_club(row, {L.norm(name): 'الزمالك'})
        self.assertTrue(moved)
        self.assertEqual(row['team_ar_previous'], 'الأهلي')

    def test_the_previous_row_is_not_flagged_when_only_the_spelling_moved(self):
        import build_league_scorers_ar as L
        row = {'team_ar': WASLA}
        L.note_previous_club(row, {'team_ar': PLAIN})
        self.assertNotIn('team_ar_previous', row)
        row = {'team_ar': 'الزمالك'}
        L.note_previous_club(row, {'team_ar': 'الأهلي'})
        self.assertEqual(row['team_ar_previous'], 'الأهلي')

    def test_the_resolver_path_that_fills_from_the_cache_is_covered_too(self):
        import build_league_scorers_ar as L
        name = 'محمد صلاح'
        row = {'player_ar': name}
        L.resolve_club(row, {'team_ar': PLAIN}, {L.norm(name): WASLA})
        self.assertEqual(row['team_ar'], WASLA)
        self.assertEqual(row['team_ar_source'], 'teams_cache')
        self.assertNotIn('team_ar_previous', row)


if __name__ == '__main__':
    unittest.main()
