"""A finished fixture with no score of its own takes the centre's score.

Owner 2026-12-09 (parent): the centre had manchester united x leipzig finished 1-1 at 22:59Z while the scorers row
carried final_score null with two goals already parsed. The number was read and the file never took it. Only a centre
row that says finished is read, a row that already has a score is never overwritten, and a goal list that does not
add up to the score it just took is held rather than published.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as B  # noqa: E402


def centre_file(matches):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump({'matches': matches}, f, ensure_ascii=False)
    f.close()
    return f.name


def goal(side, name='لاعب'):
    return {'player_name_ar': name, 'side': side, 'minute': 10, 'type': 'normal'}


class ScoreFromCentre(unittest.TestCase):

    def test_a_finished_fixture_with_no_score_takes_the_centres(self):
        p = centre_file([{'match_key': 'k1', 'status': 'finished', 'score_home': 1, 'score_away': 1,
                          'score': {'home': 1, 'away': 1, 'as_of': '2026-12-08T22:59:24Z'}}])
        doc = {'rows': [{'match_key': 'k1', 'final_score': None, 'scorers': [goal('home'), goal('away')],
                         'scorers_state': 'parsed'}]}
        st = B.fill_final_score_from_centre(doc, centre_path=p)
        self.assertEqual(st['filled'], 1)
        self.assertEqual(doc['rows'][0]['final_score'], [1, 1])
        self.assertEqual(doc['rows'][0]['final_score_source'], 'match_center')
        self.assertIn('match_center', doc['rows'][0]['note'])

    def test_a_live_fixture_is_left_alone(self):
        p = centre_file([{'match_key': 'k2', 'status': 'live', 'score_home': 1, 'score_away': 0}])
        doc = {'rows': [{'match_key': 'k2', 'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed'}]}
        st = B.fill_final_score_from_centre(doc, centre_path=p)
        self.assertEqual(st['filled'], 0)
        self.assertIsNone(doc['rows'][0]['final_score'])

    def test_a_postponed_fixture_is_left_alone(self):
        p = centre_file([{'match_key': 'k3', 'status': 'postponed', 'score_home': 0, 'score_away': 0}])
        doc = {'rows': [{'match_key': 'k3', 'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed'}]}
        self.assertEqual(B.fill_final_score_from_centre(doc, centre_path=p)['filled'], 0)

    def test_a_published_score_is_never_overwritten(self):
        p = centre_file([{'match_key': 'k4', 'status': 'finished', 'score_home': 2, 'score_away': 0}])
        doc = {'rows': [{'match_key': 'k4', 'final_score': [1, 1], 'scorers': [], 'scorers_state': 'parsed'}]}
        st = B.fill_final_score_from_centre(doc, centre_path=p)
        self.assertEqual(st['filled'], 0)
        self.assertEqual(doc['rows'][0]['final_score'], [1, 1])

    def test_a_finished_fixture_with_no_centre_score_is_not_filled(self):
        p = centre_file([{'match_key': 'k5', 'status': 'finished', 'score_home': None, 'score_away': None}])
        doc = {'rows': [{'match_key': 'k5', 'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed'}]}
        self.assertEqual(B.fill_final_score_from_centre(doc, centre_path=p)['filled'], 0)

    def test_a_goal_list_that_does_not_add_up_is_held(self):
        p = centre_file([{'match_key': 'k6', 'status': 'finished', 'score_home': 2, 'score_away': 0}])
        doc = {'rows': [{'match_key': 'k6', 'final_score': None, 'scorers': [goal('home')],
                         'scorers_state': 'parsed'}]}
        st = B.fill_final_score_from_centre(doc, centre_path=p)
        self.assertEqual(st, {'filled': 1, 'held': 1})
        self.assertEqual(doc['rows'][0]['final_score'], [2, 0])
        self.assertEqual(doc['rows'][0]['scorers'], [])
        self.assertEqual(doc['rows'][0]['scorers_state'], 'needs_review')

    def test_a_missing_centre_file_is_not_an_error(self):
        doc = {'rows': [{'match_key': 'k7', 'final_score': None, 'scorers': [], 'scorers_state': 'not_parsed'}]}
        self.assertEqual(B.fill_final_score_from_centre(doc, centre_path='/tmp/no-such-centre.json'),
                         {'filled': 0, 'held': 0})


if __name__ == '__main__':
    unittest.main()
