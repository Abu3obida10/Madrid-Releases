"""A scorer the source did not name is null, not an empty string, and not an empty list.

Owner 2026-12-07. The backfill lane found that an empty scorers object on a row whose score was just filled reads as
"there were no goals", which is false. The rule is the same one the goal type already follows: null means the source did
not state it, and an empty value is a claim.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def run(rows):
    res = {'errors': [], 'warnings': [], 'metrics': []}
    V.check_match_scorers(res, [(str(i), r) for i, r in enumerate(rows)], {})
    return {e['check']: e['count'] for e in res['errors']}


def goal(name, type_='normal'):
    return {'player_name_ar': name, 'side': 'home', 'minute': 10, 'type': type_}


class Scorers(unittest.TestCase):
    def test_a_named_scorer_passes(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal('محمود صلاح')]}]), {})

    def test_a_null_name_is_unknown_not_an_error(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal(None)]}]), {})

    def test_an_empty_name_is_refused(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal('   ')]}]).get('scorer_name'), 1)

    def test_a_null_type_is_unknown_not_an_error(self):
        self.assertEqual(run([{'final_score': [1, 0], 'scorers': [goal('x', None)]}]), {})

    def test_an_empty_scorers_list_on_a_scored_match_is_refused(self):
        self.assertEqual(run([{'final_score': [2, 1], 'scorers': []}]).get('scorers_empty'), 1)

    def test_an_empty_scorers_list_on_a_goalless_match_is_fine(self):
        self.assertEqual(run([{'final_score': [0, 0], 'scorers': []}]), {})

    def test_a_null_scorers_list_is_unknown_not_an_error(self):
        self.assertEqual(run([{'final_score': [2, 1], 'scorers': None}]), {})


if __name__ == '__main__':
    unittest.main()
