#!/usr/bin/env python3
"""One label said "no page" about eight different situations. Each one now says what it is.

2026-12-10: `page_not_recorded` counted the names with no page and said nothing about
why, so a page that was read and printed nobody, a page that failed to read, a page a committed file holds but
which does not match the pair, a source that publishes no commentator for a finished match, and a fixture with no
page at all all read the same. The row now carries `commentator_page_state` and the page behind it, so the
question "why has this match no commentator?" has an answer on the row.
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

KEY = '2026-12-05|15:00|ys:8463|ys:9902'
NAME = 'محمد بركات'
PAGE = 'https://www.filgoal.com/matches/374223'
WHEN = '2026-12-09T22:58:31Z'
YS = 'https://www.ysscores.com/ar/match/5795550/Leeds-United-vs-Ipswich-Town'


def row(**kw):
    rec = {'match_key': KEY, 'commentator_ar': NAME, 'status': 'finished', 'source_url': YS,
           'read_at_utc': WHEN, 'commentator_provenance': {'source': 'match_channels'}}
    rec.update(kw)
    return rec


def page(**kw):
    out = {'name_ar': '', 'source_url': PAGE, 'read_at_utc': WHEN, 'error': '',
           'read_from': 'data/filgoal_match_pages.json'}
    out.update(kw)
    return out


class TheEightStates(unittest.TestCase):
    def test_a_page_that_printed_the_same_name_is_a_confirmation(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page(name_ar=NAME)})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')
        self.assertEqual(rec['commentator_page_evidence']['name_ar'], NAME)

    def test_a_page_that_printed_another_name_keeps_both_names(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page(name_ar='جواد بده')})
        self.assertEqual(rec['commentator_page_state'], 'sources_disagree')
        ev = rec['commentator_page_evidence']
        self.assertEqual(ev['name_on_the_card'], NAME)
        self.assertEqual(ev['name_on_the_page'], 'جواد بده')

    def test_a_page_that_printed_nobody_says_so_with_its_time(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page()})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')
        self.assertEqual(rec['commentator_page_evidence']['read_at_utc'], WHEN)

    def test_a_failed_read_keeps_the_error(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {KEY: page(error='HTTP 503')})
        self.assertEqual(rec['commentator_page_state'], 'page_read_failed')
        self.assertEqual(rec['commentator_page_evidence']['error'], 'HTTP 503')

    def test_a_page_in_a_store_that_could_not_be_attached_is_not_a_missing_page(self):
        rec = row(source_url='')
        B.settle_commentator_page_state(rec, {KEY: [('', 'https://x/1', WHEN, 'channel_ys_layer.json', 'checked')]}, {})
        self.assertEqual(rec['commentator_page_state'], 'page_in_store_not_attached')
        self.assertEqual(rec['commentator_page_evidence']['read_from'], 'channel_ys_layer.json')

    def test_a_source_that_publishes_no_commentator_for_a_finished_match_says_that(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')
        self.assertIn('no broadcaster', rec['commentator_page_evidence']['why'])

    def test_a_fixture_with_no_page_at_all_says_no_link(self):
        rec = row(source_url='')
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'no_link')

    def test_a_fixture_whose_page_says_nothing_about_the_name_says_no_page_found(self):
        rec = row(source_url='https://www.kooora.com/?m=1')
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'no_page_found')

    def test_a_row_that_has_the_page_for_its_name_carries_no_state(self):
        rec = row(commentator_provenance={'source_url': PAGE, 'read_at_utc': WHEN},
                  commentator_page_state='no_page_found', commentator_page_evidence={'x': 1})
        B.settle_commentator_page_state(rec, {}, {})
        self.assertNotIn('commentator_page_state', rec)
        self.assertNotIn('commentator_page_evidence', rec)

    def test_a_row_with_no_name_carries_no_state(self):
        rec = row(commentator_ar=None)
        B.settle_commentator_page_state(rec, {}, {})
        self.assertNotIn('commentator_page_state', rec)

    def test_a_legacy_key_finds_the_page(self):
        rec = row(match_key='2026-12-05|15:00|ys:1|ys:2', legacy_keys=['old|key'])
        B.settle_commentator_page_state(rec, {}, {'old|key': page()})
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_the_state_moves_when_the_page_arrives(self):
        rec = row()
        B.settle_commentator_page_state(rec, {}, {})
        self.assertEqual(rec['commentator_page_state'], 'source_publishes_no_commentator')
        B.settle_commentator_page_state(rec, {}, {KEY: page(name_ar=NAME)})
        self.assertEqual(rec['commentator_page_state'], 'page_printed_the_name')


class TheLineCountsTheStates(unittest.TestCase):
    def test_every_state_is_counted_on_the_line(self):
        rows = [row(commentator_page_state='page_read_no_name'),
                row(commentator_page_state='page_read_no_name'),
                row(commentator_page_state='page_read_failed'),
                row(commentator_provenance={'source_url': PAGE, 'read_at_utc': WHEN}),
                {'commentator_ar': None}]
        line = B.commentator_provenance_line(rows)
        self.assertIn('4 named', line)
        self.assertIn('page_read_no_name 2', line)
        self.assertIn('page_read_failed 1', line)

    def test_the_states_are_the_eight_documented_ones(self):
        self.assertEqual(len(B.COMMENTATOR_PAGE_STATES), 8)
        self.assertEqual(len(set(B.COMMENTATOR_PAGE_STATES)), 8)


if __name__ == '__main__':
    unittest.main()
