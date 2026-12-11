#!/usr/bin/env python3
"""A field named `_ar` never carries a Latin spelling.

Owner rule 2026-12-11 (parent): "الحقل اللي اسمه `_ar` ممنوع يحتوي لاتيني؛ لو مفيش عربي يتكتب `null` + السبب". The
builders used to write the Latin original into `name_ar` with `name_ar_source: latin` when no Arabic was known, and
the screen prints what it is handed - so a card that is otherwise Arabic carried "Klemen Mihelak". The name is not
lost: it moves to the Latin field and the row says `name_needs_arabic`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import backfill_confirmed_lineups as bc  # noqa: E402
import build_expected_lineups as bx  # noqa: E402
import build_match_details_feed as b  # noqa: E402

ARABIC = ('\u0600', '\u06ff')


def arabic_fields_holding_latin(node, path='', skip=('absent', 'absent_dropped', 'coverage', 'provenance',
                                                    'sources', 'note', 'rule', 'reason', 'renderings', 'values')):
    """Every `_ar` field in a document whose value has no Arabic letter and at least one Latin one."""
    bad = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in skip:
                continue
            if isinstance(v, str) and k.endswith('_ar') and v.strip():
                if not any(ARABIC[0] <= c <= ARABIC[1] for c in v) and any(c.isalpha() for c in v):
                    bad.append('%s.%s = %r' % (path, k, v))
            bad += arabic_fields_holding_latin(v, path + '.' + k, skip)
    elif isinstance(node, list):
        for i, x in enumerate(node):
            bad += arabic_fields_holding_latin(x, '%s[%d]' % (path, i), skip)
    return bad


class TheLineupLane(unittest.TestCase):
    def test_a_starter_with_no_arabic_keeps_his_name_in_the_latin_field(self):
        absent = {}
        block = b.lineups_carried({'home': {'starters': [
            {'name_ar': 'Klemen Mihelak', 'name_latin': 'Klemen Mihelak', 'shirt_number': 99}]}}, absent)
        row = block['home']['rows'][0]
        self.assertNotIn('name_ar', row)
        self.assertEqual(row['name_latin'], 'Klemen Mihelak')
        self.assertTrue(row['name_needs_arabic'])

    def test_a_starter_with_an_arabic_name_publishes_it_untouched(self):
        block = b.lineups_carried({'home': {'starters': [
            {'name_ar': 'محمد صلاح', 'name_latin': 'Mohamed Salah', 'shirt_number': 10}]}}, {})
        row = block['home']['rows'][0]
        self.assertEqual(row['name_ar'], 'محمد صلاح')
        self.assertNotIn('name_needs_arabic', row)

    def test_a_carried_side_has_no_arabic_field_holding_latin(self):
        block = b.lineups_carried({'home': {'starters': [
            {'name_ar': 'Klemen Mihelak', 'name_latin': 'Klemen Mihelak', 'shirt_number': 99},
            {'name_ar': 'محمد صلاح', 'name_latin': 'Mohamed Salah', 'shirt_number': 10}]}}, {})
        self.assertEqual(arabic_fields_holding_latin(block), [])


class TheShardWriters(unittest.TestCase):
    def test_the_365_reader_does_not_write_a_latin_name_as_arabic(self):
        row = bx.player({'id': 1, 'position': {'id': 1}}, {1: {'name': 'Klemen Mihelak'}})
        self.assertIsNone(row['name_ar'])
        self.assertEqual(row['name_latin'], 'Klemen Mihelak')
        self.assertTrue(row['name_needs_arabic'])
        self.assertEqual(row['name_ar_source'], 'missing')

    def test_the_365_reader_keeps_an_arabic_name_as_arabic(self):
        row = bx.player({'id': 1, 'position': {'id': 1}}, {1: {'name': 'محمد صلاح'}})
        self.assertEqual(row['name_ar'], 'محمد صلاح')
        self.assertIsNone(row['name_latin'])
        self.assertFalse(row['name_needs_arabic'])

    def test_the_backfill_writer_moves_a_latin_spelling_out_of_name_ar(self):
        row = bc.player_row({'name_latin': 'Klemen Mihelak', 'name_ar': 'Klemen Mihelak',
                             'name_ar_source': 'latin'})
        self.assertIsNone(row['name_ar'])
        self.assertEqual(row['name_latin'], 'Klemen Mihelak')
        self.assertTrue(row['name_needs_arabic'])
        self.assertEqual(row['name_ar_source'], 'missing')


class TheDocumentRule(unittest.TestCase):
    """The rule on the document that ships, over every `_ar` field and not only the name fields."""

    def _doc(self):
        return {
            'players': {'home': {'stars': [{'name_ar': 'Abubakr Rahmonqulov'}]}},
            'teams': {'home': {'name_ar': 'Los Angeles FC', 'city_ar': 'Los Angeles, California',
                               'country_ar': 'الولايات المتحدة'}},
            'goals': [{'assist_ar': 'C. Reilly', 'player_ar': 'محمد صلاح'}],
            'lineups': {'home': {'team_ar': 'Trabzonspor', 'status_label_ar': 'مؤكد'}},
            'competition_ar': 'CAF Confederation Cup',
            'channel': {'alt_ar': 'TIME Sport'},
        }

    def test_a_star_row_is_reached_and_his_name_moves_to_the_latin_field(self):
        doc = self._doc()
        b.a_field_states_the_language_it_is_in(doc)
        row = doc['players']['home']['stars'][0]
        self.assertNotIn('name_ar', row)
        self.assertEqual(row['name_latin'], 'Abubakr Rahmonqulov')

    def test_every_other_arabic_field_that_held_latin_is_empty_and_explained(self):
        doc = self._doc()
        b.a_field_states_the_language_it_is_in(doc)
        self.assertIsNone(doc['teams']['home']['city_ar'])
        self.assertEqual(doc['teams']['home']['city'], 'Los Angeles, California')
        self.assertIsNone(doc['goals'][0]['assist_ar'])
        self.assertEqual(doc['goals'][0]['assist_latin'], 'C. Reilly')
        self.assertIsNone(doc['lineups']['home']['team_ar'])
        self.assertEqual(doc['lineups']['home']['team_name_latin'], 'Trabzonspor')
        self.assertIsNone(doc['competition_ar'])
        self.assertEqual(doc['competition_latin'], 'CAF Confederation Cup')
        self.assertIsNone(doc['channel']['alt_ar'])
        self.assertEqual(doc['channel']['alt_latin'], 'TIME Sport')

    def test_an_arabic_value_is_left_alone(self):
        doc = self._doc()
        b.a_field_states_the_language_it_is_in(doc)
        self.assertEqual(doc['goals'][0]['player_ar'], 'محمد صلاح')
        self.assertEqual(doc['teams']['home']['country_ar'], 'الولايات المتحدة')
        self.assertEqual(doc['lineups']['home']['status_label_ar'], 'مؤكد')

    def test_the_document_that_ships_has_no_arabic_field_holding_latin(self):
        doc = self._doc()
        b.a_field_states_the_language_it_is_in(doc)
        self.assertEqual(arabic_fields_holding_latin(doc), [])

    def test_a_value_with_nowhere_to_move_is_emptied_with_its_reason(self):
        doc = {'h2h': {'rows': [{'no_meetings_ar': 'No meetings'}]}}
        b.a_field_states_the_language_it_is_in(doc)
        row = doc['h2h']['rows'][0]
        self.assertIsNone(row['no_meetings_ar'])
        self.assertIn('no_arabic_reading', row['no_meetings_ar_absent'])


if __name__ == '__main__':
    unittest.main()
