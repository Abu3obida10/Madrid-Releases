"""A pair a person verified against the day's listing is a match, and it resolves instead of only explaining.

إيبيريا x ريد ستار بلغراد is listed by the source as سابورتالو x النجم الأحمر at the same minute,
in the same competition - the pair is written down in lineup_alias_evidence.json with a note saying so - and the
resolver still refused it, because the two of our names share no word with the two of theirs. The evidence was only
being read to explain the refusal, so the fixture stayed unmapped while the answer sat in a file the build reads.

The game below is copied from the real day listing for 2026-12-10 (id 4828867, 19:45+02:00 = 17:45Z).
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, '..')
sys.path.insert(0, os.path.join(REPO, 'scripts'))
os.environ.setdefault('LINEUPS_REPO', os.path.abspath(REPO))

import build_expected_lineups as bel  # noqa: E402

ROW = {'match_key': '2026-12-10|17:45|ys:480291|ys:8687',
       'canon': '2026-12-10T17:45:00Z|ys:480291|ys:8687',
       'kickoff_utc': '2026-12-10T17:45:00Z',
       'home_ar': 'إيبيريا', 'away_ar': 'ريد ستار بلغراد',
       'competition_ar': 'دوري المؤتمر الأوروبي'}
GAME = {'id': 4828867, 'startTime': '2026-12-10T19:45:00+02:00',
        'competitionDisplayName': 'دوري المؤتمر الأوروبي',
        'homeCompetitor': {'id': 61142, 'name': 'سابورتالو'},
        'awayCompetitor': {'id': 21694, 'name': 'النجم الأحمر'}}


class TheVerifiedPairResolves(unittest.TestCase):

    def test_the_conference_fixture_resolves_to_the_game_the_source_lists(self):
        got = bel.verified_pair_game(ROW, [GAME])
        self.assertIsNotNone(got)
        self.assertEqual(got['id'], 4828867)

    def test_the_row_records_that_the_pair_is_how_it_was_found(self):
        g, why = bel.resolve(ROW, [GAME], {})
        self.assertEqual(why, bel.BY_VERIFIED_PAIR)
        self.assertEqual(g['id'], 4828867)

    def test_a_listing_that_does_not_carry_the_pair_is_still_a_refusal(self):
        other = {'id': 1, 'startTime': '2026-12-10T17:45:00+02:00',
                 'homeCompetitor': {'name': 'بارتيزان'}, 'awayCompetitor': {'name': 'فيكتوريا بلزن'}}
        self.assertIsNone(bel.verified_pair_game(ROW, [other]))

    def test_two_games_carrying_the_pair_is_a_refusal_not_a_pick(self):
        self.assertIsNone(bel.verified_pair_game(ROW, [GAME, dict(GAME, id=99)]))

    def test_a_pair_nobody_verified_is_not_a_match(self):
        row = dict(ROW, home_ar='وي', away_ar='بوليس')
        self.assertIsNone(bel.verified_pair_game(row, [GAME]))

    def test_the_kickoff_the_evidence_recorded_is_part_of_the_identity(self):
        late = dict(GAME, startTime='2026-12-10T22:45:00+02:00')
        self.assertIsNone(bel.verified_pair_game(ROW, [late]))

    def test_the_same_game_at_another_minute_is_the_game_and_says_so_on_the_row(self):
        """Our centre moved the kickoff; the pair and the source's own minute still identify the game."""
        moved = dict(ROW, kickoff_utc='2026-12-10T20:45:00Z')
        got = bel.verified_pair_game(moved, [GAME])
        self.assertEqual(got['id'], 4828867)
        self.assertIn('_kickoff_differs', got)

    def test_the_resolver_reads_the_names_the_same_way_the_classifier_does(self):
        import unmapped_coverage as uc
        self.assertEqual(uc.source_pair(GAME), ('سابورتالو', 'النجم الأحمر'))


if __name__ == '__main__':
    unittest.main()
