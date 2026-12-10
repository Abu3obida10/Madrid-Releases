#!/usr/bin/env python3
"""The Arabic name rule is closed: no Arabic is built from the Latin, anywhere.

Measured before it was closed: against 3,921 Latin/Arabic pairs a source states (365scores' Arabic athlete
pages) the rule reproduced the published spelling 1,017 times - 25.9%; against 165 grounds the centre states
in Arabic, 3 times - 1.8%. The misses are not spelling mistakes: Arabic does not write the short vowels the
Latin spelling writes ("Rahman" is رحمن, not راهمان), and six Arabic letters are three pairs the Latin does
not distinguish (ع/أ/ا, ح/ه, ط/ت, ص/س, ض/د, ق/ك).

So a name is Arabic when a source states it, and the Latin is published otherwise. "أبديل راهمان أوساما" is
not a worse spelling of a name than "Abdel Rahman Osama"; it is a name that does not exist, printed in the
type a reader takes for the name.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details as D  # noqa: E402
import build_match_details_feed as F  # noqa: E402


class TheRuleIsClosed(unittest.TestCase):
    def test_the_rule_answers_with_no_arabic(self):
        self.assertIsNone(D.translit('Khaled Galal', 'Egypt'))
        self.assertIsNone(D.translit('El Mahalla Stadium'))

    def test_a_name_with_no_source_keeps_its_latin_and_says_why(self):
        b = D.name_block('Khaled Galal', 'u', 'Egypt')
        self.assertIsNone(b['name_ar'])
        self.assertEqual(b['name_ar_source'], 'missing')
        self.assertEqual(b['name_latin'], 'Khaled Galal')

    def test_a_name_a_source_states_is_kept(self):
        b = D.name_block('Liam Scales', 'u', 'Ireland')
        self.assertEqual(b['name_ar'], 'ليام سكيلز')
        self.assertEqual(b['name_ar_source'], 'curated')

    def test_a_ground_with_no_source_states_no_arabic(self):
        v = D.venue_block('El Mahalla Stadium', 'u', 'El-Mahalla El-Kubra')
        self.assertIsNone(v['name_ar'])
        self.assertEqual(v['name_ar_source'], 'missing')
        self.assertEqual(v['name_latin' if 'name_latin' in v else 'name'], 'El Mahalla Stadium')


class TheCityHasTheSameContract(unittest.TestCase):
    def test_the_city_carries_its_latin_and_its_state(self):
        v = D.venue_block('El Mahalla Stadium', 'u', 'El-Mahalla El-Kubra')
        self.assertEqual(v['city'], 'El-Mahalla El-Kubra')
        self.assertIsNone(v['city_ar'])
        self.assertEqual(v['city_ar_source'], 'missing')

    def test_a_ground_with_no_city_carries_no_city_fields(self):
        v = D.venue_block('Anfield', 'u')
        self.assertNotIn('city', v)
        self.assertNotIn('city_ar', v)

    def test_a_stated_city_arabic_is_published_with_its_source(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'city': 'El-Mahalla El-Kubra',
                        'city_ar': 'المحلة', 'city_ar_source': 'source'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertEqual(v['city_ar'], 'المحلة')
        self.assertEqual(v['city_ar_source'], 'source')
        self.assertIsNone(v['city_ar_absent'])

    def test_a_rule_built_city_arabic_is_not_published(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'city': 'El-Mahalla El-Kubra',
                        'city_ar': 'الماحالة الكوبرة', 'city_ar_source': 'generated'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertIsNone(v['city_ar'])
        self.assertEqual(v['city_ar_absent'], 'not_published')

    def test_a_city_with_no_arabic_says_so(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'city': 'El-Mahalla El-Kubra'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertEqual(v['city_ar_absent'], 'no_source_states_it')


class AStatedNameBeatsARuleBuiltOne(unittest.TestCase):
    """92 of the 363 rows that published a rule-built stadium name had a stated one in the centre, unread."""

    def test_the_centre_stated_arabic_replaces_the_rule_built_one(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'name_ar': 'ملعب إيل ماهالا',
                        'name_ar_source': 'generated', 'city': 'El-Mahalla El-Kubra'},
              'source_url': 'u', 'read_at_utc': 't'}
        rec = {'stadium_ar': 'ملعب المحلة', 'stadium_ar_provenance': {
            'name_source': 'source', 'source_url': 'https://www.filgoal.com/matches/1', 'read_at_utc': 't2'}}
        v = F.build_venue(rec, lu, {}, {})
        self.assertEqual(v['name_ar'], 'ملعب المحلة')
        self.assertEqual(v['name_ar_source'], 'source')
        self.assertIsNone(v['name_ar_absent'])
        self.assertEqual(v['provenance']['name_ar']['source_url'], 'https://www.filgoal.com/matches/1')

    def test_a_rule_built_name_with_no_stated_one_is_not_published(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'name_ar': 'ملعب إيل ماهالا',
                        'name_ar_source': 'generated'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertIsNone(v['name_ar'])
        self.assertEqual(v['name_ar_absent'], 'not_published')

    def test_a_ground_whose_read_states_no_arabic_publishes_the_latin_and_the_reason(self):
        lu = {'venue': {'name': 'El Mahalla Stadium', 'name_ar': None, 'name_ar_source': 'missing'},
              'source_url': 'u', 'read_at_utc': 't'}
        v = F.build_venue({}, lu, {}, {})
        self.assertIsNone(v['name_ar'])
        self.assertEqual(v['name_ar_absent'], 'not_published')
        self.assertEqual(v['name_latin'], 'El Mahalla Stadium')


if __name__ == '__main__':
    unittest.main()
