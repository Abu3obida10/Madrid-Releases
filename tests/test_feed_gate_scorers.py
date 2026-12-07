"""scorers is a list on every row, and the reason a list is empty is stated in scorers_state.

Owner 2026-12-07: 342 rows carried scorers null with scorers_state not_parsed while the file's own note said the field
is a flat list per row and never null. The field keeps its type, the state carries the difference, and an empty list on
a match with goals is only a lie when the row says it was parsed.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def run(rows):
    res = {'errors': [], 'warnings': [], 'metrics': {}}
    V.check_match_scorers(res, [(str(i), r) for i, r in enumerate(rows)], {})
    return {e['check']: e['count'] for e in res['errors']}


def goal(name, type_='normal'):
    return {'player_name_ar': name, 'side': 'home', 'minute': 10, 'type': type_}


class Scorers(unittest.TestCase):
    def test_a_named_scorer_passes(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal('محمود صلاح')],
                               'scorers_state': 'parsed'}]), {})

    def test_a_null_name_is_unknown_not_an_error(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal(None)], 'scorers_state': 'parsed'}]), {})

    def test_an_empty_name_is_refused(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal('   ')],
                               'scorers_state': 'parsed'}]).get('scorer_name'), 1)

    def test_a_null_type_is_unknown_not_an_error(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal('x', None)],
                               'scorers_state': 'parsed'}]), {})

    def test_a_null_scorers_field_is_refused(self):
        self.assertEqual(run([{'final_score': [2, 1], 'scorers': None,
                               'scorers_state': 'not_parsed'}]).get('scorers_not_list'), 1)

    def test_an_empty_list_on_a_scored_match_that_was_parsed_is_refused(self):
        self.assertEqual(run([{'final_score': [2, 1], 'scorers': [],
                               'scorers_state': 'parsed'}]).get('scorers_empty'), 1)

    def test_an_empty_list_on_a_scored_match_nobody_parsed_is_fine(self):
        self.assertEqual(run([{'final_score': [2, 1], 'scorers': [],
                               'scorers_state': 'not_parsed'}]), {})

    def test_an_empty_list_on_a_goalless_match_is_fine(self):
        self.assertEqual(run([{'final_score': [0, 0], 'scorers': [],
                               'scorers_state': 'parsed'}]), {})

    def test_an_unknown_state_is_refused(self):
        self.assertEqual(run([{'final_score': [2, 1], 'scorers': [],
                               'scorers_state': 'unknown'}]).get('scorers_state'), 1)

    def test_a_missing_state_on_an_empty_list_is_refused(self):
        # without the state an empty list cannot be told from a parsed match with no goals, which is the ambiguity
        # the null field used to hide
        self.assertEqual(run([{'final_score': [2, 1], 'scorers': []}]).get('scorers_state'), 1)


if __name__ == '__main__':
    unittest.main()
