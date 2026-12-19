#!/usr/bin/env python3
"""A name printed under the channel name reaches the field the centre reads.

2026-12-19 (parent 01:22): two rows read `«MBC Action => محمد الخامسي»`. The reader put the pair in `primary` as an
object and left `commentator_ar` null, and the merge copied fields, so the centre - which reads `commentator_ar` -
served the row as if nothing had been read. Measured on pipeline/commentator_fill.json: rows
2026-12-19|14:30|ys:8178|ys:9810 and 2026-12-19|14:00|ys:7943|ys:10167 carried the name only inside `primary`.

The second defect the same batch exposed: the incoming read for those two rows was OLDER than the one stored, and
the merge's newer-wins rule dropped the name with it. A newer read that has no name may not delete a name an older
read did read.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import merge_a_commentator_fill as M


class ANamePrintedUnderTheChannelStillMerges(unittest.TestCase):
    def test_a_pair_in_primary_reaches_commentator_ar(self):
        current = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T23:15:38Z', 'commentator_ar': None,
                             'primary': {'channel_ar': 'MBC Action', 'commentator_ar': 'محمد الخامسي'}}]}
        doc, counts = M.merge(current, {'rows': []})
        row = doc['rows'][0]
        self.assertEqual(row['commentator_ar'], 'محمد الخامسي')
        self.assertEqual(row['channel_ar'], 'MBC Action')
        self.assertEqual(row['primary'], {'channel_ar': 'MBC Action', 'commentator_ar': 'محمد الخامسي'},
                         'the pair the page printed stays on the row as the evidence it is')

    def test_the_batch_shape_puts_the_name_in_primary_and_the_list(self):
        # the shape this batch actually arrived in: no `commentator_ar` key, the name in `primary` as a string and
        # in `commentators[]`. Measured on cmt-fill-3-20261219T0122Z.
        current = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T21:23:50Z', 'commentator_ar': None}]}
        incoming = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T21:23:50Z', 'primary': 'أحمد خير',
                              'commentators': [{'channel_ar': 'StarzPlay', 'commentator_ar': 'أحمد خير'}]}]}
        doc, _ = M.merge(current, incoming)
        self.assertEqual(doc['rows'][0]['commentator_ar'], 'أحمد خير')
        self.assertEqual(doc['rows'][0]['channel_ar'], 'StarzPlay')

    def test_a_name_and_a_state_that_says_nobody_cannot_both_stay(self):
        current = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T23:15:38Z', 'commentator_ar': None,
                             'state': 'not_published_yet', 'commentator_state': 'not_published_yet'}]}
        incoming = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T21:23:50Z', 'primary': 'محمد الخامسي'}]}
        doc, _ = M.merge(current, incoming)
        row = doc['rows'][0]
        self.assertEqual(row['commentator_ar'], 'محمد الخامسي')
        self.assertEqual(row['state'], 'announced')
        self.assertEqual(row['commentator_state'], 'announced')
        self.assertEqual(row['state_was'], 'not_published_yet')

    def test_a_state_correction_at_the_same_read_is_a_real_batch(self):
        # 2026-12-19 (parent 03:19): a batch that carries only a state, stamped with the same read, was refused as
        # "not newer" and nine rows kept saying not_published_yet after their page had been read.
        current = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T23:16:02Z', 'commentator_ar': None,
                             'state': 'not_published_yet', 'commentator_state': 'not_published_yet'}]}
        incoming = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T23:16:02Z', 'state': None,
                              'commentator_state': 'source_page_has_no_field',
                              'reason': 'page_without_commentator_block'}]}
        doc, counts = M.merge(current, incoming)
        row = doc['rows'][0]
        self.assertEqual(row['commentator_state'], 'source_page_has_no_field')
        self.assertEqual(row['reason'], 'page_without_commentator_block')
        self.assertEqual(counts['states_corrected'], 1)

    def test_two_words_about_one_page_do_not_disagree(self):
        # the state batch carries commentator_state and a null state, so the correction landed on one field and the
        # row held not_published_yet beside source_page_has_no_field.
        current = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T23:16:02Z',
                             'state': 'not_published_yet', 'commentator_state': 'not_published_yet'}]}
        incoming = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T23:16:02Z', 'state': None,
                              'commentator_state': 'source_page_has_no_field'}]}
        doc, _ = M.merge(current, incoming)
        row = doc['rows'][0]
        self.assertEqual(row['state'], 'source_page_has_no_field')
        self.assertEqual(row['commentator_state'], 'source_page_has_no_field')

    def test_an_older_read_fills_a_null_and_moves_nothing_else(self):
        current = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T23:15:38Z', 'commentator_ar': None,
                             'channel_ar': 'قناة قديمة'}]}
        incoming = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T21:23:50Z', 'commentator_ar': 'محمد الخامسي',
                              'channel_ar': 'قناة أحدث من اللي عندنا'}]}
        doc, counts = M.merge(current, incoming)
        row = doc['rows'][0]
        self.assertEqual(row['commentator_ar'], 'محمد الخامسي')
        self.assertEqual(row['channel_ar'], 'قناة قديمة', 'a non-null value never moves from an older read')
        self.assertEqual(counts['filled_from_older'], 1)
        self.assertEqual(counts['updated'], 0)

    def test_a_newer_read_still_wins_and_a_null_never_erases(self):
        current = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T20:00:00Z', 'commentator_ar': 'اسم قديم'}]}
        incoming = {'rows': [{'match_key': 'k', 'read_at': '2026-12-18T22:00:00Z', 'commentator_ar': None}]}
        doc, _ = M.merge(current, incoming)
        self.assertEqual(doc['rows'][0]['commentator_ar'], 'اسم قديم')


if __name__ == '__main__':
    unittest.main()
