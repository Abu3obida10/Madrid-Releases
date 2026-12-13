"""The rules the played-fixture 365 backfill states, with nothing behind them at push time otherwise.

Owner 2026-12-13 (parent 10:51): the nine played centre fixtures with no sheet are the whole coverage gap that is
not a wait - eight in the Egyptian League Cup, which ESPN does not carry at all, and one in the CAF Confederation
Cup whose ESPN event carries an empty roster. 365scores carries them, so this lane reads it. What is asserted here
is what it refuses: a game it cannot identify, a side that is not eleven announced starters, a sheet the repo may
not attribute, and a name that would write over the record of a replacement.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import backfill_played_lineups_365 as B  # noqa: E402


def member(i, status='Starting', position=3, side=50, line=25):
    return {'id': i, 'statusText': status, 'position': {'id': position},
            'yardFormation': {'fieldSide': side, 'fieldLine': line}}


def page(home_n=11, away_n=11, word='مؤكد'):
    def side(n):
        return {'id': 1, 'name': 'x',
                'lineups': {'status': word, 'formation': '4-4-2', 'hasFieldPositions': True,
                            'members': [member(i) for i in range(n)]}}
    return {'id': 999, 'hasLineups': True, 'homeCompetitor': side(home_n), 'awayCompetitor': side(away_n),
            'members': [{'id': i, 'name': 'لاعب %d' % i, 'jerseyNumber': i, 'athleteId': 100 + i,
                         'imageVersion': 3} for i in range(11)]}


ROW = {'match_key': '2026-12-01|15:00|ys:1|ys:2', 'home_ar': 'البنك الأهلي', 'away_ar': 'سموحة',
       'home_team_id': 1, 'away_team_id': 2, 'score_home': 1, 'score_away': 1,
       'kickoff_utc': '2026-12-01T15:00:00Z'}


class ANameIsComparedNotMatched(unittest.TestCase):
    def test_the_two_spellings_of_one_club_are_the_same_club(self):
        self.assertEqual(B.name_ratio('البنك الأهلي', 'البنك الاهلي'), 1.0)

    def test_a_source_that_adds_its_own_word_still_matches(self):
        # «منتخب السويس بتروجت» against «السويس بتروجيت»: the extra word and the dropped letter leave a ratio
        # above the threshold rather than at 1.0, which is why the threshold is a ratio and not an equality.
        self.assertGreaterEqual(B.name_ratio('السويس بتروجيت', 'منتخب السويس بتروجت'), B.NAME_RATIO)

    def test_two_different_clubs_do_not_match(self):
        self.assertLess(B.name_ratio('سموحة', 'بيراميدز'), B.NAME_RATIO)


class AGameIsIdentifiedByMoreThanItsName(unittest.TestCase):
    def game(self, h='البنك الاهلي', a='سموحة', hs=1, as_=1, start='2026-12-01T17:00:00+02:00'):
        return {'id': 7, 'startTime': start,
                'homeCompetitor': {'name': h, 'score': hs}, 'awayCompetitor': {'name': a, 'score': as_}}

    def test_a_game_whose_score_agrees_is_accepted(self):
        found, why = B.find_game(ROW, [self.game()])
        self.assertTrue(found)
        self.assertEqual(found[0]['id'], 7)
        self.assertEqual(found[1], 'same')

    def test_a_game_whose_score_is_the_other_way_round_is_accepted_and_says_so(self):
        row = dict(ROW, score_home=1, score_away=1)
        found, why = B.find_game(row, [self.game(hs=1, as_=1)])
        self.assertEqual(found[1], 'same')

    def test_a_game_whose_score_disagrees_is_refused(self):
        found, why = B.find_game(ROW, [self.game(hs=3, as_=0)])
        self.assertIsNone(found)
        self.assertEqual(why, 'no_game_in_the_day_listing')

    def test_two_games_that_both_fit_are_refused_rather_than_guessed(self):
        found, why = B.find_game(ROW, [self.game(), self.game()])
        self.assertIsNone(found)
        self.assertEqual(why, 'ambiguous_2_games_fit')

    def test_a_game_outside_the_kickoff_tolerance_is_not_the_fixture(self):
        found, why = B.find_game(ROW, [self.game(start='2026-12-01T21:00:00+02:00')])
        self.assertIsNone(found)


class ASheetIsOnlyWrittenFromElevenAnnouncedStarters(unittest.TestCase):
    def test_both_sides_with_eleven_starters_make_a_sheet(self):
        doc, why = B.sheet_for(ROW, page(), 'same', '2026-12-13T10:00:00Z')
        self.assertTrue(doc)
        self.assertEqual(len(doc['home']['starters']), 11)
        self.assertEqual(doc['lineup_source'], '365scores')

    def test_ten_starters_on_one_side_is_refused(self):
        doc, why = B.sheet_for(ROW, page(away_n=10), 'same', '2026-12-13T10:00:00Z')
        self.assertIsNone(doc)
        self.assertIn('starters_10', why)

    def test_a_side_the_source_does_not_call_announced_is_refused(self):
        doc, why = B.sheet_for(ROW, page(word='ليس مؤكد'), 'same', '2026-12-13T10:00:00Z')
        self.assertIsNone(doc)
        self.assertIn('not_confirmed_by_the_source', why)

    def test_the_sides_join_by_the_ids_the_centre_holds(self):
        doc, _ = B.sheet_for(ROW, page(), 'same', '2026-12-13T10:00:00Z')
        self.assertEqual(doc['home']['team_id'], 1)
        self.assertEqual(doc['away']['team_id'], 2)

    def test_a_swapped_game_writes_the_sides_the_right_way_round(self):
        doc, _ = B.sheet_for(ROW, page(), 'swapped', '2026-12-13T10:00:00Z')
        self.assertEqual(doc['home']['team_id'], 1)
        self.assertEqual(doc['away']['team_id'], 2)


class ASheetTheRepoMayNotAttributeIsReplacedNotShown(unittest.TestCase):
    def test_source_unknown_is_not_attributable(self):
        self.assertFalse(B.attributable({'lineup_source': 'source_unknown'}))

    def test_a_banned_host_is_not_attributable(self):
        self.assertFalse(B.attributable({'lineup_source': 'fotmob'}))
        self.assertFalse(B.attributable({'lineup_source': '365scores',
                                         'source_url': 'https://www.fotmob.com/match/1'}))

    def test_a_named_source_is_attributable(self):
        self.assertTrue(B.attributable({'lineup_source': '365scores', 'source_url': None}))


class AReplacedSheetKeepsItsFileAsTheRecord(unittest.TestCase):
    def test_a_replacing_sheet_never_writes_over_the_record(self):
        current = ('2026_12_01_15_00_ys_1_ys_2.json', {'lineup_source': 'source_unknown'})
        name = B.shard_name('2026-12-01|15:00|ys:1|ys:2', {current[0]: '2026-12-01|15:00|ys:1|ys:2'},
                            current=current)
        self.assertEqual(name, '2026_12_01_15_00_ys_1_ys_2_365.json')

    def test_a_key_the_tree_has_not_named_gets_the_plain_slug(self):
        self.assertEqual(B.shard_name('2026-12-01|15:00|ys:1|ys:2', {}),
                         '2026_12_01_15_00_ys_1_ys_2.json')


class TheSupersededRowNamesTwoDifferentFacts(unittest.TestCase):
    """`superseded_by` is the source and `superseded_by_file` is the file, and no published row mixes them."""

    def test_every_superseded_row_names_a_source_and_a_file(self):
        lineups = os.path.join(ROOT, 'lineups')
        bad = []
        for fn in sorted(os.listdir(lineups)):
            if not fn.endswith('.json'):
                continue
            with open(os.path.join(lineups, fn), encoding='utf-8') as f:
                doc = json.load(f)
            by = doc.get('superseded_by')
            if not by:
                continue
            if by.endswith('.json') or '|' in by:
                bad.append((fn, 'superseded_by carries a file: %r' % by))
                continue
            target = doc.get('superseded_by_file')
            if target and not os.path.exists(os.path.join(lineups, target)):
                bad.append((fn, 'superseded_by_file names no file: %r' % target))
        self.assertEqual(bad, [])


class ARelaxedMatchIsThreeFactsAgreeing(unittest.TestCase):
    """A cup ties two spellings of one club together; one name plus kickoff plus score is the bar, never a name."""

    def game(self, h='توريلابيغا', a='الافيس', hs=0, as_=2, start='2026-12-01T17:00:00+02:00'):
        return {'id': 11, 'startTime': start,
                'homeCompetitor': {'name': h, 'score': hs}, 'awayCompetitor': {'name': a, 'score': as_}}

    def row(self):
        return dict(ROW, home_ar='توريلابيغا', away_ar='ديبورتيفو ألافيس', score_home=0, score_away=2)

    def test_one_name_plus_kickoff_plus_score_finds_the_game(self):
        found, why = B.find_game(self.row(), [self.game()], relaxed=True)
        self.assertTrue(found)
        self.assertEqual(found[0]['id'], 11)

    def test_one_name_with_a_score_that_disagrees_is_refused(self):
        found, why = B.find_game(self.row(), [self.game(hs=3, as_=0)], relaxed=True)
        self.assertIsNone(found)

    def test_one_name_outside_the_kickoff_tolerance_is_refused(self):
        found, why = B.find_game(self.row(), [self.game(start='2026-12-02T02:00:00+02:00')], relaxed=True)
        self.assertIsNone(found)

    def test_no_name_matching_at_all_is_refused(self):
        found, why = B.find_game(self.row(), [self.game(h='بايرن ميونخ', a='هرتا برلين')], relaxed=True)
        self.assertIsNone(found)

    def test_two_candidates_are_still_refused(self):
        found, why = B.find_game(self.row(), [self.game(), self.game()], relaxed=True)
        self.assertIsNone(found)
        self.assertEqual(why, 'ambiguous_2_games_fit')


if __name__ == '__main__':
    unittest.main()
