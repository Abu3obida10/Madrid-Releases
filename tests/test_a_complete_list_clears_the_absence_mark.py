"""A complete goal list clears the absence mark that was written when there was none.

Owner 2026-12-16 20:11 Cairo (parent): three fixtures finished that day. `الفتح × الخلود` published three named
goals (35', 71', 89') under a 1-2 and still carried `goals_state: not_recorded`, `absent["goals"] = "no_source: no
scorer source covers this fixture"` and `goals_withheld = {reason: no_source, score_total: 3, list_total: 0}` - a
record that says zero beside a list of three. The state is computed from `absent` before it looks at the list, so a
mark written on an earlier build outlived the reason that wrote it. These tests pin both directions: a list that
adds up clears the mark, and a list that is still short keeps its honest state and numbers.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))

import build_match_center as C  # noqa: E402


def _goal(name, minute):
    return {'player': name, 'minute': minute, 'type': 'goal'}


class ACompleteListClearsTheAbsenceMark(unittest.TestCase):
    def test_three_goals_under_a_1_2_are_recorded(self):
        row = {'status': 'finished', 'score_home': 1, 'score_away': 2,
               'scorers': {'home': [_goal('لوكاس هراسلين', 35)],
                           'away': [_goal('جوجا', 71), _goal('كوبا دا كوستا', 89)]},
               'absent': {'goals': 'no_source: no scorer source covers this fixture'},
               'goals_withheld': {'reason': 'no_source', 'score_total': 3, 'list_total': 0}}
        rows = [row]
        C.annotate_goals_state(rows)
        self.assertEqual(rows[0]['goals_state'], 'recorded')
        self.assertNotIn('goals', rows[0].get('absent') or {})
        self.assertNotIn('goals_withheld', rows[0])

    def test_a_short_list_keeps_incomplete_and_its_numbers(self):
        row = {'status': 'finished', 'score_home': 4, 'score_away': 2,
               'scorers': {'home': [_goal('أ', 57), _goal('ب', 66), _goal('ج', 83), _goal('د', 86)],
                           'away': [_goal('ه', 73)]},
               'absent': {'goals.away': 'no_source: no scorer source covers this fixture'}}
        rows = [row]
        C.annotate_goals_state(rows)
        self.assertEqual(rows[0]['goals_state'], 'incomplete')
        self.assertEqual((rows[0].get('goals_withheld') or {}).get('missing'), {'away': 1})

    def test_no_list_keeps_the_absence_and_not_recorded(self):
        row = {'status': 'finished', 'score_home': 2, 'score_away': 2,
               'scorers': {'home': [], 'away': []},
               'absent': {'goals': 'no_source: no scorer source covers this fixture'}}
        rows = [row]
        C.annotate_goals_state(rows)
        self.assertEqual(rows[0]['goals_state'], 'not_recorded')
        self.assertIn('goals', rows[0].get('absent') or {})


if __name__ == '__main__':
    unittest.main()
