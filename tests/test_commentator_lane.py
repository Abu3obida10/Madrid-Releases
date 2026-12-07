"""A commentator's lane is on the row, and the lane that named it is asked again every build.

Owner 2026-12-07 (parent): the commentator had the defect the club name had in the scorers lane - it was
written only into an empty field, so the first name a row was given was the name it kept, and a source that
corrected it could never reach the card. A commentator is the one name on the card a viewer will call wrong
out loud. These tests pin the rule at both levels: the centre row, and the pair inside match_channels.json.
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
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)

import commentator_lane as cl  # noqa: E402


class TheCentreRowTakesItsNameFromTheOwningLane(unittest.TestCase):
    def test_a_name_from_an_earlier_build_is_replaced_by_the_channel_lane(self):
        # the served row carried a name no lane states today; the channel lane names somebody else
        rec = {'match_key': 'k', 'commentator_ar': 'اسم قديم',
               'commentator_provenance': {'source': 'carried_forward', 'source_label': None}}
        bmc.apply_channels(rec, {'commentator_ar': 'اسم جديد'})
        self.assertEqual(rec['commentator_ar'], 'اسم جديد')
        self.assertEqual(rec['commentator_provenance']['source'], 'match_channels')
        self.assertEqual(rec['commentator_ar_previous'], 'اسم قديم')

    def test_the_live_lane_replaces_a_channel_lane_name(self):
        rec = {'match_key': 'k', 'commentator_ar': 'من القناة',
               'commentator_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
        bmc.set_commentator(rec, 'من البث المباشر', 'live_lane_commentator', 'match_live.json')
        self.assertEqual(rec['commentator_ar'], 'من البث المباشر')
        self.assertEqual(rec['commentator_provenance']['source'], 'live_lane_commentator')
        self.assertEqual(rec['commentator_ar_previous'], 'من القناة')

    def test_a_lower_lane_does_not_overwrite_a_higher_one(self):
        rec = {'match_key': 'k', 'commentator_ar': 'من البث المباشر',
               'commentator_provenance': {'source': 'live_lane_commentator', 'source_label': 'match_live.json'}}
        moved = bmc.set_commentator(rec, 'من القناة', 'match_channels', 'match_channels.json')
        self.assertEqual(moved, 0)
        self.assertEqual(rec['commentator_ar'], 'من البث المباشر', 'a lower lane overwrote a higher one')

    def test_the_owning_lane_corrects_its_own_older_name(self):
        rec = {'match_key': 'k', 'commentator_ar': 'خطأ',
               'commentator_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
        bmc.set_commentator(rec, 'صواب', 'match_channels', 'match_channels.json')
        self.assertEqual(rec['commentator_ar'], 'صواب')
        self.assertEqual(rec['commentator_ar_previous'], 'خطأ')

    def test_a_name_that_did_not_move_writes_no_previous(self):
        rec = {'match_key': 'k', 'commentator_ar': 'نفس الاسم',
               'commentator_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
        bmc.set_commentator(rec, 'نفس الاسم', 'match_channels', 'match_channels.json')
        self.assertNotIn('commentator_ar_previous', rec)


class APairTakesItsNameFromTheOwningLane(unittest.TestCase):
    def test_a_page_read_replaces_a_name_that_carried_no_lane(self):
        pair = {'channel': 'beIN 1', 'commentator': 'اسم قديم'}
        self.assertTrue(cl.set_commentator(pair, 'اسم الصفحة', 'tvguide'))
        self.assertEqual(pair['commentator'], 'اسم الصفحة')
        self.assertEqual(pair['commentator_source'], 'tvguide')
        self.assertEqual(pair['commentator_previous'], 'اسم قديم')

    def test_the_same_lane_corrects_itself_on_the_next_build(self):
        pair = {'channel': 'beIN 1', 'commentator': 'خطأ', 'commentator_source': 'ysscores'}
        self.assertTrue(cl.set_commentator(pair, 'صواب', 'ysscores'))
        self.assertEqual(pair['commentator'], 'صواب')
        self.assertEqual(pair['commentator_previous'], 'خطأ')

    def test_another_lane_at_the_same_rank_does_not_overwrite(self):
        pair = {'channel': 'beIN 1', 'commentator': 'اسم تلفزيون', 'commentator_source': 'tvguide'}
        self.assertFalse(cl.set_commentator(pair, 'اسم ياهو', 'ysscores'))
        self.assertEqual(pair['commentator'], 'اسم تلفزيون')

    def test_the_row_name_follows_a_pair_whose_channel_the_row_moved_to(self):
        row = {'channel': 'beIN 2', 'commentator_ar': 'اسم القناة القديمة',
               'commentator_ar_source': 'tvguide'}
        cl.set_commentator(row, 'اسم القناة الجديدة', 'ysscores', field='commentator_ar',
                           source_key='commentator_ar_source',
                           previous_key='commentator_ar_previous', force=True)
        self.assertEqual(row['commentator_ar'], 'اسم القناة الجديدة')
        self.assertEqual(row['commentator_ar_previous'], 'اسم القناة القديمة')


if __name__ == '__main__':
    unittest.main()
