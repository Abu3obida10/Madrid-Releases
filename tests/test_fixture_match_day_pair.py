"""A unique pair on the day carries the fixture when the minute disagrees.

Owner 2026-12-09 05:22 Cairo (parent): the two clubs are the identity and the minute is only confirmation. The day
listing moved eight fixtures three hours (a display-zone change read as a kickoff change) and their names sit at
0.92-0.93, under the strong floor the matcher's day rule uses, so a whole evening of fixtures lost the game it
belonged to over a number. These pin the lane's tolerance and the two fences around it: the pair has to be unique on
the day, and a two-letter particle inside a long name is not a club.

The shared matcher is deliberately not changed: its rule - another kickoff is not the fixture - is the identity
contract of the day listing, the crosswalk and the legacy key, and their tests pin it.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as builder  # noqa: E402
import fixture_match as F  # noqa: E402


def row(home, away, kickoff='2026-12-10T20:45:00Z', comp='الدوري الأوروبي'):
    return {'match_key': kickoff.replace(':', '') + '|ys:1|ys:2', 'kickoff_utc': kickoff,
            'home_ar': home, 'away_ar': away, 'competition_ar': comp}


def game(gid, home, away, start, comp='الدوري الأوروبي'):
    return {'id': gid, 'startTime': start, 'competitionDisplayName': comp,
            'homeCompetitor': {'id': 1, 'name': home}, 'awayCompetitor': {'id': 2, 'name': away}}


class AUniquePairCarriesTheMinute(unittest.TestCase):
    def test_the_only_game_on_the_day_with_both_names_is_the_match(self):
        # «سيليي» against «تسيليى» is 0.93: the same club spelled two ways, under the matcher's strong floor.
        r = row('سيليي', 'أولمبياكوس')
        g, how = builder.resolve(r, [game(4828660, 'تسيليى', 'أولمبياكوس', '2026-12-10T19:45:00+02:00')], {})
        self.assertEqual(how, builder.BY_NAMES_SAME_DAY)
        self.assertEqual(g['id'], 4828660)
        self.assertEqual(builder.kickoff_mismatch_minutes(g['_kickoff_differs']), -180)

    def test_two_games_with_the_same_pair_on_the_day_are_refused(self):
        # The minute is the only thing that tells them apart, so the rule that ignores the minute cannot decide.
        r = row('سيليي', 'أولمبياكوس')
        games = [game(1, 'تسيليى', 'أولمبياكوس', '2026-12-10T17:45:00+02:00'),
                 game(2, 'تسيليى', 'أولمبياكوس', '2026-12-10T21:45:00+02:00')]
        g, why = builder.resolve(r, games, {})
        self.assertIsNone(g)
        self.assertEqual(why, 'two games on the day carry both names')
        self.assertEqual(builder._reason_class(why), 'two_candidates')

    def test_a_short_word_inside_a_long_name_is_not_a_club(self):
        # «لي» and «بو» both sit inside «تريبوليس», which scored 0.92 on tokens alone and handed a Greek fixture the
        # game لي مان × تاي بو. A shared word has to be long enough to be a club's name.
        r = row('ليفادياكوس', 'تريبوليس', kickoff='2026-12-12T16:30:00Z', comp='الدوري اليوناني')
        g, _ = builder.resolve(r, [game(4803333, 'لي مان', 'تاي بو', '2026-12-12T07:00:00+02:00',
                                       comp='الدوري الاولى')], {})
        self.assertIsNone(g)

    def test_a_documented_alias_alone_does_not_carry_a_different_minute(self):
        # «تشيبا» and «جيف يونايتد إيتشيهارا» share no letters. The alias table confirms the name at the kickoff;
        # a pair that cannot be read as the same name still needs the minute.
        r = row('كيوتو سانجا', 'تشيبا', kickoff='2026-12-13T05:00:00Z')
        g, _ = builder.resolve(r, [game(9, 'كيوتو سانغا', 'جيف يونايتد إيتشيهارا', '2026-12-13T06:00:00Z')], {})
        self.assertIsNone(g)

    def test_the_same_minute_is_still_the_matcher_s_rule(self):
        r = row('سيليي', 'أولمبياكوس')
        g, how = builder.resolve(r, [game(4828660, 'تسيليى', 'أولمبياكوس', '2026-12-10T22:45:00+02:00')], {})
        self.assertIsNotNone(g)
        self.assertEqual(how, builder.BY_NAMES_AT_KICKOFF)
        self.assertNotIn('_kickoff_differs', g)

    def test_a_game_on_another_day_is_not_the_match(self):
        r = row('سيليي', 'أولمبياكوس')
        g, _ = builder.resolve(r, [game(4828660, 'تسيليى', 'أولمبياكوس', '2026-12-11T19:45:00+02:00')], {})
        self.assertIsNone(g)


class TheWordFence(unittest.TestCase):
    def test_one_contained_name_shares_a_word(self):
        self.assertTrue(F.shares_a_word('نيقوسيا', 'أومونيا نيقوسيا'))

    def test_a_transliteration_variant_shares_a_word(self):
        self.assertTrue(F.shares_a_word('ريغا', 'ريجا'))
        self.assertTrue(F.shares_a_word('بياليستوك', 'ياغييلونيا بياويستوك'))

    def test_a_two_letter_particle_is_not_a_word(self):
        self.assertFalse(F.shares_a_word('تريبوليس', 'لي مان'))
        self.assertFalse(F.shares_a_word('ليفادياكوس', 'تاي بو'))


class TheWordScoreIsRecorded(unittest.TestCase):
    """The score that admits a side on one shared word is unfenced. The row says when it was used, and nothing else.

    Owner 2026-12-09 05:37 Cairo (parent): 135 of 823 resolved fixtures carry a side on the words rather than the
    characters, and every one of them is decided at the fixture's own minute. Changing the score would change every
    lane's verdicts, so the fact is recorded instead: the count lives in the published data, and no verdict moves.
    """

    def test_the_side_the_words_carried_says_so(self):
        r = row('سان جيلواز', 'أندرلخت')
        weak = F.weak_name_sides(r, game(1, 'يونيون سانت جيلواز', 'أندرلخت', '2026-12-10T20:45:00Z'))
        self.assertEqual([w['side'] for w in weak], ['home'])
        self.assertIn('سان', weak[0]['words'])
        self.assertLess(weak[0]['name_score'], F.NAME_MIN)
        self.assertGreaterEqual(weak[0]['word_score'], 0.5)

    def test_a_side_the_characters_carry_is_not_recorded(self):
        r = row('سيليي', 'أولمبياكوس')
        self.assertEqual(F.weak_name_sides(r, game(1, 'تسيليى', 'أولمبياكوس', '2026-12-10T20:45:00Z')), [])

    def test_a_crossed_orientation_is_read_the_right_way_round(self):
        # the listing has the sides the other way round, so the fixture's home side is the game's away side
        r = row('سان جيلواز', 'أندرلخت')
        weak = F.weak_name_sides(r, game(1, 'أندرلخت', 'يونيون سانت جيلواز', '2026-12-10T20:45:00Z'), 'crossed')
        self.assertEqual([w['side'] for w in weak], ['home'])
        self.assertIn('سان', weak[0]['words'])

    def test_the_row_keeps_the_record_and_the_verdict_does_not_change(self):
        r = row('سان جيلواز', 'أندرلخت')
        g, how = builder.resolve(r, [game(11, 'يونيون سانت جيلواز', 'أندرلخت',
                                          '2026-12-10T22:45:00+02:00')], {})
        self.assertEqual(g['id'], 11)
        self.assertEqual(how, builder.BY_NAMES_AT_KICKOFF)
        self.assertEqual([w['side'] for w in g['_weak_name']], ['home'])


if __name__ == '__main__':
    unittest.main()
