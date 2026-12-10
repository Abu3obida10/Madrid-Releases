"""The centre row carries the two coaches, and each one says where it came from.

Measured on the served centre at tip 28c16cfa (699 rows, 1398 sides): the row had no coach field at all - the names
were built by the details lane into match_details/*.json under coaches.home / coaches.away, so a screen drawing the
centre could never find one. 422 sides carried a coach with the page and the read time behind the name, 527 said
`not_published`, 121 said `missing`, and 328 had never been read.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

PAGE = {'source_url': 'https://www.filgoal.com/matches/375536', 'read_at_utc': '2026-12-10T06:51:01Z',
        'source': 'filgoal match page', 'source_label': 'match_details/x.json'}


class TheCentreRowCarriesBothCoaches(unittest.TestCase):

    def test_a_page_stated_coach_is_written_with_its_page_and_read_time(self):
        rec = {'match_key': 'k'}
        dc = {'home': dict(PAGE, name_ar='لويس كاسترو', name_ar_source='source'), 'away': {}}
        self.assertEqual(B.apply_details_coaches(rec, dc), 1)
        self.assertEqual(rec['coach_home_ar'], 'لويس كاسترو')
        prov = rec['coach_home_ar_provenance']
        self.assertEqual(prov['source'], 'match_details')
        self.assertEqual(prov['source_url'], PAGE['source_url'])
        self.assertEqual(prov['read_at_utc'], PAGE['read_at_utc'])
        self.assertTrue(B.coach_witnessed(rec, 'coach_home_ar'))
        self.assertNotIn('coach_away_ar', rec)

    def test_both_sides_are_written_independently(self):
        rec = {'match_key': 'k'}
        dc = {'home': dict(PAGE, name_ar='لويس كاسترو', name_ar_source='source'),
              'away': dict(PAGE, name_ar='دييغو سيميوني', name_ar_source='source')}
        self.assertEqual(B.apply_details_coaches(rec, dc), 2)
        self.assertEqual(rec['coach_home_ar'], 'لويس كاسترو')
        self.assertEqual(rec['coach_away_ar'], 'دييغو سيميوني')

    def test_a_name_the_details_row_does_not_tie_to_a_page_is_not_carried(self):
        rec = {'match_key': 'k'}
        dc = {'home': {'name_ar': 'لويس كاسترو', 'name_ar_source': 'source'}, 'away': {}}
        self.assertEqual(B.apply_details_coaches(rec, dc), 0)
        self.assertNotIn('coach_home_ar', rec)

    def test_a_generated_or_missing_name_is_not_carried(self):
        rec = {'match_key': 'k'}
        dc = {'home': dict(PAGE, name_ar='لويس كاسترو', name_ar_source='generated'),
              'away': dict(PAGE, name_ar='لويس كاسترو', name_ar_source='missing')}
        self.assertEqual(B.apply_details_coaches(rec, dc), 0)
        self.assertNotIn('coach_home_ar', rec)
        self.assertNotIn('coach_away_ar', rec)

    def test_the_carry_never_replaces_a_coach_the_row_publishes(self):
        rec = {'match_key': 'k', 'coach_home_ar': 'اسم تاني',
               'coach_home_ar_provenance': {'source': 'match_details', 'source_url': 'u', 'read_at_utc': 't'}}
        self.assertEqual(B.apply_details_coaches(rec, {'home': dict(PAGE, name_ar='لويس كاسترو',
                                                                    name_ar_source='source')}), 0)
        self.assertEqual(rec['coach_home_ar'], 'اسم تاني')


class EachCoachCellSaysWhyItHasNoName(unittest.TestCase):

    def test_a_witnessed_coach_is_shown(self):
        rec = {'match_key': 'k', 'coach_home_ar': 'لويس كاسترو',
               'coach_home_ar_provenance': dict(PAGE, source='match_details')}
        states = B.settle_coach_line(rec, {})
        self.assertEqual(states['home'], 'named')
        self.assertNotIn('coach_home_ar_absent', rec)

    def test_a_coach_with_no_page_behind_him_comes_off_the_cell_and_stays_on_the_row(self):
        rec = {'match_key': 'k', 'coach_home_ar': 'لويس كاسترو',
               'coach_home_ar_provenance': {'source': 'match_details', 'source_label': 'x'}}
        B.settle_coach_line(rec, {})
        self.assertIsNone(rec['coach_home_ar'])
        self.assertEqual(rec['coach_home_ar_absent'], 'removed_unwitnessed')
        self.assertEqual(rec['coach_home_ar_dropped']['value'], 'لويس كاسترو')
        self.assertEqual(rec['coach_home_ar_dropped']['reason'], 'removed_unwitnessed')

    def test_a_side_the_details_lane_never_read_says_not_read(self):
        rec = {'match_key': 'k'}
        B.settle_coach_line(rec, {'home': {}, 'away': {}})
        self.assertEqual(rec['coach_home_ar_absent'], 'not_read')
        self.assertEqual(rec['coach_away_ar_absent'], 'not_read')

    def test_a_side_the_page_read_and_found_no_coach_says_missing(self):
        rec = {'match_key': 'k'}
        B.settle_coach_line(rec, {'home': {'absent': 'missing'}, 'away': {'absent': 'not_published'}})
        self.assertEqual(rec['coach_home_ar_absent'], 'missing')
        self.assertEqual(rec['coach_away_ar_absent'], 'not_published')

    def test_a_name_in_the_details_row_with_no_page_is_removed_not_shown(self):
        rec = {'match_key': 'k'}
        B.settle_coach_line(rec, {'home': {'name_ar': 'لويس كاسترو', 'absent': None}})
        self.assertEqual(rec['coach_home_ar_absent'], 'removed_unwitnessed')

    def test_the_absent_map_is_not_used_for_the_coach_cells(self):
        rec = {'match_key': 'k', 'absent': {'home': 'not_probed'}}
        B.settle_coach_line(rec, {})
        self.assertEqual(rec['absent'], {'home': 'not_probed'})


class TheDetailsLoaderKeepsThePageBehindEachCoach(unittest.TestCase):

    def test_only_a_source_stated_name_with_its_page_is_loaded(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, 'a.json'), 'w', encoding='utf-8') as f:
                json.dump({'match_key': 'k1', 'coaches': {
                    'home': {'name_ar': 'لويس كاسترو', 'name_ar_source': 'source',
                             'provenance': {'name_ar': {'source': 'filgoal match page',
                                                        'source_url': 'https://www.filgoal.com/matches/1',
                                                        'read_at_utc': '2026-12-10T06:51:01Z'}}},
                    'away': {'name_ar': 'لويس كاسترو', 'name_ar_source': 'missing'}}}, f, ensure_ascii=False)
            old = B.MATCH_DETAILS_DIR
            B.MATCH_DETAILS_DIR = td
            try:
                got = B.load_match_details_coaches()
            finally:
                B.MATCH_DETAILS_DIR = old
        self.assertEqual(got['k1']['home']['name_ar'], 'لويس كاسترو')
        self.assertEqual(got['k1']['home']['source_url'], 'https://www.filgoal.com/matches/1')
        self.assertIsNone(got['k1']['away']['name_ar'])
        self.assertEqual(got['k1']['away']['absent'], 'missing')
