"""A row may not name a source it did not come from.

The German Cup published 20 rows labelled `source: 365scores` while the record's own
365 url ended at `competitions=` with nothing after it and 365 answers no athlete table for the id we hold. The label
becomes `unknown` with the reason, the entry records the contradiction, and nothing is re-attributed to another
source - fotmob is excluded, and no id is guessed.
"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as B

EMPTY = 'https://webws.365scores.com/web/stats/?appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63&competitions='
FULL = 'https://webws.365scores.com/web/stats/?appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63&competitions=28'


def entry(url, rows=2):
    return {'canonical_id': 'c365:28',
            'sources': [{'name': '365scores', 'url': url}],
            'scorers': [{'player_ar': 'player', 'source': '365scores'} for _ in range(rows)],
            'assists': [{'player_ar': 'player', 'source': '365scores'} for _ in range(rows)]}


class ABrokenAttributionIsSaidNotRepeated(unittest.TestCase):
    def test_rows_labelled_365_with_a_url_that_names_no_competition_become_unknown(self):
        doc = {'competitions': {'german-cup': entry(EMPTY)}}
        n = B.fix_unattributed_source(doc, fetcher=lambda cid: ([], {}, 'u'))
        rec = doc['competitions']['german-cup']
        self.assertEqual(n, 4)
        self.assertTrue(all(r['source'] == 'unknown' for r in rec['scorers'] + rec['assists']))
        self.assertTrue(all(r.get('source_note_ar') for r in rec['scorers']))
        self.assertEqual(rec['source_attribution']['status'], 'broken')
        self.assertEqual(rec['competition_id_conflict']['verified'], 'stats_365(c365:28) answers no athlete table')

    def test_a_url_that_names_its_competition_is_left_alone(self):
        doc = {'competitions': {'x': entry(FULL)}}
        self.assertEqual(B.fix_unattributed_source(doc, fetcher=lambda cid: ([], {}, 'u')), 0)
        self.assertEqual(doc['competitions']['x']['scorers'][0]['source'], '365scores')
        self.assertNotIn('source_attribution', doc['competitions']['x'])

    def test_no_row_is_re_attributed_to_another_source(self):
        doc = {'competitions': {'german-cup': entry(EMPTY)}}
        B.fix_unattributed_source(doc, fetcher=lambda cid: ([], {}, 'u'))
        for r in doc['competitions']['german-cup']['scorers']:
            self.assertNotIn('fotmob', str(r.get('source')))
            self.assertEqual(r['source'], 'unknown')

    def test_an_entry_with_no_sources_is_untouched(self):
        doc = {'competitions': {'x': {'scorers': [{'player_ar': 'player', 'source': '365scores'}]}}}
        self.assertEqual(B.fix_unattributed_source(doc, fetcher=lambda cid: ([], {}, 'u')), 0)
        self.assertEqual(doc['competitions']['x']['scorers'][0]['source'], '365scores')

    def test_an_empty_url_alone_is_not_proof_when_the_id_answers_athletes(self):
        # the English Championship and the U17 World Cup carry the same empty url, and their rows are 365's
        doc = {'competitions': {'champ': entry(EMPTY)}}
        athletes = ([{'rows': [{'entity': {'id': 177214, 'name': 'n', 'imageVersion': 11}}]}], {}, 'u')
        self.assertEqual(B.fix_unattributed_source(doc, fetcher=lambda cid: athletes), 0)
        self.assertEqual(doc['competitions']['champ']['scorers'][0]['source'], '365scores')
        self.assertNotIn('source_attribution', doc['competitions']['champ'])

    def test_a_failed_check_relabels_nothing(self):
        doc = {'competitions': {'german-cup': entry(EMPTY)}}
        def boom(cid):
            raise RuntimeError('network down')
        self.assertEqual(B.fix_unattributed_source(doc, fetcher=boom), 0)
        self.assertEqual(doc['competitions']['german-cup']['scorers'][0]['source'], '365scores')


if __name__ == '__main__':
    unittest.main()
