"""The screen's three new facts come from the same 365 page we already read: the rating, the shots, the event names.

Owner 2026-12-15 01:51 Cairo, three decisions: build the momentum from `chartEvents` (not the SportRadar widget,
whose URL answers HTML), publish the player `ranking`, and name the two 365 event types that were being published as
`other_11` and `other_6`.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_expected_lineups as L  # noqa: E402
import build_match_events as E  # noqa: E402


def member(**extra):
    m = {'id': 3232280, 'statusText': 'Starting', 'position': {'id': 1},
         'formation': {'id': 1}, 'yardFormation': {'line': 1, 'fieldPosition': 1, 'fieldSide': 50}}
    m.update(extra)
    return m


ATHLETE = {3232280: {'id': 3232280, 'name': 'دين هندرسون', 'jerseyNumber': 1}}


class ThePlayerCarriesTheRating(unittest.TestCase):
    def test_the_ranking_the_source_publishes_is_the_rating(self):
        p = L.player(member(ranking=7.1, hasStats=True), ATHLETE)
        self.assertEqual(p['ranking'], 7.1)
        self.assertIs(p['has_stats'], True)

    def test_a_zero_is_not_a_rating(self):
        # 365 writes 0 for a man it has not rated: that is "not known" written as a fact, the same defect as
        # jerseyNumber 0.
        self.assertIsNone(L.player(member(ranking=0), ATHLETE)['ranking'])

    def test_a_player_the_source_has_not_rated_carries_none(self):
        self.assertIsNone(L.player(member(), ATHLETE)['ranking'])
        self.assertIsNone(L.player(member(ranking=None), ATHLETE)['ranking'])


class TheMomentumIsTheShotsOnOneLine(unittest.TestCase):
    def chart(self, *shots):
        return {'chartEvents': {'events': list(shots)}}

    def test_a_shot_lands_on_its_side_and_in_its_bucket(self):
        g = self.chart({'competitorNum': 1, 'time': "7'", 'xg': '0.10', 'bodyPart': 'القدم اليمنى'},
                       {'competitorNum': 2, 'time': "8'", 'xg': '0.25', 'outcome': {'name': 'هدف'}})
        m = E.momentum_from_chart_events(g)
        self.assertEqual([s['side'] for s in m['shots']], ['home', 'away'])
        self.assertEqual(m['series'], [{'minute': 5, 'home_xg': 0.1, 'away_xg': 0.25,
                                        'home_shots': 1, 'away_shots': 1}])

    def test_two_shots_in_one_bucket_are_summed(self):
        g = self.chart({'competitorNum': 1, 'time': "1'", 'xg': '0.10'},
                       {'competitorNum': 1, 'time': "4'", 'xg': '0.20'})
        m = E.momentum_from_chart_events(g)
        self.assertEqual(len(m['series']), 1)
        self.assertEqual(m['series'][0]['home_shots'], 2)
        self.assertEqual(m['series'][0]['home_xg'], 0.3)

    def test_a_shot_with_no_side_is_kept_and_counted_not_dropped(self):
        g = self.chart({'competitorNum': None, 'time': "12'", 'xg': '0.05'})
        m = E.momentum_from_chart_events(g)
        self.assertEqual(len(m['shots']), 1)
        self.assertEqual(m['unplaced'], 1)
        self.assertEqual(m['series'], [])

    def test_a_page_with_no_shots_is_an_empty_series_not_a_missing_block(self):
        m = E.momentum_from_chart_events({})
        self.assertEqual((m['shots'], m['series'], m['unplaced']), ([], [], 0))


class EveryEventTypeThePageSendsIsNamed(unittest.TestCase):
    def test_the_two_types_that_were_published_as_other_are_named(self):
        self.assertEqual(E.EVENT_TYPES.get(6), 'penalty_missed')
        self.assertEqual(E.EVENT_TYPES.get(11), 'disallowed_goal')

    def test_a_missed_penalty_is_not_a_goal(self):
        # counts.goals counts type == 'goal'; naming 6 must not turn a missed penalty into one
        self.assertNotEqual(E.EVENT_TYPES[6], 'goal')
        self.assertNotIn(E.EVENT_TYPES[11], ('goal',))


if __name__ == '__main__':
    unittest.main()
