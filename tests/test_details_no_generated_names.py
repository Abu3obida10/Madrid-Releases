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
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402


class NoRuleBuiltArabic(unittest.TestCase):
    def test_a_referee_with_no_stated_arabic_publishes_latin_only(self):
        # The curated table is emptied for this call on purpose. On 2026-12-11 `data/referee_names_ar.json` gained a
        # stated Arabic for Michael Oliver from the page it was read off, and a name a source states IS published -
        # so the test as written was measuring today's table, not the rule, and went red on a healthy tree. With the
        # table held empty the rule is what is under test: nothing built by rule goes out.
        vr = {'referee': 'Michael Oliver', 'referee_ar': 'ميتشايل أوليفير',
              'referee_ar_source': 'generated', 'source_url': 'u', 'read_at_utc': 't'}
        with mock.patch.object(b, 'ref_ar_lookup', return_value=None):
            r = b.build_referee({}, {}, vr, {}, {}, '', None)
        self.assertNotIn('name_ar', r)
        self.assertNotIn('name_ar_generated', r)
        self.assertNotIn('name_ar_generated', r.get('provenance') or {})
        self.assertEqual(r['name_ar_absent'], 'not_published')
        self.assertEqual(r['name_latin'], 'Michael Oliver')

    def test_a_coach_with_no_stated_arabic_publishes_latin_only(self):
        # the name map is held empty for this call: «Khaled Galal» is in it, and a name the map holds IS published
        # (the test below). What is under test here is the rule that a spelling built by rule never goes out.
        # the curated coach table is held empty for this call too: on 2026-12-11 it gained a stated Arabic for
        # coaches the team pages only built by rule, and a name the table holds IS published. What is under test
        # here is the rule, not today's table.
        with mock.patch.object(b.names_guard, 'arabic_from_map', return_value=None), \
                mock.patch.object(b, 'coach_ar_lookup', return_value=None):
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

    def test_a_coach_named_in_the_map_is_published_in_arabic(self):
        # owner rule 2026-12-11 (parent): no Latin name on the screen. The map answers how this Latin string is
        # written in Arabic; a coach the map does not hold keeps his Latin name and says why.
        # the coach table is asked first and is held empty here, so what answers is the map - the path this
        # test is about (tests/test_coach_names_rule.py covers the table answering before the map)
        with mock.patch.object(b, 'coach_ar_lookup', return_value=None):
            c = b.build_coach(None, {}, {'name_latin': 'Khaled Galal', 'name_ar': 'خالد غالال',
                                         'name_ar_source': 'generated'},
                              {'source_url': 'tb', 'read_at_utc': 't'})
        self.assertEqual(c['name_ar'], 'خالد جلال')
        self.assertEqual(c['name_ar_matched_by'], 'player_names_ar.json')
        self.assertNotIn('name_ar_absent', c)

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


class TheCentreFallbackInheritsItsProvenance(unittest.TestCase):
    """A lane that takes a name from the centre takes the centre's account of it too.

    The details lane used to write `name_ar_source: 'source'` over a name the centre had built by rule, so 140
    transliterations reached the screen as "a page said this". The centre records how it got the name; the
    fallback reads that record instead of asserting the best case.
    """

    def test_a_centre_referee_built_by_rule_is_not_published(self):
        rec = {'referee_ar': 'محمد علي موسى',
               'referee_ar_provenance': {'name_source': 'generated'}}
        r = b.build_referee(rec, {}, None, {}, {}, '', None)
        self.assertNotIn('name_ar', r)
        self.assertEqual(r['name_ar_absent'], 'not_published')

    def test_a_centre_referee_a_page_stated_keeps_its_source(self):
        rec = {'referee_ar': 'محمد علي موسى',
               'referee_ar_provenance': {'name_source': 'source', 'source_url': 'u',
                                         'read_at_utc': 't'}}
        r = b.build_referee(rec, {}, None, {}, {}, '', None)
        self.assertEqual(r['name_ar'], 'محمد علي موسى')
        self.assertEqual(r['name_ar_source'], 'source')

    def test_a_centre_stadium_built_by_rule_is_not_published(self):
        rec = {'stadium_ar': 'ملعب إيل ماهالا',
               'stadium_ar_provenance': {'name_source': 'generated'}}
        v = b.build_venue(rec, {}, {}, {})
        self.assertIsNone(v.get('name_ar'))
        self.assertEqual(v['name_ar_absent'], 'not_published')

    def test_a_centre_stadium_a_page_stated_keeps_its_source(self):
        rec = {'stadium_ar': 'ملعب المحلة',
               'stadium_ar_provenance': {'name_source': 'source', 'source_url': 'u',
                                         'read_at_utc': 't'}}
        v = b.build_venue(rec, {}, {}, {})
        self.assertEqual(v['name_ar'], 'ملعب المحلة')
        self.assertEqual(v['name_ar_source'], 'source')


class AWithdrawnBlockDoesNotFreezeTheRow(unittest.TestCase):
    """The row publishes with the withdrawal written down, instead of standing on its last copy."""

    def test_a_withdrawn_referee_name_is_not_a_stop(self):
        prev = {'referee': {'name_ar': 'محمد علي موسى', 'name_ar_source': 'source',
                            'name_latin': 'Mohamed Ali Moussa'}}
        doc = {'referee': {'name_latin': 'Mohamed Ali Moussa', 'name_ar_absent': 'not_published'}}
        gone = b.note_nested(doc, prev, reads=['match page'])
        self.assertIn('referee.name_ar', gone)
        self.assertNotIn('stopped', doc)
        self.assertIn('referee.name_ar', doc.get('absent') or {})

    def test_a_withdrawn_venue_block_is_not_a_stop(self):
        row = b.stopped_row({}, {'fields': ['venue'], 'reason': 'a published field could not be restated'},
                            {'venue': 'not_published'})
        self.assertNotIn('stopped', row)
        self.assertEqual(row['absent']['venue'], 'not_published')

    def test_a_venue_that_went_for_another_reason_still_stops(self):
        row = b.stopped_row({}, {'fields': ['venue'], 'reason': 'a published field could not be restated'},
                            {'venue': 'page_has_no_venue'})
        self.assertEqual(row['stopped']['fields'], ['venue'])


if __name__ == '__main__':
    unittest.main()
