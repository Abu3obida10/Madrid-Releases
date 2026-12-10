#!/usr/bin/env python3
"""A name on the card says who said it, or says that nobody did - and a page a file already holds is joined.

2026-12-10 04:24: ten names were traced to the file that carried them and the trace stopped there.
`commentator_provenance.source` is the LANE that supplied the value (it drives COMMENTATOR_RANK, and six tests
assert it), `source_label` is the file that lane read - and neither answers the question a wrong name raises:
who said it. The pair records that in `commentator_source` and the centre never read it. These tests hold the
four orders: the source goes on the row, the absence is written where the source would be, the 35 pages that a
committed file already holds are joined instead of re-read, and two names for one man are a state on the row.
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
PAGE = {'source_url': 'https://www.ysscores.com/ar/match/5795550/Leeds-United-vs-Ipswich-Town',
        'read_at_utc': '2026-12-09T22:58:31Z'}


def row(**kw):
    rec = {'match_key': '2026-12-05|15:00|ys:8463|ys:9902', 'commentator_ar': NAME,
           'commentator_provenance': {'source': 'live_lane_commentator', 'source_label': 'match_live.json'}}
    rec.update(kw)
    return rec


class TheSourceOfTheName(unittest.TestCase):
    def test_the_pair_source_goes_on_the_row(self):
        rec = row()
        ch = {'pairs': [{'channel': 'beIN 2', 'commentator': NAME, 'commentator_source': 'btolat'}]}
        B.settle_commentator_provenance(rec, ch)
        prov = rec['commentator_provenance']
        self.assertEqual(prov['said_by'], 'btolat')
        self.assertNotIn('said_by_absent', prov)
        # the lane key is untouched: it is what COMMENTATOR_RANK reads
        self.assertEqual(prov['source'], 'live_lane_commentator')

    def test_one_named_source_list_is_one_source(self):
        self.assertEqual(B.commentator_said_by({'commentator': NAME, 'commentator_sources': ['d_s29']}),
                         ('d_s29', None))

    def test_two_sources_are_not_one_source(self):
        said, absent = B.commentator_said_by({'commentator': NAME, 'commentator_sources': ['d_s29', 'btolat']})
        self.assertIsNone(said)
        self.assertEqual(absent, 'several_sources_named')

    def test_evidence_speaks_only_when_it_carries_this_name(self):
        same = {'commentator': NAME, 'commentator_evidence': {'btolat': {'name': NAME, 'url': PAGE['source_url'],
                                                                        'read_at': PAGE['read_at_utc']}}}
        self.assertEqual(B.commentator_said_by(same), ('btolat', None))
        other = {'commentator': NAME, 'commentator_evidence': {'btolat': {'name': 'جواد بدة'}}}
        self.assertEqual(B.commentator_said_by(other), (None, B.COMMENTATOR_SAID_BY_ABSENT))

    def test_a_pair_that_names_no_source_says_so(self):
        rec = row()
        B.settle_commentator_provenance(rec, {'pairs': [{'channel': 'beIN 2', 'commentator': NAME}]})
        prov = rec['commentator_provenance']
        self.assertNotIn('said_by', prov)
        self.assertEqual(prov['said_by_absent'], B.COMMENTATOR_SAID_BY_ABSENT)

    def test_no_pair_at_all_is_its_own_reason(self):
        rec = row()
        B.settle_commentator_provenance(rec, {})
        self.assertEqual(rec['commentator_provenance']['said_by_absent'], 'no_pair')

    def test_a_name_never_goes_out_with_neither_field(self):
        """The order's own test: no name may leave without saying who said it, or that nobody did."""
        for ch in ({}, {'pairs': []}, {'pairs': [{'commentator': NAME}]},
                   {'pairs': [{'commentator': NAME, 'commentator_source': 'ysscores'}]}):
            rec = row()
            B.settle_commentator_provenance(rec, ch)
            prov = rec['commentator_provenance']
            self.assertTrue(prov.get('said_by') or prov.get('said_by_absent'),
                            'a name went out with neither said_by nor said_by_absent: %r' % (ch,))


