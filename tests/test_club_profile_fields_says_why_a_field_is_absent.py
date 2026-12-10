"""A field with no permitted source says so, instead of being absent and looking like an oversight.

The owner excluded the source that carried five of the sixteen field groups on terms grounds. An absent field with
no status is the field the next agent fills from the nearest source to hand; an absent field with a status and a
reason cannot be filled without someone deleting the reason first.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'data', 'club_profile_fields.json')

REQUESTED = {
    'name_ar', 'name_latin', 'crest', 'founded', 'stadium', 'capacity', 'city', 'coach',
    'coach_appointed', 'honours', 'standing_row', 'season', 'last5', 'top5_players',
    'transfers', 'injuries',
}
NO_SOURCE = {'founded', 'coach_appointed', 'honours', 'injuries'}
NOT_REQUESTED = {'transfers'}


def _doc():
    with open(PATH, encoding='utf-8') as f:
        return json.load(f)


class AFieldWithNoSourceSaysWhy(unittest.TestCase):
    def test_every_requested_field_is_in_the_register(self):
        have = {f['field'] for f in _doc()['fields']}
        self.assertEqual(REQUESTED - have, set(), 'requested fields missing from the register')

    def test_the_fields_without_a_permitted_source_are_marked_not_dropped(self):
        # Owner 2026-12-10: transfers was dropped from the list in his own words, the other four stay and are only
        # deprioritised. A field that quietly moves between those two states is the failure this holds.
        doc = _doc()
        marked = {f['field'] for f in doc['fields'] if f['status'] == 'no_permitted_source'}
        self.assertEqual(marked, NO_SOURCE)
        dropped = {f['field'] for f in doc['fields'] if f['status'] == 'not_requested'}
        self.assertEqual(dropped, NOT_REQUESTED)
        for f in doc['fields']:
            if f['field'] in NO_SOURCE or f['field'] in NOT_REQUESTED:
                self.assertTrue((f.get('note') or '').strip(), 'no reason on %s' % f['field'])
                self.assertEqual(f['sources'], [], 'a field with no source cannot name one: %s' % f['field'])

    def test_the_stadium_is_kept_and_not_shown(self):
        # «ولا الملاعب بتاعتها»: the value stays in the file, the screen does not show it, and no new work is built
        # on it. A stadium that reappears as displayed has to pass through this line first.
        doc = _doc()
        by = {f['field']: f for f in doc['fields']}
        for name in ('stadium', 'capacity'):
            self.assertFalse(by[name]['displayed'], '%s is displayed again' % name)
            self.assertEqual(by[name]['priority'], 'no_new_work')

    def test_a_written_field_names_its_source(self):
        for f in _doc()['fields']:
            if f['status'] == 'written_from_source':
                self.assertTrue(f['sources'], 'field claims a source and names none: %s' % f['field'])

    def test_the_source_that_is_excluded_is_not_offered_for_new_reads(self):
        doc = _doc()
        for f in doc['fields']:
            if f['status'] == 'written_from_source' and not f['source_read_permitted_now']:
                joined = ' '.join(f['sources'])
                self.assertIn('already published', joined,
                              '%s is written from a source that may not be read again; the row has to say so' % f['field'])


if __name__ == '__main__':
    unittest.main()
