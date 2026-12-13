#!/usr/bin/env python3
"""The source credited with a name and the page the name rests on may not name different sites in silence.

2026-12-13: 14 served rows carried `said_by: ysscores` beside a page on btolat, elgoal, goal.com or live-feed.
Both fields look like provenance, so a reader cannot see that the pair contradicts itself. The page host goes on
the row beside the credit and the row says the two do not match.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

NAME = 'علي محمد علي'
WHEN = '2026-12-07T08:46:00Z'
ELGOAL = 'https://elgoal.net/%D9%85%D8%B9%D9%84%D9%82%D9%8A%D9%86/'
YSS = 'https://www.ysscores.com/ar/match/5795550/Leeds-United-vs-Ipswich-Town'


def row(url, said_by='ysscores'):
    prov = {'source': 'match_channels', 'source_url': url, 'read_at_utc': WHEN}
    if said_by:
        prov['said_by'] = said_by
    ch = {'pairs': [{'channel': 'beIN 2', 'commentator': NAME, 'commentator_source': said_by}]} if said_by else {}
    return {'match_key': '2026-12-05|15:00|ys:8463|ys:9902', 'commentator_ar': NAME,
            'commentator_provenance': prov, '_ch': ch}


class TheCreditAndThePage(unittest.TestCase):
    def test_a_credit_on_another_site_is_marked(self):
        rec = row(ELGOAL)
        B.settle_commentator_provenance(rec, rec.pop('_ch', {}))
        prov = rec['commentator_provenance']
        self.assertTrue(prov.get('said_by_page_mismatch'))
        self.assertEqual(prov.get('said_by_page_host'), 'elgoal.net')
        self.assertEqual(prov.get('said_by'), 'ysscores')

    def test_a_credit_on_its_own_site_is_not_marked(self):
        rec = row(YSS)
        B.settle_commentator_provenance(rec, rec.pop('_ch', {}))
        prov = rec['commentator_provenance']
        self.assertNotIn('said_by_page_mismatch', prov)
        self.assertNotIn('said_by_page_host', prov)

    def test_a_row_with_no_credit_is_not_marked(self):
        rec = row(ELGOAL, said_by=None)
        B.settle_commentator_provenance(rec, rec.pop('_ch', {}))
        self.assertNotIn('said_by_page_mismatch', rec['commentator_provenance'])

    def test_a_row_with_no_page_is_not_marked(self):
        rec = {'match_key': 'k', 'commentator_ar': NAME,
               'commentator_provenance': {'source': 'match_channels', 'said_by': 'ysscores'}}
        B.settle_commentator_provenance(rec, rec.pop('_ch', {}))
        self.assertNotIn('said_by_page_mismatch', rec['commentator_provenance'])

    def test_the_mark_clears_when_the_page_is_the_credited_site(self):
        rec = row(ELGOAL)
        B.settle_commentator_provenance(rec, rec.pop('_ch', {}))
        rec['commentator_provenance']['source_url'] = YSS
        B.settle_commentator_provenance(rec, rec.pop('_ch', {}))
        self.assertNotIn('said_by_page_mismatch', rec['commentator_provenance'])

    def test_the_line_counts_the_mismatched_rows(self):
        line = B.commentator_provenance_line([
            {'commentator_ar': NAME, 'commentator_provenance': {'source_url': ELGOAL, 'read_at_utc': WHEN,
                                                                'said_by': 'ysscores',
                                                                'said_by_page_mismatch': True}},
            {'commentator_ar': 'محمد بركات', 'commentator_provenance': {'source_url': YSS, 'read_at_utc': WHEN,
                                                                       'said_by': 'ysscores'}},
        ])
        self.assertIn('1 whose credited source is not the page host', line)


if __name__ == '__main__':
    unittest.main()