class ThePageAFileAlreadyHolds(unittest.TestCase):
    def test_a_page_in_a_committed_file_is_joined_not_reread(self):
        rec = row()
        B.settle_commentator_provenance(rec, {}, {rec['match_key']: [
            (B.fold_person_name('شخص تاني'), 'https://example.test/other', '2026-12-09T01:00:00Z', 'x.json'),
            (B.fold_person_name(NAME), PAGE['source_url'], PAGE['read_at_utc'], 'pipeline/channel_evidence.json')]})
        prov = rec['commentator_provenance']
        self.assertEqual(prov['source_url'], PAGE['source_url'])
        self.assertEqual(prov['read_at_utc'], PAGE['read_at_utc'])
        self.assertEqual(prov['page_joined_from'], 'pipeline/channel_evidence.json')

    def test_a_page_for_another_name_is_not_joined(self):
        rec = row()
        B.settle_commentator_provenance(rec, {}, {rec['match_key']: [
            (B.fold_person_name('جواد بدة'), PAGE['source_url'], PAGE['read_at_utc'], 'x.json')]})
        self.assertNotIn('source_url', rec['commentator_provenance'])

    def test_a_page_the_row_already_carries_is_never_replaced(self):
        rec = row(commentator_provenance={'source': 'match_channels', 'source_label': 'match_channels.json',
                                          'source_url': 'https://example.test/mine',
                                          'read_at_utc': '2026-12-01T00:00:00Z'})
        B.settle_commentator_provenance(rec, {}, {rec['match_key']: [
            (B.fold_person_name(NAME), PAGE['source_url'], PAGE['read_at_utc'], 'x.json')]})
        self.assertEqual(rec['commentator_provenance']['source_url'], 'https://example.test/mine')

    def test_the_pairs_own_evidence_outranks_a_join(self):
        rec = row()
        ch = {'pairs': [{'commentator': NAME, 'commentator_source': 'btolat',
                         'commentator_evidence': {'btolat': {'name': NAME,
                                                             'url': 'https://www.btolat.com/match-score',
                                                             'read_at': '2026-12-05T10:34+02:00'}}}]}
        B.settle_commentator_provenance(rec, ch, {rec['match_key']: [
            (B.fold_person_name(NAME), PAGE['source_url'], PAGE['read_at_utc'], 'x.json')]})
        prov = rec['commentator_provenance']
        self.assertEqual(prov['source_url'], 'https://www.btolat.com/match-score')
        self.assertEqual(prov['page_joined_from'], 'pairs[].commentator_evidence.btolat')


class TwoNamesForOneMatch(unittest.TestCase):
    def test_a_different_person_is_a_state_on_the_row(self):
        rec = row()
        B.apply_commentator_dispute(rec, {'name_ar': 'جواد بدة', 'source_url': PAGE['source_url'],
                                          'read_at_utc': PAGE['read_at_utc'], 'source': 'filgoal_match_page'})
        self.assertEqual(rec['commentator_state'], 'disputed')
        self.assertEqual(rec['commentator_ar'], NAME)          # the card keeps the name it carries
        self.assertEqual(len(rec['commentator_dispute']['values']), 2)

    def test_a_spelling_is_a_variant_not_a_dispute(self):
        rec = row(commentator_ar='محمد المبروكي')
        B.apply_commentator_dispute(rec, {'name_ar': 'محمد مبروكي', 'source': 'filgoal_match_page',
                                          'source_url': PAGE['source_url'],
                                          'read_at_utc': PAGE['read_at_utc']})
        self.assertIn('commentator_name_variant', rec)
        self.assertNotIn('commentator_dispute', rec)
        self.assertNotEqual(rec.get('commentator_state'), 'disputed')

    def test_agreement_clears_the_state_it_set(self):
        rec = row(commentator_state='announced')
        B.apply_commentator_dispute(rec, {'name_ar': 'جواد بدة', 'source': 'filgoal_match_page',
                                          'source_url': PAGE['source_url'],
                                          'read_at_utc': PAGE['read_at_utc']})
        self.assertEqual(rec['commentator_state'], 'disputed')
        B.apply_commentator_dispute(rec, {'name_ar': NAME, 'source': 'filgoal_match_page',
                                          'source_url': PAGE['source_url'],
                                          'read_at_utc': PAGE['read_at_utc']})
        self.assertEqual(rec['commentator_state'], 'announced')
        self.assertNotIn('commentator_dispute', rec)


if __name__ == '__main__':
    unittest.main()
