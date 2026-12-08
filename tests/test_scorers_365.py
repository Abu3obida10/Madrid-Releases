"""The 365scores fill: the side comes from the event's own competitor id, and located is not verified.

2026-12-08 (parent): a game found by name and date must never be recorded as verified. `verification` carries the
method, the method is never upgraded, and a list is written only when it adds up to the score the row already has.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_scorers as S  # noqa: E402
import build_scorers_from_365 as F  # noqa: E402

GAME = {
    'id': 4884295,
    'homeCompetitor': {'id': 10294, 'name': 'الجهراء', 'score': 1},
    'awayCompetitor': {'id': 14242, 'name': 'التضامن', 'score': 1},
    'members': [{'id': 82922722, 'name': 'ماركوس راموس'},
                {'id': 72049285, 'name': 'عبدالرحمن عمير الرشيدي'},
                {'id': 999, 'name': 'لاعب ثالث'}],
    'events': [
        {'gameTime': 56, 'competitorId': 14242, 'playerId': 72049285, 'eventType': {'id': 1, 'name': 'هدف'}},
        {'gameTime': 16, 'competitorId': 10294, 'playerId': 82922722, 'eventType': {'id': 1, 'name': 'هدف'}},
        {'gameTime': 30, 'competitorId': 10294, 'playerId': 999, 'eventType': {'id': 11, 'name': 'الهدف الغي'}},
        {'gameTime': 40, 'competitorId': 10294, 'playerId': 999, 'eventType': {'id': 2, 'name': 'بطاقة صفراء'}},
    ],
}

RES = {'game_365': 4884295, 'verification': 'by_id', 'sides_365': ['الجهراء', 'التضامن']}


def row(score=(1, 1), state='not_parsed'):
    return {'match_key': 'k', 'final_score': list(score), 'scorers': [], 'scorers_state': state}


class TheGameIsRead(unittest.TestCase):
    def test_the_side_comes_from_the_event_competitor_id(self):
        goals, _d, _sides = F.entries(GAME)
        self.assertEqual([(g['side'], g['minute'], g['player_name_ar']) for g in goals],
                         [('home', 16, 'ماركوس راموس'), ('away', 56, 'عبدالرحمن عمير الرشيدي')],
                         'a goal belongs to the side its own competitorId names, not to the order it was printed in')

    def test_a_cancelled_goal_is_never_a_goal(self):
        goals, disallowed, _sides = F.entries(GAME)
        self.assertEqual(len(goals), 2)
        self.assertEqual([(d['minute'], d['type']) for d in disallowed], [(30, 'disallowed')],
                         'eventType 11 is a cancelled goal and stays out of the list the score is checked against')

    def test_a_card_is_not_an_event_this_file_carries(self):
        goals, disallowed, _sides = F.entries(GAME)
        self.assertEqual(len(goals) + len(disallowed), 3)


class TheListIsWrittenOnlyWhenItAddsUp(unittest.TestCase):
    def test_a_list_that_matches_the_score_is_written(self):
        r = row()
        state = F.apply_one(r, RES, GAME, '2026-12-08T06:00:00Z')
        self.assertEqual(state, 'parsed')
        self.assertEqual(r['scorers_state'], 'parsed')
        self.assertEqual(len(r['scorers']), 2)
        self.assertEqual(r['goals_source'], '365scores')
        self.assertEqual(r['verification'], 'by_id')

    def test_a_short_list_is_withheld_with_both_numbers_on_the_row(self):
        r = row(score=(2, 1))
        state = F.apply_one(r, RES, GAME, '2026-12-08T06:00:00Z')
        self.assertEqual(state, 'incomplete')
        self.assertEqual(r['scorers'], [])
        self.assertEqual(r['goals_incomplete']['expected'], 3)
        self.assertEqual(r['goals_incomplete']['found'], 2)
        self.assertEqual(r['goals_incomplete']['found_by_side'], [1, 1])

    def test_a_game_with_no_events_at_all_withholds_instead_of_publishing_nothing_as_truth(self):
        empty = dict(GAME, events=[])
        r = row(score=(1, 1))
        self.assertEqual(F.apply_one(r, RES, empty, 'now'), 'incomplete')
        self.assertEqual(r['scorers_state'], 'incomplete')


class LocatedIsNotVerified(unittest.TestCase):
    def test_a_name_located_game_stays_named_as_located(self):
        r = row()
        res = {'game_365': 4738663, 'verification': 'by_name_and_date',
               'located_by': 'name + date, sim 0.62', 'sides_365': ['لوزان سبورت', 'سيون']}
        F.apply_one(r, res, GAME, 'now')
        self.assertEqual(r['verification'], 'by_name_and_date',
                         'a game found by name and date is never recorded as verified')
        self.assertEqual(r['located_by'], 'name + date, sim 0.62',
                         'the similarity that located it stays on the row')

    def test_the_verification_value_is_only_ever_one_of_two(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'data', 'scorers_365_resolutions.json')
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        vals = {v['verification'] for v in doc['fixtures'].values()}
        self.assertEqual(vals, {'by_id', 'by_name_and_date'})


class AnEmptyCentreObjectIsNotADisagreement(unittest.TestCase):
    def test_a_centre_row_with_no_list_stays_not_parsed(self):
        got = S.centre_scorer_rows({'scorers': {'home': [], 'away': []}}, 1, 1)
        self.assertEqual(got['state'], 'not_parsed',
                         'an empty object has no list to disagree with: needs_review is a person, not_parsed is the fetch')
        self.assertNotIn('disagrees', got['note'])

    def test_a_centre_row_with_a_short_list_is_still_held(self):
        got = S.centre_scorer_rows({'scorers': {'home': [{'player': 'أ', 'minute': 10, 'type': 'goal'}], 'away': []}},
                                   1, 1)
        self.assertEqual(got['state'], 'needs_review',
                         'a list that exists and is short of its score is a real disagreement and stays held')


if __name__ == '__main__':
    unittest.main()
