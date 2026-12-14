#!/usr/bin/env python3
"""A read that comes back "no name" does not erase a name that is on the row.

Owner 2026-12-14 06:46 Cairo (parent): four fixtures named at 18:45Z and 20:44Z carried no name again on the
04:39Z build, and their own pages still printed the names at 04:45Z. Two writers had removed them, and neither
had read the page that gave the name: the review behind eleven of its 27 decisions stood on a filgoal page for a
name read off ysscores, and sixteen stood on no page at all; the fill read any row without a name as a
withdrawal, whether or not that row had looked.

The rule these tests hold, in the owner's words: a name stays unless the absence is a read of the name's own page
that kept the commentator box and printed nobody, and that read is newer than the one that gave the name. A row
that already lost its name to an absence that is not a read gets it back with the page and the moment written
beside it.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as m  # noqa: E402
import commentator_absence as a  # noqa: E402
import merge_channel_fill as mcf  # noqa: E402

YS = 'https://www.ysscores.com/ar/match/5996786/El-Gouna-FC-vs-Abo-Qir-Fertilizers'
YS_PLACEHOLDER = 'https://www.ysscores.com/ar/match/5996786/x'
FG = 'https://www.filgoal.com/matches/375962'


def a_row(**kw):
    rec = {'match_key': '2026-12-15|15:00|ys:178268|ys:316504', 'commentator_ar': 'محمد محمود عفيفي',
           'commentator_state': 'announced', 'commentators': [],
           'commentator_provenance': {'source': 'match_channels', 'source_url': YS,
                                      'read_at_utc': '2026-12-13T20:44:06Z'}}
    rec.update(kw)
    return rec


def a_decision(**kw):
    rv = {'match_key': '2026-12-15|15:00|ys:178268|ys:316504', 'reason': 'unverified_on_own_source',
          'page_state': 'page_read_no_name', 'evidence_url': FG,
          'evidence_read_at': '2026-12-13T02:17:07Z', 'reviewed_at': '2026-12-13T07:25:00Z'}
    rv.update(kw)
    return rv


class ThePageIdentity(unittest.TestCase):
    def test_the_slug_is_display_text_and_the_number_is_the_page(self):
        self.assertEqual(a.page_identity(YS), a.page_identity(YS_PLACEHOLDER))

    def test_two_sites_are_two_pages(self):
        self.assertNotEqual(a.page_identity(YS), a.page_identity(FG))

    def test_a_placeholder_slug_is_recognised(self):
        self.assertTrue(a.is_a_placeholder_slug(YS_PLACEHOLDER))
        self.assertFalse(a.is_a_placeholder_slug(YS))


class TheDecisionItself(unittest.TestCase):
    def test_another_pages_silence_is_not_this_names_absence(self):
        may, why = a.may_remove_a_name(a.read_from_a_review(a_decision()), name_page=YS,
                                       name_read_at='2026-12-13T20:44:06Z')
        self.assertFalse(may)
        self.assertIn('another_page', why)

    def test_a_decision_with_no_page_is_not_a_read(self):
        may, why = a.may_remove_a_name(a.read_from_a_review(a_decision(page_state='no_link', evidence_url=None)),
                                       name_page=YS)
        self.assertFalse(may)
        self.assertIn('no_page', why)

    def test_a_page_with_no_commentator_box_is_not_an_absence_of_this_name(self):
        may, why = a.may_remove_a_name(
            a.read_from_a_review(a_decision(page_state='page_has_no_broadcast_block')), name_page=YS)
        self.assertFalse(may)
        self.assertIn('not_a_read', why)

    def test_a_placeholder_slug_read_is_refused_even_on_the_same_fixture(self):
        may, why = a.may_remove_a_name(
            a.read_from_a_review(a_decision(evidence_url=YS_PLACEHOLDER)), name_page=YS,
            name_read_at='2026-12-13T20:44:06Z')
        self.assertFalse(may)
        self.assertIn('placeholder_slug', why)

    def test_an_older_read_of_the_own_page_does_not_take_the_name_off(self):
        may, why = a.may_remove_a_name(
            a.read_from_a_review(a_decision(evidence_url=YS, evidence_read_at='2026-12-13T02:17:07Z')),
            name_page=YS, name_read_at='2026-12-13T20:44:06Z')
        self.assertFalse(may)
        self.assertIn('older_than_the_name', why)

    def test_the_names_own_page_read_later_and_printing_nobody_does_take_it_off(self):
        may, why = a.may_remove_a_name(
            a.read_from_a_review(a_decision(evidence_url=YS, evidence_read_at='2026-12-14T02:00:00Z')),
            name_page=YS, name_read_at='2026-12-13T20:44:06Z')
        self.assertTrue(may, why)

    def test_a_sentence_in_the_read_time_is_not_a_moment(self):
        may, why = a.may_remove_a_name(
            a.read_from_a_review(a_decision(evidence_url=YS, evidence_read_at='read on the 13th')),
            name_page=YS)
        self.assertFalse(may)
        self.assertIn('no_read_time', why)


class TheReviewMayNotBlankWhatItDidNotRead(unittest.TestCase):
    def test_a_name_stays_when_the_decision_stands_on_another_page(self):
        rec = a_row()
        m.settle_commentator_against_its_own_page([rec], {rec['match_key']: a_decision()})
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')
        self.assertNotIn('commentator_replaced', rec)
        self.assertIn('another_page', rec['commentator_review_refused']['why'])

    def test_a_name_stays_when_the_decision_names_no_page(self):
        rec = a_row()
        m.settle_commentator_against_its_own_page(
            [rec], {rec['match_key']: a_decision(page_state='no_link', evidence_url=None)})
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')
        self.assertIn('no_page', rec['commentator_review_refused']['why'])

    def test_the_second_build_changes_nothing(self):
        rec = a_row()
        review = {rec['match_key']: a_decision()}
        m.settle_commentator_against_its_own_page([rec], review)
        once = json.dumps(rec, sort_keys=True, ensure_ascii=False)
        m.settle_commentator_against_its_own_page([rec], review)
        self.assertEqual(once, json.dumps(rec, sort_keys=True, ensure_ascii=False))

    def test_a_name_whose_own_page_printed_nobody_is_still_taken_off(self):
        rec = a_row()
        rv = a_decision(evidence_url=YS, evidence_read_at='2026-12-14T02:00:00Z')
        m.settle_commentator_against_its_own_page([rec], {rec['match_key']: rv})
        self.assertIsNone(rec['commentator_ar'])
        self.assertEqual(rec['commentator_replaced']['from'], 'محمد محمود عفيفي')

    def test_a_name_taken_off_by_a_refused_decision_comes_back_with_its_page(self):
        rec = a_row(commentator_ar=None, commentator_state='not_announced_yet',
                    commentator_replaced={'from': 'محمد محمود عفيفي', 'reason': 'unverified_on_own_source',
                                          'at': '2026-12-13T07:25:00Z', 'evidence_url': FG,
                                          'evidence_read_at': '2026-12-13T02:17:07Z'})
        m.settle_commentator_against_its_own_page([rec], {rec['match_key']: a_decision()})
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')
        self.assertEqual(rec['commentator_state'], 'announced')
        self.assertEqual(rec['commentator_restored']['page'], YS)
        self.assertEqual(rec['commentator_restored']['at'], '2026-12-13T20:44:06Z')
        self.assertIn('another_page', rec['commentator_restored']['why'])

    def test_a_name_with_no_page_behind_it_is_not_put_back(self):
        rec = a_row(commentator_ar=None, commentator_state='not_announced_yet',
                    commentator_provenance={'source': 'match_channels', 'source_label': 'match_channels.json'},
                    commentator_replaced={'from': 'محمد محمود عفيفي', 'reason': 'unverified_on_own_source',
                                          'at': '2026-12-13T07:25:00Z', 'evidence_url': None,
                                          'evidence_read_at': '2026-12-11T15:53:28Z'})
        m.settle_commentator_against_its_own_page([rec], {rec['match_key']: a_decision(page_state='no_link',
                                                                                      evidence_url=None)})
        self.assertIsNone(rec['commentator_ar'])
        self.assertNotIn('commentator_restored', rec)
        self.assertIn('commentator_review_refused', rec)


class ARowWithNoNameSaysItWasRead(unittest.TestCase):
    """Owner 2026-12-14 06:54 Cairo (parent): a page that printed «غير مدرج» is a result, and the row has to carry
    the check that produced it - the state, the block and the moment - so nobody counts it as a gap."""

    def test_a_not_listed_row_carries_the_check_the_lane_made(self):
        block = {'source_url': YS, 'read_at_utc': '2026-12-14T04:48:10Z', 'read_from': 'commentator_lane'}
        row = {'match_key': 'k'}
        wrote = mcf.merge_commentator_fill_row(row, {'state': 'not_listed', 'page_url': YS,
                                                     'read_at': '2026-12-14T04:48:10Z', 'display': 'مش مدرج',
                                                     'name_checked_no_name': block})
        self.assertIn('not_listed', wrote)
        self.assertEqual(row['commentator_state'], 'not_listed')
        self.assertEqual(row['commentator_read_at_utc'], '2026-12-14T04:48:10Z')
        self.assertEqual(row['name_checked_no_name'], block)

    def test_the_check_is_built_from_the_page_when_the_lane_sends_none(self):
        row = {'match_key': 'k'}
        mcf.merge_commentator_fill_row(row, {'state': 'not_listed', 'page_url': YS,
                                             'read_at': '2026-12-14T04:48:10Z', 'display': 'مش مدرج'})
        self.assertEqual(row['name_checked_no_name']['source_url'], YS)
        self.assertEqual(row['name_checked_no_name']['read_at_utc'], '2026-12-14T04:48:10Z')

    def test_the_second_build_changes_nothing(self):
        row = {'match_key': 'k'}
        r = {'state': 'not_listed', 'page_url': YS, 'read_at': '2026-12-14T04:48:10Z', 'display': 'مش مدرج'}
        mcf.merge_commentator_fill_row(row, r)
        once = json.dumps(row, sort_keys=True, ensure_ascii=False)
        mcf.merge_commentator_fill_row(row, r)
        self.assertEqual(once, json.dumps(row, sort_keys=True, ensure_ascii=False))


class TheNewestReadOfTheSamePageWins(unittest.TestCase):
    """Owner 2026-12-14 06:52 Cairo (parent): the later read of the name's own page beats the rule about the
    review, and a row that holds both is reported instead of being put back by a build."""

    def test_a_later_read_of_the_same_page_holds_the_name_back(self):
        rec = a_row(commentator_ar=None, commentator_state='not_announced_yet',
                    commentator_page_evidence={'source_url': YS_PLACEHOLDER, 'read_at_utc': '2026-12-14T02:00:00Z',
                                               'read_from': 'data/filgoal_match_pages.json'},
                    commentator_replaced={'from': 'محمد محمود عفيفي', 'reason': 'unverified_on_own_source',
                                          'at': '2026-12-13T07:25:00Z', 'evidence_url': FG,
                                          'evidence_read_at': '2026-12-13T02:17:07Z'})
        m.settle_commentator_against_its_own_page([rec], {rec['match_key']: a_decision()})
        self.assertIsNone(rec['commentator_ar'])
        self.assertNotIn('commentator_restored', rec)
        self.assertTrue(rec['commentator_restore_held']['for_a_person'])
        self.assertEqual(rec['commentator_restore_held']['later_read']['read_at_utc'], '2026-12-14T02:00:00Z')

    def test_a_later_read_of_another_page_does_not_hold_it_back(self):
        rec = a_row(commentator_ar=None, commentator_state='not_announced_yet',
                    commentator_page_evidence={'source_url': FG, 'read_at_utc': '2026-12-14T02:00:00Z'},
                    commentator_replaced={'from': 'محمد محمود عفيفي', 'reason': 'unverified_on_own_source',
                                          'at': '2026-12-13T07:25:00Z', 'evidence_url': FG,
                                          'evidence_read_at': '2026-12-13T02:17:07Z'})
        m.settle_commentator_against_its_own_page([rec], {rec['match_key']: a_decision()})
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')
        self.assertNotIn('commentator_restore_held', rec)

    def test_an_older_read_of_the_same_page_does_not_hold_it_back(self):
        rec = a_row(commentator_ar=None, commentator_state='not_announced_yet',
                    commentator_page_evidence={'source_url': YS, 'read_at_utc': '2026-12-13T02:00:00Z'},
                    commentator_replaced={'from': 'محمد محمود عفيفي', 'reason': 'unverified_on_own_source',
                                          'at': '2026-12-13T07:25:00Z', 'evidence_url': FG,
                                          'evidence_read_at': '2026-12-13T02:17:07Z'})
        m.settle_commentator_against_its_own_page([rec], {rec['match_key']: a_decision()})
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')


class TheFillMayNotWithdrawWhatItDidNotRead(unittest.TestCase):
    def fill(self, rows):
        fd, path = tempfile.mkstemp(suffix='.json')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump({'rows': rows}, f, ensure_ascii=False)
        self.addCleanup(os.unlink, path)
        return path

    def test_a_row_with_no_name_and_no_read_does_not_withdraw_the_name(self):
        rec = a_row(commentator_source='commentator_fill.json:announced')
        path = self.fill([{'match_key': rec['match_key'], 'state': 'pending', 'commentator_ar': None}])
        m.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')
        self.assertNotIn('commentator_source_was', rec)
        self.assertIn('no_page', rec['commentator_absence_refused']['why'])

    def test_a_row_that_read_the_page_and_printed_nobody_withdraws_the_name(self):
        rec = a_row(commentator_source='commentator_fill.json:announced')
        path = self.fill([{'match_key': rec['match_key'], 'state': 'not_published_yet', 'commentator_ar': None,
                           'read_at': '2026-12-14T00:54:57Z', 'page_url': YS,
                           'name_checked_no_name': {'source_url': YS, 'read_at_utc': '2026-12-14T00:54:57Z',
                                                    'read_from': 'commentator_lane'}}])
        m.apply_announced_commentators([rec], path)
        self.assertIsNone(rec['commentator_ar'])
        self.assertEqual(rec['commentator_source_was'], 'commentator_fill.json:announced')

    def test_a_read_on_a_placeholder_slug_does_not_withdraw_the_name(self):
        rec = a_row(commentator_source='commentator_fill.json:announced')
        path = self.fill([{'match_key': rec['match_key'], 'state': 'not_published_yet', 'commentator_ar': None,
                           'read_at': '2026-12-14T00:54:57Z', 'page_url': YS_PLACEHOLDER}])
        m.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')
        self.assertIn('placeholder_slug', rec['commentator_absence_refused']['why'])

    def test_the_second_build_changes_nothing(self):
        rec = a_row(commentator_source='commentator_fill.json:announced')
        path = self.fill([{'match_key': rec['match_key'], 'state': 'pending', 'commentator_ar': None}])
        m.apply_announced_commentators([rec], path)
        once = json.dumps(rec, sort_keys=True, ensure_ascii=False)
        m.apply_announced_commentators([rec], path)
        self.assertEqual(once, json.dumps(rec, sort_keys=True, ensure_ascii=False))


class TheCentreSaysAPagePrintedNobody(unittest.TestCase):
    """Owner 2026-12-14 08:45 Cairo (parent): three fixtures sat at a 62.7h read clock with `not_announced_yet`
    while their pages had been read and printed «غير مدرج». The centre's reader took the announced rows and dropped
    every other verdict, so a read that happened looked like a read nobody did."""

    def fill(self, rows):
        fd, path = tempfile.mkstemp(suffix='.json')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump({'rows': rows}, f, ensure_ascii=False)
        self.addCleanup(os.unlink, path)
        return path

    def test_a_read_that_printed_nobody_lands_on_the_row(self):
        rec = {'match_key': '2026-12-15|14:50|ys:101911|ys:101919', 'commentator_ar': None,
               'commentator_state': 'not_announced_yet'}
        path = self.fill([{'match_key': rec['match_key'], 'state': 'not_listed', 'commentator_ar': None,
                           'page_url': YS, 'read_at': '2026-12-14T04:48:10Z', 'display': 'مش مدرج',
                           'name_checked_no_name': {'source_url': YS, 'read_at_utc': '2026-12-14T04:48:10Z',
                                                    'read_from': 'commentator_lane'}}])
        m.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_state'], 'not_listed')
        self.assertEqual(rec['commentator_note_ar'], 'مش مدرج')
        self.assertEqual(rec['commentator_read_at_utc'], '2026-12-14T04:48:10Z')
        self.assertEqual(rec['name_checked_no_name']['source_url'], YS)

    def test_a_read_that_is_not_a_result_puts_no_state_on_the_row(self):
        rec = {'match_key': '2026-12-15|14:50|ys:101911|ys:101919', 'commentator_ar': None,
               'commentator_state': 'not_announced_yet'}
        path = self.fill([{'match_key': rec['match_key'], 'state': 'not_listed', 'commentator_ar': None,
                           'page_url': YS_PLACEHOLDER, 'read_at': '2026-12-14T04:48:10Z', 'display': 'مش مدرج'}])
        m.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_state'], 'not_announced_yet')
        self.assertNotIn('name_checked_no_name', rec)

    def test_a_row_with_a_name_keeps_it(self):
        rec = a_row()
        path = self.fill([{'match_key': rec['match_key'], 'state': 'not_listed', 'commentator_ar': None,
                           'page_url': YS, 'read_at': '2026-12-14T04:48:10Z', 'display': 'مش مدرج'}])
        m.apply_announced_commentators([rec], path)
        self.assertEqual(rec['commentator_ar'], 'محمد محمود عفيفي')

    def test_the_second_build_changes_nothing(self):
        rec = {'match_key': '2026-12-15|14:50|ys:101911|ys:101919', 'commentator_ar': None,
               'commentator_state': 'not_announced_yet'}
        path = self.fill([{'match_key': rec['match_key'], 'state': 'not_listed', 'commentator_ar': None,
                           'page_url': YS, 'read_at': '2026-12-14T04:48:10Z', 'display': 'مش مدرج'}])
        m.apply_announced_commentators([rec], path)
        once = json.dumps(rec, sort_keys=True, ensure_ascii=False)
        m.apply_announced_commentators([rec], path)
        self.assertEqual(once, json.dumps(rec, sort_keys=True, ensure_ascii=False))


if __name__ == '__main__':
    unittest.main()
