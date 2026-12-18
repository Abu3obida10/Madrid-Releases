#!/usr/bin/env python3
"""An empty read is not a match without goals: the published list is carried, with the document it came from.

Owner 2026-12-18 (parent 02:15). Measured on refresh-match-details run 50194326062: the row 2026-12-17|20:00 had 3
goals published, the build produced 0 because live_ticks.json fell 217 -> 39 rows, and the content guard refused the
push with 3 undeclared removals. The guard was right; the writer was wrong.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b  # noqa: E402

PREV = {'written_at': '2026-12-18T00:17:00Z',
        'goals': [{'minute': 12, 'team': 'home', 'player_ar': 'أ', 'type': 'goal'},
                  {'minute': 83, 'team': 'away', 'player_ar': 'ب', 'type': 'disallowed',
                   'disallowed_basis': 'the page marks it cancelled'}]}


class TheListIsCarried(unittest.TestCase):
    def test_the_rows_come_back_and_the_row_says_where_they_came_from(self):
        doc = {}
        rows = b.carry_the_goals_the_published_document_holds(doc, PREV)
        self.assertEqual(PREV['goals'], rows)
        self.assertEqual(2, doc['goals_carried']['rows'])
        self.assertEqual('2026-12-18T00:17:00Z', doc['goals_carried']['written_at'])

    def test_a_published_row_with_no_list_carries_nothing(self):
        doc = {}
        self.assertIsNone(b.carry_the_goals_the_published_document_holds(doc, {'written_at': 'x'}))
        self.assertIsNone(b.carry_the_goals_the_published_document_holds(doc, None))
        self.assertEqual({}, doc)

    def test_a_carried_list_that_contradicts_the_score_is_still_dropped(self):
        # the carried list scores 1-0 (the away goal is cancelled), the score says 1-1
        doc = {'score': {'home': 1, 'away': 1}}
        doc['goals'] = b.carry_the_goals_the_published_document_holds(doc, PREV)
        b.drop_goals_that_contradict_the_score(doc)
        self.assertNotIn('goals', doc)
        self.assertTrue(doc['absent']['goals'].startswith('goals_fewer_than_score'), doc['absent'])

    def test_a_cancelled_goal_does_not_count_against_the_score(self):
        # the shape the owner asked for: 1-1 on the board, three rows, one of them cancelled
        rows = [{'minute': 12, 'team': 'home', 'type': 'goal'},
                {'minute': 60, 'team': 'away', 'type': 'goal'},
                {'minute': 83, 'team': 'away', 'type': 'disallowed',
                 'disallowed_basis': 'the page marks it cancelled'}]
        self.assertEqual((1, 1), b.goals_side_count(rows))
        doc = {'score': {'home': 1, 'away': 1}, 'goals': rows}
        b.drop_goals_that_contradict_the_score(doc)
        self.assertEqual(3, len(doc['goals']))
        self.assertNotIn('goals', doc.get('absent') or {})


if __name__ == '__main__':
    unittest.main()
