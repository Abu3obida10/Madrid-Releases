#!/usr/bin/env python3
"""A name whose evidence is a page of many fixtures says so, beside the page it came from.

2026-12-13: 55 of 329 named rows carried a `source_url` that is not the fixture's own page - a weekly list
(elgoal), a channel guide (live-feed tv-guide), a scores index (btolat.com/match-score), a news table (goal.com) -
and the row said nothing about it. A name read off the fixture's own page and a name taken from a list are not
the same claim. The kind is derived from the url on every build, so a row whose page is replaced cannot keep a
stale kind, and the line counts the rows whose evidence is a list.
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

NAME = 'فهد عريشي'
MATCH_PAGE = 'https://www.ysscores.com/ar/match/5881255/TSG-1899-Hoffenheim-vs-FC-Bayern-Munich'
LIST_PAGE = 'https://elgoal.net/%D9%85%D8%B9%D9%84%D9%82%D9%8A%D9%86-%D9%85%D8%A8%D8%A7%D8%B1%D9%8A%D8%A7%D8%AA/'


def row(url=None, when='2026-12-13T03:33:20Z', name=NAME):
    prov = {'source': 'elgoal_weekly', 'source_label': 'pipeline/elgoal_weekly.json'}
    if url:
        prov['source_url'] = url
    if when:
        prov['read_at_utc'] = when
    return {'match_key': '2026-12-13|16:30|ys:8226|ys:9823', 'commentator_ar': name,
            'commentator_provenance': prov}


class TheKindOfPageBehindAName(unittest.TestCase):
    def test_a_fixture_page_is_a_match_page(self):
        self.assertEqual(B.commentator_source_kind(MATCH_PAGE), 'match_page')

    def test_a_filgoal_fixture_page_is_a_match_page(self):
        self.assertEqual(B.commentator_source_kind('https://www.filgoal.com/matches/376736'), 'match_page')

    def test_a_weekly_list_is_a_list_page(self):
        self.assertEqual(B.commentator_source_kind(LIST_PAGE), 'list_page')

    def test_a_channel_guide_is_a_list_page(self):
        self.assertEqual(B.commentator_source_kind('https://live-feed.net/tv-guide'), 'list_page')

    def test_a_scores_index_with_no_fixture_id_is_a_list_page(self):
        # the word "match" in the path is not a fixture id: this page carries every match of the day
        self.assertEqual(B.commentator_source_kind('https://www.btolat.com/match-score'), 'list_page')

    def test_no_url_is_no_kind(self):
        self.assertIsNone(B.commentator_source_kind(''))
        self.assertIsNone(B.commentator_source_kind(None))

    def test_the_kind_goes_on_the_row_beside_the_page(self):
        rec = row(LIST_PAGE)
        B.settle_commentator_provenance(rec, {})
        self.assertEqual(rec['commentator_provenance']['source_kind'], 'list_page')
        self.assertEqual(rec['commentator_provenance']['source_url'], LIST_PAGE)

    def test_a_page_replaced_by_a_fixture_page_flips_the_kind(self):
        rec = row(LIST_PAGE)
        B.settle_commentator_provenance(rec, {})
        rec['commentator_provenance']['source_url'] = MATCH_PAGE
        B.settle_commentator_provenance(rec, {})
        self.assertEqual(rec['commentator_provenance']['source_kind'], 'match_page')

    def test_a_row_with_no_page_carries_no_kind(self):
        rec = row()
        B.settle_commentator_provenance(rec, {})
        self.assertNotIn('source_kind', rec['commentator_provenance'])

    def test_the_line_counts_the_rows_whose_evidence_is_a_list(self):
        line = B.commentator_provenance_line([
            {'commentator_ar': NAME, 'commentator_provenance': {'source_url': LIST_PAGE, 'read_at_utc': 'x',
                                                                'source_kind': 'list_page'}},
            {'commentator_ar': 'محمد بركات', 'commentator_provenance': {'source_url': MATCH_PAGE, 'read_at_utc': 'x',
                                                                       'source_kind': 'match_page'}},
        ])
        self.assertIn('1 from a list page', line)


if __name__ == '__main__':
    unittest.main()
