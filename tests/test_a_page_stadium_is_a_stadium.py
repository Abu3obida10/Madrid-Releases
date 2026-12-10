"""A stadium the page prints goes on the row, with the page behind it, and two pages that disagree are both kept.

Owner 2026-12-10 (parent): fill stadium_ar from the ys page the way referee_ar already is, never overwrite a name a
source stated, and when the page and the venue pin name different stadiums keep both and mark it rather than picking
one. Measured on the served centre before this: row 2026-12-14|18:00|ys:101745|ys:139526 said stadium_ar_absent
"not_read" while the page for its own ys match id 5996785 printed استاد السلام.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B  # noqa: E402

PAGE = {'stadium': 'استاد السلام', 'referee': None, 'read_url': 'https://www.ysscores.com/ar/match/5996785/x',
        'read_at_utc': '2026-12-10T13:03:09Z', 'page_source': 'live'}


class APageStadiumIsAStadium(unittest.TestCase):

    def test_an_empty_field_takes_the_page_name_with_the_page_behind_it(self):
        rec = {}
        self.assertEqual(B.apply_ys_page_stadium(rec, PAGE), 1)
        self.assertEqual(rec['stadium_ar'], 'استاد السلام')
        prov = rec['stadium_ar_provenance']
        self.assertEqual(prov['source'], 'ysscores_page')
        self.assertEqual(prov['source_url'], PAGE['read_url'])
        self.assertEqual(prov['read_at_utc'], PAGE['read_at_utc'])

    def test_a_name_a_source_stated_is_never_overwritten(self):
        rec = {'stadium_ar': 'استاد القاهرة الدولي',
               'stadium_ar_provenance': {'source': 'match_details', 'name_source': 'source',
                                         'source_url': 'https://www.filgoal.com/matches/375954'}}
        self.assertEqual(B.apply_ys_page_stadium(rec, PAGE), 0)
        self.assertEqual(rec['stadium_ar'], 'استاد القاهرة الدولي')
        dis = rec['stadium_ar_disagreement']
        self.assertEqual(dis['kept']['value'], 'استاد القاهرة الدولي')
        self.assertEqual(dis['page']['value'], 'استاد السلام')
        self.assertEqual(dis['page']['source_url'], PAGE['read_url'])

    def test_a_generated_name_is_the_one_the_page_outranks(self):
        rec = {'stadium_ar': 'ستاد السلام', 'stadium_latin': 'Al Salam Stadium',
               'stadium_ar_provenance': {'source': 'venue_ref', 'name_source': 'generated'}}
        self.assertEqual(B.apply_ys_page_stadium(rec, PAGE), 1)
        self.assertEqual(rec['stadium_ar'], 'استاد السلام')
        self.assertEqual(rec['stadium_ar_provenance']['source'], 'ysscores_page')
        self.assertNotIn('stadium_ar_disagreement', rec)

    def test_the_same_name_again_keeps_the_row_and_its_page(self):
        rec = {'stadium_ar': 'استاد السلام',
               'stadium_ar_provenance': {'source': 'ysscores_page', 'source_label': 'channel_ys_layer.json'}}
        self.assertEqual(B.apply_ys_page_stadium(rec, PAGE), 0)
        self.assertEqual(rec['stadium_ar_provenance']['read_at_utc'], PAGE['read_at_utc'])
        self.assertNotIn('stadium_ar_disagreement', rec)

    def test_a_page_with_no_stadium_writes_nothing(self):
        rec = {}
        self.assertEqual(B.apply_ys_page_stadium(rec, {'stadium': None, 'read_url': 'u'}), 0)
        self.assertEqual(rec, {})

    def test_a_latin_only_page_is_not_an_arabic_name(self):
        rec = {}
        self.assertEqual(B.apply_ys_page_stadium(rec, {'stadium': 'Al Salam Stadium', 'read_url': 'u'}), 0)
        self.assertEqual(rec, {})


class TheGeneratedKeptMarkerIsNotCarried(unittest.TestCase):

    def test_a_marker_from_an_earlier_build_does_not_survive_the_pass(self):
        # the served row held stadium_generated_kept "no_latin_on_the_row" while stadium_latin was filled: the
        # marker described a build that is no longer this one
        rec = {'stadium_ar': None, 'stadium_latin': 'Al Salam Stadium',
               'stadium_generated_kept': 'no_latin_on_the_row'}
        state = B.settle_stadium(rec, [], latin='Al Salam Stadium')
        self.assertNotIn('stadium_generated_kept', rec, 'the marker outlived the field it describes')
        self.assertEqual(rec['stadium_ar_absent'], state)


if __name__ == '__main__':
    unittest.main()
