#!/usr/bin/env python3
"""A name goes out with the page it was read from, and a page that was never read is never invented.

2026-12-10: 225 of the 270 names on the card carried a file name and no page, and at both call
sites the page was in the caller's hand - `match_channels.pairs[]` and `match_live.rows[]` both record
`source_url` and a read time. `set_commentator` had no parameter for it. These tests hold the three things that
changed: the witness reaches the row, a label's own words are read out as prose (a host is not a page URL), and
a name read from goal.com keeps its name and says the site is closed.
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

PAGE = {'source_url': 'https://www.ysscores.com/ar/match/6050016/Kashiwa-vs-Cong-An',
        'read_at_utc': '2026-12-09T22:58:31Z'}


class TheWitness(unittest.TestCase):
    def test_a_name_written_with_a_page_carries_the_page_and_the_time(self):
        rec = {}
        B.set_commentator(rec, 'محمد نضال', 'live_lane_commentator', 'match_live.json', witness=PAGE)
        self.assertEqual(rec['commentator_ar'], 'محمد نضال')
        prov = rec['commentator_provenance']
        self.assertEqual(prov['source_url'], PAGE['source_url'])
        self.assertEqual(prov['read_at_utc'], PAGE['read_at_utc'])

    def test_a_name_written_without_a_page_says_nothing_it_does_not_have(self):
        rec = {}
        B.set_commentator(rec, 'محمد نضال', 'live_lane_commentator', 'match_live.json')
        prov = rec['commentator_provenance']
        self.assertNotIn('source_url', prov)
        self.assertNotIn('read_at_utc', prov)
        self.assertEqual(prov['source'], 'live_lane_commentator')

    def test_the_same_name_into_an_empty_provenance_takes_the_witness(self):
        rec = {'commentator_ar': 'محمد نضال'}
        B.set_commentator(rec, 'محمد نضال', 'live_lane_commentator', 'match_live.json', witness=PAGE)
        self.assertEqual(rec['commentator_provenance']['source_url'], PAGE['source_url'])

    def test_a_replaced_name_keeps_the_one_it_replaced(self):
        rec = {'commentator_ar': 'اسم قديم',
               'commentator_provenance': {'source': 'carried_forward'}}
        B.set_commentator(rec, 'محمد نضال', 'live_lane_commentator', 'match_live.json', witness=PAGE)
        self.assertEqual(rec['commentator_ar_previous'], 'اسم قديم')


class TheLabelIsProse(unittest.TestCase):
    def test_fields_the_writer_kept_are_read_as_fields(self):
        w = B.channel_commentator_witness({'source_url': 'https://x/1', 'checked_at': '2026-12-09T10:00:00Z'})
        self.assertEqual(w, {'source_url': 'https://x/1', 'read_at_utc': '2026-12-09T10:00:00Z'})

    def test_a_host_in_the_label_is_a_host_not_a_page(self):
        w = B.channel_commentator_witness({'sources': ['elgoal.net — جدول معلقي مباريات الأسبوع، 8 ديسمبر']})
        self.assertEqual(w['source_host'], 'elgoal.net')
        self.assertEqual(w['why'], 'label_names_a_host')
        self.assertNotIn('source_url', w, 'a bare host is not a page that was read')

    def test_a_goal_com_label_is_marked_as_such(self):
        w = B.channel_commentator_witness(
            {'sources': ['goal.com/ar Dec 5 daily table bltcc1552 (read 2026-12-04 23:11)']})
        self.assertEqual(w['why'], 'label_names_goal_com')
        self.assertEqual(w['read_at_label'], '2026-12-04 23:11')
        self.assertNotIn('read_at_utc', w, "a label's clock is not a read_at_utc")

    def test_a_bare_site_word_yields_nothing(self):
        self.assertIsNone(B.channel_commentator_witness({'sources': ['d_s29']}))
        self.assertIsNone(B.channel_commentator_witness({}))


class TheClosedSource(unittest.TestCase):
    def test_a_goal_com_name_with_no_page_is_flagged(self):
        ch = {'pairs': [{'commentator': 'عصام الشوالي', 'sources': ['goal.com/ar Dec 5 daily table']}]}
        self.assertTrue(B.goal_com_sourced(ch, 'عصام الشوالي'))

    def test_a_goal_com_name_with_a_page_is_not_flagged(self):
        ch = {'pairs': [{'commentator': 'عصام الشوالي', 'sources': ['goal.com/ar'],
                         'source_url': 'https://x/1', 'checked_at': '2026-12-09T10:00:00Z'}]}
        self.assertFalse(B.goal_com_sourced(ch, 'عصام الشوالي'))

    def test_another_name_on_the_same_row_is_not_flagged(self):
        ch = {'pairs': [{'commentator': 'شخص تاني', 'sources': ['goal.com/ar']}]}
        self.assertFalse(B.goal_com_sourced(ch, 'عصام الشوالي'))

    def test_a_row_with_no_pairs_is_not_flagged(self):
        self.assertFalse(B.goal_com_sourced({'pairs': []}, 'عصام الشوالي'))


if __name__ == '__main__':
    unittest.main()
