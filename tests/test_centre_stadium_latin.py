#!/usr/bin/env python3
"""The centre carries the ground's Latin name beside its Arabic one.

The screen draws `stadium_ar`. When that Arabic was built by rule - a transliteration of the Latin, not a name the
page printed - the row had nothing honest to draw and nothing to fall back to. The Latin original was already read
off the same page and thrown away, so it is kept here under `stadium_latin` with its own provenance, carrying the
page and the read time the lane had: Arabic when a source states it, the Latin name otherwise, and no third thing.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as c  # noqa: E402

VR = {'stadium': 'El Mahalla Stadium', 'stadium_ar': 'ملعب إيل ماهالا', 'stadium_ar_source': 'generated',
      'referee': None, 'referee_ar': None, 'city': 'El-Mahalla El-Kubra',
      'source_url': 'https://www.fotmob.com/match/5996781', 'read_at_utc': '2026-12-06T21:36:56Z'}


class StadiumLatin(unittest.TestCase):
    def test_the_latin_name_is_kept_beside_the_arabic_one(self):
        rec = {}
        c.apply_venue_ref(rec, VR)
        self.assertEqual(rec['stadium_latin'], 'El Mahalla Stadium')
        self.assertEqual(rec['stadium_latin_provenance']['source'], 'venue_ref')
        self.assertEqual(rec['stadium_latin_provenance']['source_label'], 'data/match_venue_ref.json')
        # the Arabic field is untouched by the Latin setter
        self.assertEqual(rec['stadium_ar'], 'ملعب إيل ماهالا')

    def test_the_latin_name_carries_the_page_it_was_read_off(self):
        rec = {}
        c.apply_venue_ref(rec, VR)
        prov = rec['stadium_latin_provenance']
        self.assertEqual(prov['source_url'], 'https://www.fotmob.com/match/5996781')
        self.assertEqual(prov['read_at_utc'], '2026-12-06T21:36:56Z')

    def test_a_row_with_no_page_carries_no_page_keys(self):
        rec = {}
        c.apply_venue_ref(rec, {'stadium': 'El Mahalla Stadium', 'stadium_ar': 'ملعب المحلة'})
        self.assertEqual(rec['stadium_latin'], 'El Mahalla Stadium')
        self.assertNotIn('source_url', rec['stadium_latin_provenance'])
        self.assertNotIn('read_at_utc', rec['stadium_latin_provenance'])

    def test_a_latin_field_never_takes_an_arabic_string(self):
        rec = {}
        self.assertEqual(c.set_latin_name(rec, 'stadium_latin', 'استاد القاهرة الدولي', 'x', 'y'), 0)
        self.assertNotIn('stadium_latin', rec)

    def test_a_latin_name_already_held_is_not_overwritten(self):
        rec = {'stadium_latin': 'Stade 26 Mars',
               'stadium_latin_provenance': {'source': 'other', 'source_label': 'other.json'}}
        self.assertEqual(c.set_latin_name(rec, 'stadium_latin', 'El Mahalla Stadium', 'x', 'y'), 0)
        self.assertEqual(rec['stadium_latin'], 'Stade 26 Mars')
        self.assertEqual(rec['stadium_latin_provenance']['source'], 'other')

    def test_the_same_name_without_a_provenance_gets_one(self):
        rec = {'stadium_latin': 'El Mahalla Stadium'}
        self.assertEqual(c.set_latin_name(rec, 'stadium_latin', 'El Mahalla Stadium', 'venue_ref', 'f'), 0)
        self.assertEqual(rec['stadium_latin_provenance']['source'], 'venue_ref')

    def test_an_entry_with_no_latin_name_writes_nothing(self):
        rec = {}
        c.apply_venue_ref(rec, {'stadium_ar': 'ملعب المحلة', 'stadium_ar_source': 'source'})
        self.assertNotIn('stadium_latin', rec)
        self.assertEqual(rec['stadium_ar'], 'ملعب المحلة')


if __name__ == '__main__':
    unittest.main()
