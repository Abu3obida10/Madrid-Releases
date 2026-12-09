"""A held row publishes the centre's goal list when that list adds up to the score, and keeps the disagreement.

Owner 2026-12-09 (parent): 48 of 294 played fixtures on his screen had a score and no scorers because the page's list
did not add up. In 38 of them the centre's own list added up exactly. The list is published, and the page's
disagreement stays on the row: page_disagreed, page_disagreement_note, and a count in the build report.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as B  # noqa: E402

KEY = 'k1'


def centre_file(matches):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump({'matches': matches}, f, ensure_ascii=False)
    f.close()
    return f.name


def centre(home_goals, away_goals):
    def g(n):
        return [{'player': 'لاعب %d' % i, 'minute': i, 'type': 'goal', 'photo': None, 'state': 'x'}
                for i in range(n)]
    return {'match_key': KEY, 'scorers': {'home': g(home_goals), 'away': g(away_goals)}}


def held(final_score=(2, 1)):
    return {'match_key': KEY, 'final_score': list(final_score), 'scorers': [],
            'scorers_state': 'needs_review',
            'note': 'held for review: the page lists 3 home and 1 away goals against a 2-1 score'}


class PublishHeldFromCentre(unittest.TestCase):

    def test_a_centre_list_that_adds_up_is_published_with_the_disagreement_kept(self):
        p = centre_file([centre(2, 1)])
        doc = {'rows': [held()]}
        st = B.publish_centre_list_when_it_adds_up(doc, centre_path=p)
        r = doc['rows'][0]
        self.assertEqual(st, {'published': 1})
        self.assertEqual(r['scorers_state'], 'parsed')
        self.assertEqual(r['scorers_source'], 'match_center')
        self.assertTrue(r['page_disagreed'])
        self.assertIn('the page lists 3 home', r['page_disagreement_note'])
        self.assertEqual(len(r['scorers']), 3)
        self.assertEqual(sum(1 for g in r['scorers'] if g['side'] == 'home'), 2)
        self.assertIn('adds up to the 2-1 score', r['note'])

    def test_a_centre_list_that_does_not_add_up_stays_held(self):
        p = centre_file([centre(3, 1)])
        doc = {'rows': [held()]}
        self.assertEqual(B.publish_centre_list_when_it_adds_up(doc, centre_path=p), {'published': 0})
        self.assertEqual(doc['rows'][0]['scorers_state'], 'needs_review')
        self.assertEqual(doc['rows'][0]['scorers'], [])

    def test_a_row_that_is_not_held_is_not_touched(self):
        p = centre_file([centre(2, 1)])
        row = held()
        row['scorers_state'] = 'parsed'
        doc = {'rows': [row]}
        self.assertEqual(B.publish_centre_list_when_it_adds_up(doc, centre_path=p), {'published': 0})

    def test_a_row_with_no_centre_row_stays_held(self):
        p = centre_file([])
        doc = {'rows': [held()]}
        self.assertEqual(B.publish_centre_list_when_it_adds_up(doc, centre_path=p), {'published': 0})

    def test_a_row_with_no_score_stays_held(self):
        p = centre_file([centre(2, 1)])
        row = held()
        row['final_score'] = None
        doc = {'rows': [row]}
        self.assertEqual(B.publish_centre_list_when_it_adds_up(doc, centre_path=p), {'published': 0})


if __name__ == '__main__':
    unittest.main()
