#!/usr/bin/env python3
"""A page that was read and printed nobody says so, and a page that only agrees is a confirmation.

2026-12-10: 65 of the 225 names had a page that was read and printed no commentator, and
the row said `said_by_absent` - "nobody said this name" - which reads exactly like "nobody looked". A check that
happened and came back empty is information and it goes on the row. The other half is the opposite rule:
a page that prints the SAME name confirms it and is not the page the name came from, so it is recorded in
`commentator_confirmed_by` and `page_not_recorded` stays where it is. These tests hold both, and hold the line
between them: a filgoal page must never be joined as the source of a name.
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

NAME = 'محمد بركات'
KEY = '2026-12-05|15:00|ys:8463|ys:9902'
PAGE = 'https://www.ysscores.com/ar/match/5795550/Leeds-United-vs-Ipswich-Town'
WHEN = '2026-12-09T22:58:31Z'


def row(**kw):
    rec = {'match_key': KEY, 'commentator_ar': NAME,
           'commentator_provenance': {'source': 'live_lane_commentator', 'source_label': 'match_live.json'}}
    rec.update(kw)
    return rec


class TheReadThatPrintedNobody(unittest.TestCase):
    def test_an_empty_read_is_recorded_with_its_page_and_time(self):
        rec = row()
        B.settle_commentator_provenance(rec, {}, {KEY: [('', PAGE, WHEN, 'data/filgoal_match_pages.json')]})
        prov = rec['commentator_provenance']
        self.assertEqual(prov['name_checked_no_name'],
                         {'source_url': PAGE, 'read_at_utc': WHEN, 'read_from': 'data/filgoal_match_pages.json'})
        # the empty read is not a page for the name: the gap stays marked
        B.mark_commentator_page_not_recorded(rec)
        self.assertTrue(rec['commentator_provenance']['page_not_recorded'])

    def test_a_page_that_printed_another_name_is_not_a_check_that_printed_nobody(self):
        rec = row()
        B.settle_commentator_provenance(rec, {}, {KEY: [(B.fold_person_name('جواد بدة'), PAGE, WHEN, 'x.json')]})
        self.assertNotIn('name_checked_no_name', rec['commentator_provenance'])
        self.assertNotIn('source_url', rec['commentator_provenance'])

    def test_a_joined_page_clears_the_empty_check(self):
        rec = row()
        B.settle_commentator_provenance(rec, {}, {KEY: [(B.fold_person_name(NAME), PAGE, WHEN, 'a.json'),
                                                       ('', 'https://example.test/empty', WHEN, 'b.json')]})
        prov = rec['commentator_provenance']
        self.assertEqual(prov['source_url'], PAGE)
        self.assertNotIn('name_checked_no_name', prov)


class ThePageThatOnlyAgrees(unittest.TestCase):
    def test_a_page_printing_the_same_name_confirms_and_is_not_the_source(self):
        rec = row()
        fg = {'name_ar': NAME, 'source': 'filgoal_match_page', 'source_label': 'data/filgoal_match_pages.json',
              'source_url': 'https://www.filgoal.com/matches/374223', 'read_at_utc': '2026-12-07T00:48:58Z'}
        B.settle_commentator_provenance(rec, {}, None, fg)
        prov = rec['commentator_provenance']
        self.assertEqual(prov['commentator_confirmed_by']['source_url'], 'https://www.filgoal.com/matches/374223')
        self.assertEqual(prov['commentator_confirmed_by']['name_ar'], NAME)
        self.assertNotIn('source_url', prov, 'a confirmation was joined as the source of the name')
        B.mark_commentator_page_not_recorded(rec)
        self.assertTrue(prov['page_not_recorded'], 'the gap was cleared by a page that only agrees')

    def test_a_page_printing_another_name_confirms_nothing(self):
        rec = row()
        B.settle_commentator_provenance(rec, {}, None, {'name_ar': 'جواد بدة', 'source': 'filgoal_match_page',
                                                        'source_url': 'https://www.filgoal.com/matches/1',
                                                        'read_at_utc': WHEN})
        self.assertNotIn('commentator_confirmed_by', rec['commentator_provenance'])

    def test_a_spelling_difference_still_confirms(self):
        rec = row(commentator_ar='محمد المبروكي')
        B.settle_commentator_provenance(rec, {}, None, {'name_ar': 'محمد مبروكي', 'source': 'filgoal_match_page',
                                                        'source_url': 'https://www.filgoal.com/matches/2',
                                                        'read_at_utc': WHEN})
        self.assertIn('commentator_confirmed_by', rec['commentator_provenance'])


class TheLineThatCountsThem(unittest.TestCase):
    def test_the_four_states_are_counted(self):
        rows = [row(),
                row(commentator_provenance={'source_url': PAGE, 'read_at_utc': WHEN, 'said_by': 'btolat'}),
                row(commentator_provenance={'said_by_absent': 'no_pair',
                                            'name_checked_no_name': {'source_url': PAGE}}),
                {'commentator_ar': None}]
        line = B.commentator_provenance_line(rows)
        self.assertIn('3 named', line)
        self.assertIn('1 with a page and a read time', line)
        self.assertIn('2 with no page (1 of them checked and printed nobody)', line)
        self.assertIn('1 with a named source', line)



class TheIndexSaysWhatThePagePrinted(unittest.TestCase):
    """The index and the settle step have to agree on what an empty name
    means. A filgoal page that printed a name was indexed as empty, so the 42 rows whose page printed a
    commentator were recorded as "checked and printed nobody". These tests hold the loader's own contract."""

    def setUp(self):
        import json
        import tempfile
        self.tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'matches': {
            'printed': {'source_url': 'https://www.filgoal.com/matches/1', 'read_at_utc': WHEN,
                        'aux': {'commentator': 'مشاري القرني'}},
            'empty': {'source_url': 'https://www.filgoal.com/matches/2', 'read_at_utc': WHEN, 'aux': {}},
            'failed': {'source_url': 'https://www.filgoal.com/matches/3', 'read_at_utc': WHEN, 'error': 'boom'},
        }}, self.tmp)
        self.tmp.close()
        self._orig = B.FILGOAL_PAGES
        B.FILGOAL_PAGES = self.tmp.name
        self.index = B.load_commentator_page_index()

    def tearDown(self):
        import os
        B.FILGOAL_PAGES = self._orig
        os.unlink(self.tmp.name)

    def test_a_page_that_printed_a_name_is_indexed_with_that_name_and_marked_confirmation(self):
        entry = self.index['printed'][0]
        self.assertEqual(entry[0], B.fold_person_name('مشاري القرني'))
        self.assertEqual(entry[4], 'confirmation')

    def test_a_page_that_printed_nobody_is_indexed_empty(self):
        entry = self.index['empty'][0]
        self.assertEqual(entry[0], '')
        self.assertEqual(entry[4], 'checked')

    def test_a_failed_read_is_not_indexed(self):
        self.assertNotIn('failed', self.index)

    def test_a_confirmation_never_becomes_the_page_the_name_came_from(self):
        rec = row()
        B.settle_commentator_provenance(rec, {}, self.index, {'name_ar': 'مشاري القرني',
                                                              'source_url': 'https://www.filgoal.com/matches/1',
                                                              'read_at_utc': WHEN})
        prov = rec['commentator_provenance']
        self.assertNotIn('source_url', prov)
        self.assertNotIn('name_checked_no_name', prov)

    def test_a_different_printed_name_is_not_a_check_that_printed_nobody(self):
        rec = row(match_key='printed')
        B.settle_commentator_provenance(rec, {}, self.index, None)
        prov = rec['commentator_provenance']
        self.assertNotIn('name_checked_no_name', prov)
        self.assertNotIn('source_url', prov)

    def test_an_empty_page_still_records_the_check(self):
        rec = row(match_key='empty')
        B.settle_commentator_provenance(rec, {}, self.index, None)
        self.assertIn('name_checked_no_name', rec['commentator_provenance'])

    def test_a_source_page_still_joins_the_name(self):
        rec = row(match_key='printed')
        B.settle_commentator_provenance(
            rec, {}, {'printed': [(B.fold_person_name(NAME), 'https://x/1', WHEN, 'data/channel_fill.json',
                                   'source')]})
        self.assertEqual(rec['commentator_provenance']['source_url'], 'https://x/1')

if __name__ == '__main__':
    unittest.main()
