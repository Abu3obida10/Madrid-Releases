"""A details shard never ships a goal list that disagrees with its own score.

2026-12-10: two shards published a list shorter than their score while `absent_reason.goals` on the same file said the
block was not published - the screen draws the list, so the sentence lost. The guard runs last, on the block that
would actually ship, drops it when it does not add up, names both numbers, and records expected/found so the next
build reads the fixture again instead of carrying the same list forward.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as bd  # noqa: E402

KEY = '2026-12-09|16:00|ys:102122|ys:102153'


def _goal(minute, team, player):
    return {'minute': minute, 'team': team, 'player_ar': player, 'type': 'goal', 'state': 'confirmed',
            'source_urls': [{'url': 'https://example.invalid/match', 'read_at_utc': '2026-12-09T22:55:22Z'}]}


def _doc(score_home, score_away, goals, **kw):
    doc = {'match_key': KEY,
           'score': {'home': score_home, 'away': score_away, 'as_of': '2026-12-09T22:58:31Z',
                     'source': 'live-lane/365scores'},
           'goals': goals,
           'goals_witness': {'state': 'none', 'rule': 'kept anyway'}}
    doc.update(kw)
    return doc


class TheGuard(unittest.TestCase):
    def test_a_list_shorter_than_the_score_is_dropped_and_the_row_says_why(self):
        doc = bd.drop_goals_that_contradict_the_score(_doc(2, 1, [_goal(21, 'home', 'بنتيكي')]))
        self.assertNotIn('goals', doc)
        self.assertNotIn('goals_witness', doc)
        self.assertEqual(doc['absent']['goals'].split(':')[0], 'goals_fewer_than_score')
        self.assertIn('2-1', doc['absent_reason']['goals'])
        self.assertIn('1-0', doc['absent_reason']['goals'])
        self.assertEqual(doc['goals_stale_dropped']['expected'], {'home': 2, 'away': 1})
        self.assertEqual(doc['goals_stale_dropped']['found'], {'home': 1, 'away': 0})

    def test_a_list_longer_than_the_score_is_dropped_with_its_own_token(self):
        doc = bd.drop_goals_that_contradict_the_score(
            _doc(2, 1, [_goal(21, 'home', 'أ'), _goal(52, 'home', 'ب'), _goal(60, 'home', 'د'),
                         _goal(80, 'away', 'ج')]),
            {'score': {'home': 2, 'away': 1}})
        self.assertNotIn('goals', doc)
        self.assertEqual(doc['absent']['goals'].split(':')[0], 'goals_more_than_score')

    def test_a_list_that_adds_up_is_left_exactly_as_it_was(self):
        goals = [_goal(21, 'home', 'أ'), _goal(52, 'home', 'ب'), _goal(80, 'away', 'ج')]
        doc = bd.drop_goals_that_contradict_the_score(_doc(2, 1, list(goals)))
        self.assertEqual(doc['goals'], goals)
        self.assertNotIn('goals_stale_dropped', doc)
        self.assertNotIn('goals', doc.get('absent') or {})

    def test_a_row_with_no_list_is_not_this_guard_s_business(self):
        doc = bd.drop_goals_that_contradict_the_score(_doc(2, 1, None))
        self.assertNotIn('goals_stale_dropped', doc)
        self.assertNotIn('goals', doc.get('absent') or {})

    def test_a_row_with_no_score_has_nothing_to_compare_against(self):
        doc = _doc(2, 1, [_goal(21, 'home', 'أ')])
        doc['score'] = None
        doc = bd.drop_goals_that_contradict_the_score(doc)
        self.assertEqual(len(doc['goals']), 1)

    def test_the_index_stops_claiming_a_goal_list_the_row_no_longer_has(self):
        row = {'has': {'goals': True, 'stats': True}}
        doc = bd.drop_goals_that_contradict_the_score(_doc(2, 1, [_goal(21, 'home', 'أ')]), None, row)
        self.assertFalse(row['has']['goals'])
        self.assertTrue(row['has']['stats'])

    def test_the_marker_goes_once_the_list_adds_up(self):
        doc = _doc(2, 1, [_goal(21, 'home', 'أ')])
        doc = bd.drop_goals_that_contradict_the_score(doc)
        self.assertIn('goals_stale_dropped', doc)
        doc['goals'] = [_goal(21, 'home', 'أ'), _goal(52, 'home', 'ب'), _goal(80, 'away', 'ج')]
        doc = bd.drop_goals_that_contradict_the_score(doc)
        self.assertNotIn('goals_stale_dropped', doc)


if __name__ == '__main__':
    unittest.main()
