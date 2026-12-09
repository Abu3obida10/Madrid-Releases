#!/usr/bin/env python3
"""No Arabic name built by rule is published, anywhere in the match details feed.

The rule: Arabic when a source states it, the Latin name otherwise, and no third thing. A rule-built
spelling ("ملعب إيل ماهالا" for "El Mahalla Stadium", "خالد غالال" for "Khaled Galal") is a
transliteration of the Latin, not a name, and it is worse than the Latin it was built from because it
looks like a name the source published. It is therefore not written at all - not as the value, and not
carried beside it as `name_ar_generated`, because a field that exists gets drawn by some consumer.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402


class NoRuleBuiltArabic(unittest.TestCase):
    def test_a_referee_with_no_stated_arabic_publishes_latin_only(self):
        vr = {'referee': 'Michael Oliver', 'referee_ar': 'ميتشايل أوليفير',
              'referee_ar_source': 'generated', 'source_url': 'u', 'read_at_utc': 't'}
        r = b.build_referee({}, {}, vr, {}, {}, '', None)
        self.assertNotIn('name_ar', r)
        self.assertNotIn('name_ar_generated', r)
        self.assertNotIn('name_ar_generated', r.get('provenance') or {})
        self.assertEqual(r['name_ar_absent'], 'not_published')
        self.assertEqual(r['name_latin'], 'Michael Oliver')

    def test_a_coach_with_no_stated_arabic_publishes_latin_only(self):
        c = b.build_coach(None, {}, {'name_latin': 'Khaled Galal', 'name_ar': 'خالد غالال',
                                     'name_ar_source': 'generated'},
                          {'source_url': 'tb', 'read_at_utc': 't'})
        self.assertNotIn('name_ar', c)
        self.assertNotIn('name_ar_generated', c)
        self.assertEqual(c['name_ar_absent'], 'not_published')
        self.assertEqual(c['name_latin'], 'Khaled Galal')

    def test_a_player_with_no_stated_arabic_publishes_latin_only(self):
        e = b.player_entry({'player_id': 1, 'name_latin': 'Zizo', 'name_ar': 'زيزو',
                            'name_ar_source': 'generated'}, ({}, {}), {})
        self.assertNotIn('name_ar', e)
        self.assertNotIn('name_ar_generated', e)
        self.assertEqual(e['name_ar_absent'], 'not_published')
        self.assertEqual(e['name_latin'], 'Zizo')

    def test_a_venue_with_no_stated_arabic_publishes_latin_only(self):
        vr = {'stadium': 'El Mahalla Stadium', 'stadium_ar': 'ملعب إيل ماهالا',
              'stadium_ar_source': 'generated', 'city': 'El-Mahalla El-Kubra',
              'source_url': 'u', 'read_at_utc': 't'}
        v = b.build_venue({}, {}, vr, {})
        # the venue block keeps a fixed key set, so the withdrawn name is null rather than missing
        self.assertIsNone(v.get('name_ar'))
        self.assertEqual(v['name_ar_absent'], 'not_published')
        self.assertEqual(v['name_latin'], 'El Mahalla Stadium')
        self.assertEqual(v['city'], 'El-Mahalla El-Kubra')


class StatedArabicStillWins(unittest.TestCase):
    """The control: a source-stated Arabic name is published exactly as before."""

    def test_a_stated_venue_name_is_published_with_its_source(self):
        fg = {'venue_ar': 'ملعب المحلة', 'source_url': 'fg', 'read_at_utc': 't'}
        v = b.build_venue({}, {}, {'stadium': 'El Mahalla Stadium', 'source_url': 'u',
                                   'read_at_utc': 't'}, fg)
        self.assertEqual(v['name_ar'], 'ملعب المحلة')
        self.assertEqual(v['name_ar_source'], 'source')
        self.assertNotIn('name_ar_absent', [k for k, val in v.items() if val])

    def test_a_stated_coach_name_is_published_with_its_source(self):
        c = b.build_coach('خالد جلال', {'source_url': 'fg', 'read_at_utc': 't'},
                          {'name_latin': 'Khaled Galal', 'name_ar': 'خالد غالال',
                           'name_ar_source': 'generated'}, {'source_url': 'tb', 'read_at_utc': 't'})
        self.assertEqual(c['name_ar'], 'خالد جلال')
        self.assertEqual(c['name_ar_source'], 'source')


class TheWithdrawalDoesNotFreezeTheRow(unittest.TestCase):
    def test_a_withdrawn_venue_arabic_name_is_not_a_loss(self):
        self.assertIn('venue.name_ar', b.NOT_A_LOSS_PATHS)

    def test_the_withdrawn_field_is_recorded_with_a_reason(self):
        prev = {'venue': {'name_ar': 'ملعب إيل ماهالا', 'name_latin': 'El Mahalla Stadium',
                          'city': 'El-Mahalla El-Kubra'}}
        doc = {'venue': {'name_ar_absent': 'not_published', 'name_latin': 'El Mahalla Stadium',
                         'city': 'El-Mahalla El-Kubra'}}
        gone = b.note_nested(doc, prev, reads=['venue/ref page'])
        self.assertIn('venue.name_ar', gone)
        self.assertIn('venue.name_ar', doc.get('absent') or {})

    def test_a_rule_built_spelling_is_not_counted_as_a_published_value(self):
        self.assertNotIn('name_ar_generated', b.field_values({'coaches': {'home': {
            'name_ar_generated': 'خالد غالال', 'name_latin': 'Khaled Galal'}}}))


if __name__ == '__main__':
    unittest.main()
