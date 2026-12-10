#!/usr/bin/env python3
"""No name built by rule reaches a card as if a page had stated it.

The centre prints `stadium_ar` when the row carries one and falls back to the Latin spelling when it does not, and a
referee has no Arabic fallback at all. A transliteration of the Latin is not a name a page said, so staging it here -
or publishing it from a row that inherited it - puts a rule-built name on the screen in the same type as a name a
source stated, and the reader has no way to tell them apart. The staging file carries the spellings the pages printed
(`stadium`, `referee`) on every entry, and the Arabic only when a page stated it.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details as D  # noqa: E402
import build_match_center as C  # noqa: E402

FILE = os.path.join(ROOT, 'data', 'match_venue_ref.json')
VR = {'stadium': 'El Mahalla Stadium', 'stadium_ar': 'ملعب إيل ماهالا', 'stadium_ar_source': 'generated',
      'referee': 'Carlos Muñiz Muñoz', 'referee_ar': 'كارلوس مونيز', 'referee_ar_source': 'generated',
      'source_url': 'https://www.fotmob.com/match/5996781', 'read_at_utc': '2026-12-06T21:36:56Z'}


class TheStagingScrub(unittest.TestCase):
    def test_a_generated_stadium_name_is_dropped_and_the_latin_one_stays(self):
        m = {'k': {'stadium': 'BMO Stadium', 'stadium_ar': 'ملعب بمو', 'stadium_ar_source': 'generated',
                   'city': 'Los Angeles'}}
        self.assertEqual(D.scrub_generated_names(m), {'stadium': 1, 'referee': 0})
        self.assertNotIn('stadium_ar', m['k'])
        self.assertNotIn('stadium_ar_source', m['k'])
        self.assertEqual(m['k']['stadium'], 'BMO Stadium')
        self.assertEqual(m['k']['city'], 'Los Angeles')

    def test_a_generated_referee_name_is_dropped_and_the_latin_one_stays(self):
        m = {'k': {'referee': 'Carlos Muñiz Muñoz', 'referee_ar': 'كارلوس مونيز',
                   'referee_ar_source': 'generated'}}
        self.assertEqual(D.scrub_generated_names(m), {'stadium': 0, 'referee': 1})
        self.assertNotIn('referee_ar', m['k'])
        self.assertEqual(m['k']['referee'], 'Carlos Muñiz Muñoz')

    def test_an_attested_name_is_kept(self):
        m = {'k': {'stadium': 'Aspire', 'stadium_ar': 'مجمع ملاعب أسباير', 'stadium_ar_source': 'attested',
                   'referee_ar': 'حكم', 'referee_ar_source': 'attested'}}
        self.assertEqual(D.scrub_generated_names(m), {'stadium': 0, 'referee': 0})
        self.assertEqual(m['k']['stadium_ar'], 'مجمع ملاعب أسباير')
        self.assertEqual(m['k']['referee_ar'], 'حكم')

    def test_an_entry_with_no_arabic_is_untouched(self):
        m = {'k': {'stadium': 'Anfield', 'referee': 'Michael Oliver'}}
        self.assertEqual(D.scrub_generated_names(m), {'stadium': 0, 'referee': 0})
        self.assertEqual(m['k'], {'stadium': 'Anfield', 'referee': 'Michael Oliver'})


class TheShippedFile(unittest.TestCase):
    def setUp(self):
        with open(FILE, encoding='utf-8') as fh:
            self.matches = (json.load(fh) or {}).get('matches') or {}

    def test_no_entry_stages_a_generated_stadium_name(self):
        self.assertEqual([k for k, v in self.matches.items() if v.get('stadium_ar_source') == 'generated'], [])

    def test_no_entry_stages_a_generated_referee_name(self):
        self.assertEqual([k for k, v in self.matches.items() if v.get('referee_ar_source') == 'generated'], [])

    def test_every_entry_keeps_the_latin_spelling_of_its_ground(self):
        self.assertEqual([k for k, v in self.matches.items() if not (v.get('stadium') or '').strip()], [])

    def test_an_arabic_name_is_only_kept_with_a_source(self):
        bare = [k for k, v in self.matches.items() for f in ('stadium_ar', 'referee_ar')
                if (v.get(f) or '').strip() and not (v.get(f + '_source') or '').strip()]
        self.assertEqual(bare, [])

    def test_the_file_still_carries_its_entries(self):
        self.assertGreater(len(self.matches), 300)


class TheCentreDrop(unittest.TestCase):
    def row(self, **kw):
        r = {'match_key': 'k', 'referee_latin': 'Carlos Muñiz Muñoz'}
        r.update(kw)
        return r

    def test_a_generated_referee_comes_off_with_the_reason_and_the_latin_alternative(self):
        rec = self.row(referee_ar='كارلوس مونيز',
                       referee_ar_provenance={'source': 'venue_ref', 'source_label': 'data/match_venue_ref.json',
                                              'source_url': 'https://www.fotmob.com/match/1',
                                              'read_at_utc': '2026-12-06T21:36:56Z',
                                              'name_source': 'generated'})
        self.assertEqual(C.drop_generated_referee(rec), 1)
        self.assertIsNone(rec['referee_ar'])
        self.assertNotIn('referee_ar_provenance', rec)
        self.assertEqual(rec['referee_ar_absent'], 'not_published')
        self.assertEqual(rec['referee_dropped']['reason'], 'generated_name_not_published')
        self.assertEqual(rec['referee_dropped']['value'], 'كارلوس مونيز')
        self.assertEqual(rec['referee_dropped']['latin_alternative'],
                         {'where': 'row', 'field': 'referee_latin', 'value': 'Carlos Muñiz Muñoz'})
        self.assertEqual(rec['referee_latin'], 'Carlos Muñiz Muñoz')

    def test_a_name_a_page_stated_is_not_touched(self):
        rec = self.row(referee_ar='كارلوس مونيز',
                       referee_ar_provenance={'source': 'ysscores_match_page', 'name_source': 'source'})
        self.assertEqual(C.drop_generated_referee(rec), 0)
        self.assertEqual(rec['referee_ar'], 'كارلوس مونيز')
        self.assertNotIn('referee_dropped', rec)

    def test_a_generated_name_with_no_latin_alternative_stays_and_is_labelled(self):
        rec = {'match_key': 'k', 'referee_ar': 'كارلوس مونيز',
               'referee_ar_provenance': {'source': 'venue_ref', 'name_source': 'generated'}}
        self.assertEqual(C.drop_generated_referee(rec), 0)
        self.assertEqual(rec['referee_ar'], 'كارلوس مونيز')
        self.assertEqual(rec['referee_generated_kept'], 'no_latin_on_the_row')

    def test_an_empty_field_is_left_alone(self):
        self.assertEqual(C.drop_generated_referee({'match_key': 'k'}), 0)


class TheCentreWiring(unittest.TestCase):
    def test_the_page_latin_referee_lands_on_the_row(self):
        rec = {}
        C.apply_venue_ref(rec, VR)
        self.assertEqual(rec['referee_latin'], 'Carlos Muñiz Muñoz')
        self.assertEqual(rec['referee_latin_provenance']['source'], 'venue_ref')
        self.assertEqual(rec['referee_latin_provenance']['read_at_utc'], '2026-12-06T21:36:56Z')

    def test_a_generated_referee_arabic_is_not_written_by_the_lane(self):
        rec = {}
        C.apply_venue_ref(rec, VR)
        self.assertNotIn('referee_ar', rec)

    def test_an_attested_referee_arabic_is_written(self):
        rec = {}
        C.apply_venue_ref(rec, dict(VR, referee_ar_source='attested'))
        self.assertEqual(rec['referee_ar'], 'كارلوس مونيز')


if __name__ == '__main__':
    unittest.main()
