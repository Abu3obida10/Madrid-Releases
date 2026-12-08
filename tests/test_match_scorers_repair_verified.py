# -*- coding: utf-8 -*-
"""A repair writes a match id only when that id's page answers.

Owner 2026-12-08 (main): two rows carried ids the repair took from match_live without ever opening the page, and
both answer 404 today (4638377, 4795531). A repair that writes an unverified id converts a known-unknown into a
confident wrong value, which is the failure this whole lane exists to remove. So the class, not the two cases: a page
that answers writes the id, a page that does not leaves the field empty and says the repair did not confirm.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as M  # noqa: E402

ROW = {'match_key': '2026-12-07|12:15|ys:1699506|ys:582823', 'date': '2026-12-07',
       'home_slug': 'ys:1699506', 'away_slug': 'ys:582823', 'ys_match_id': '1699506',
       'final_score': [2, 0], 'scorers': [], 'scorers_state': 'not_parsed'}
CENTRE = {'matches': [{'match_key': ROW['match_key'], 'scorers': {'home': [], 'away': []}}]}
LIVE = {'matches': [{'match_key': ROW['match_key'], 'ys_match_id': '21950475'}]}


def run(fetch):
    doc = {'rows': [dict(ROW)]}
    doc, counts = M.repair_from_centre(doc, centre=CENTRE, live=LIVE, fetch=fetch)
    return doc['rows'][0], counts


class RepairVerifiesThePage(unittest.TestCase):
    def test_a_page_that_answers_gets_the_id_written(self):
        row, counts = run(lambda u: '<html><title>x 2-0 | y</title></html>')
        self.assertEqual(row['ys_match_id'], '21950475')
        self.assertEqual(counts['match_id_recovered'], 1)
        self.assertIn('page answered', row['ys_match_id_note'])

    def test_a_page_that_does_not_answer_writes_no_id(self):
        row, counts = run(lambda u: None)
        self.assertIsNone(row['ys_match_id'])
        self.assertEqual(counts['match_id_unconfirmed'], 1)
        self.assertEqual(counts['match_id_recovered'], 0)
        self.assertIn('did not confirm', row['ys_match_id_note'])
        self.assertIn('21950475', row['ys_match_id_note'])

    def test_no_live_id_still_clears_the_team_id(self):
        doc = {'rows': [dict(ROW)]}
        doc, counts = M.repair_from_centre(doc, centre=CENTRE, live={'matches': []}, fetch=lambda u: 'x')
        self.assertIsNone(doc['rows'][0]['ys_match_id'])
        self.assertEqual(counts['match_id_unconfirmed'], 0)


if __name__ == '__main__':
    unittest.main()
