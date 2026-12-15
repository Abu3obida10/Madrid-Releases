"""A goal list the row withheld for exceeding its score gives way to the document's list, when the document agrees.

Owner 2026-12-15 11:34 Cairo (parent): 50 finished rows published a score and an empty list. Measured on
`match_center.json`: 43 carried `goals_withheld.reason = goals_exceed_the_score` (one goal more than the score on 38
rows, two more on 5), and the fixture's own `match_details` document stated the same score and a list that added up
to it on all 50. The withholding guard is right; what was missing was the second witness.

The cases pinned here:

  - the document's score is the row's score and its list adds up -> the document's list is published, the row says
    where it came from, and the withheld totals stay on the row with the reason they were withheld;
  - the document's score differs -> nothing moves (a disagreement about the score is not settled here);
  - the document's list does not add up to the score -> nothing moves;
  - a row that withheld nothing is not touched by this pass;
  - a row whose list was withheld keeps the entries that were dropped, so the extra goal can be named later.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as bc  # noqa: E402


def document(tmp, score=(2, 1), goals=3):
    """A match_details document with a score and a goal list of the given length."""
    entries = [{'team': 'home' if i % 2 == 0 else 'away', 'player_ar': 'لاعب %d' % i, 'minute': i + 1,
                'type': 'goal', 'player_photo': 'p%d.png', 'source_urls': ['u']} for i in range(goals)]
    doc = {'match_key': 'k', 'score': {'home': score[0], 'away': score[1]}, 'goals': entries}
    path = os.path.join(tmp, 'k.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)
    return path


def withheld_row(score=(2, 1), list_total=4):
    return {'match_key': 'k', 'status': 'finished', 'score_home': score[0], 'score_away': score[1],
            'scorers': {'home': [], 'away': []},
            'goals_withheld': {'score_total': sum(score), 'list_total': list_total,
                               'reason': 'goals_exceed_the_score'},
            'absent': {'goals.home': 'goals_exceed_the_score: the score says 2 and the list holds 3'}}


def index_for(path):
    return {'matches': {'k': {'file': path}}}


class AWithheldListGivesWayToTheDocument(unittest.TestCase):
    def test_the_document_list_is_published_when_the_scores_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = document(tmp, score=(2, 1), goals=3)
            row = withheld_row()
            out = bc.a_withheld_goal_list_gives_way_to_the_documents([row], index_for(path), root=tmp)
            self.assertEqual(1, out['taken'])
            self.assertEqual(3, len(row['scorers']['home']) + len(row['scorers']['away']))
            self.assertNotIn('goals_withheld', row)
            self.assertEqual({}, row['absent'])
            self.assertEqual('match_details', row['scorers_source']['source'])
            self.assertEqual(4, row['scorers_source']['withheld_list_total'])
            self.assertEqual('goals_exceed_the_score', row['scorers_source']['withheld_reason'])

    def test_the_entries_that_were_withheld_travel_with_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = document(tmp, score=(2, 1), goals=3)
            row = withheld_row()
            row['goals_withheld']['entries'] = {'home': [{'player': 'أ', 'minute': 5}], 'away': []}
            bc.a_withheld_goal_list_gives_way_to_the_documents([row], index_for(path), root=tmp)
            self.assertEqual('أ', row['scorers_source']['withheld_entries']['home'][0]['player'])

    def test_the_state_the_row_ends_in_is_the_one_the_state_pass_computes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = document(tmp, score=(2, 1), goals=3)
            row = withheld_row()
            bc.a_withheld_goal_list_gives_way_to_the_documents([row], index_for(path), root=tmp)
            counts = bc.annotate_goals_state([row])
            self.assertEqual('recorded', row['goals_state'])
            self.assertEqual(1, counts['recorded'])

    def test_a_document_whose_score_disagrees_moves_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = document(tmp, score=(3, 1), goals=4)
            row = withheld_row(score=(2, 1))
            out = bc.a_withheld_goal_list_gives_way_to_the_documents([row], index_for(path), root=tmp)
            self.assertEqual(0, out['taken'])
            self.assertEqual(1, out['score_disagrees'])
            self.assertEqual([], row['scorers']['home'])
            self.assertIn('goals_withheld', row)

    def test_a_document_list_that_does_not_add_up_moves_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = document(tmp, score=(2, 1), goals=2)
            row = withheld_row(score=(2, 1))
            out = bc.a_withheld_goal_list_gives_way_to_the_documents([row], index_for(path), root=tmp)
            self.assertEqual(0, out['taken'])
            self.assertEqual(1, out['list_short'])
            self.assertIn('goals_withheld', row)

    def test_a_row_that_withheld_nothing_is_not_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = document(tmp)
            row = {'match_key': 'k', 'status': 'finished', 'score_home': 2, 'score_away': 1,
                   'scorers': {'home': [], 'away': []}}
            out = bc.a_withheld_goal_list_gives_way_to_the_documents([row], index_for(path), root=tmp)
            self.assertEqual(0, out['taken'])
            self.assertNotIn('scorers_source', row)

    def test_a_withheld_list_keeps_the_entries_that_were_dropped(self):
        row = {'match_key': 'k', 'status': 'finished', 'score_home': 2, 'score_away': 1,
               'scorers': {'home': [{'player': 'أ', 'minute': 5, 'type': 'goal'},
                                    {'player': 'أ', 'minute': 5, 'type': 'goal'},
                                    {'player': 'ب', 'minute': 30, 'type': 'goal'}],
                           'away': [{'player': 'ج', 'minute': 60, 'type': 'goal'}]}}
        bc.annotate_goals_state([row])
        kept = row['goals_withheld']['entries']
        self.assertEqual(3, len(kept['home']))
        self.assertEqual(1, len(kept['away']))
        self.assertEqual(['أ', 'أ', 'ب'], [e['player'] for e in kept['home']])


if __name__ == '__main__':
    unittest.main()
