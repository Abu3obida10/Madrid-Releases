#!/usr/bin/env python3
"""The Arabic referee name comes from the source that states it, and a row without one says why.

Owner 2026-12-15 10:34 Cairo (parent): 154 rows counted as missing a referee all had a Latin name published and none
had an Arabic one. Two defects sat behind one number: a Latin spelling read off a host this build may not publish,
and no written reason on a block that held that unusable name. These cases pin the rule and the words:

  - Arabic is `officials[].name`, Latin is `officials[].nameForURL`, and neither field is ever filled from the other;
  - a value taken from 365 says 365 in `provenance`, not the FotMob page it used to name;
  - a row that ends up with no Arabic carries a sentence naming what was asked and what came back, and the block
    carries the one-word token `coverage_missing_reasons` groups by.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import referee_names_ar as rn  # noqa: E402

GAME = 'https://webws.365scores.com/web/game/?appTypeId=5&langId=27&gameId=4732612'
READ = '2026-12-15T08:00:00Z'
TABLE = {
    'federico la penna': {'name_ar': 'فيديريكو لا بينا', 'name_ar_source': 'transliteration',
                          'name_latin': 'Federico La Penna', 'source_url': GAME},
}


def a_doc(**ref):
    return {'match_key': 'k|1', 'referee': dict(ref) if ref else {}, 'absent': {}}


class TheRefereeNameComesFromTheSourceThatStatesIt(unittest.TestCase):
    def test_an_arabic_official_fills_the_arabic_field_and_says_365(self):
        doc = a_doc(name_latin=None, name_ar=None, name_ar_source='missing')
        action = rn.settle(doc, {'name': 'محمود البنا', 'nameForURL': 'mahmoud-el-banna'},
                           GAME, READ, table=TABLE)
        self.assertEqual(action, 'arabic_from_365')
        self.assertEqual(doc['referee']['name_ar'], 'محمود البنا')
        self.assertEqual(doc['referee']['name_ar_source'], 'source')
        prov = doc['referee']['provenance']['name_ar']
        self.assertIn('365', prov['source'])
        self.assertEqual(prov['source_url'], GAME)
        self.assertEqual(prov['read_at_utc'], READ)
        self.assertNotIn('referee.name_ar', doc['absent'])

    def test_the_latin_spelling_is_name_for_url_and_says_so(self):
        doc = a_doc()
        rn.settle(doc, {'name': 'Federico La Penna', 'nameForURL': 'federico-la-penna'},
                  GAME, READ, table={})
        ref = doc['referee']
        self.assertEqual(ref['name_latin'], 'Federico La Penna')
        prov = ref['provenance']['name_latin']
        self.assertEqual(prov['source_url'], GAME)
        self.assertEqual(prov['stated_as'], 'nameForURL')
        # the Latin name is not copied into the Arabic field, and the row says why it has none
        self.assertFalse(ref.get('name_ar'))
        self.assertIn('named this referee in Latin only', doc['absent']['referee.name_ar'])
        self.assertIn(GAME, doc['absent']['referee.name_ar'])

    def test_a_row_with_no_arabic_keeps_a_written_reason_and_a_block_token(self):
        doc = a_doc(name_latin='Jon Freemon', name_ar=None, name_ar_source='missing',
                    provenance={'name_latin': {'source': 'FotMob match page',
                                               'source_url': 'not_permitted_source'}})
        doc['coverage'] = {'referee': {'state': 'missing', 'sources': [{'source': '365scores game endpoint'}]}}
        rn.settle(doc, None, GAME, READ, table={})
        rn.state_the_block(doc)
        self.assertEqual(doc['absent']['referee'], rn.NO_ARABIC_LATIN_ONLY)
        self.assertIn('Jon Freemon', doc['absent_reason']['referee'])
        # the per-field reason says what was asked and what it answered, and names the read it made
        self.assertIn('may not publish', doc['absent']['referee.name_ar'])
        self.assertIn('Jon Freemon', doc['absent']['referee.name_ar'])
        self.assertIn(GAME, doc['absent']['referee.name_ar'])

    def test_this_pass_does_not_take_the_arabic_from_the_curated_table(self):
        # the table has its own pass in the builder; a second fill here would put its spelling on a row that pass
        # had already declined, and the name would depend on which of the two ran first
        doc = a_doc(name_latin='Federico La Penna', name_ar=None)
        action = rn.settle(doc, None, None, None, table=TABLE)
        self.assertEqual(action, 'reason_written')
        self.assertFalse(doc['referee'].get('name_ar'))
        self.assertIn('referee.name_ar', doc['absent'])

    def test_a_row_that_already_names_him_in_arabic_keeps_it(self):
        doc = a_doc(name_ar='محمود البنا', name_ar_source='source')
        action = rn.settle(doc, {'name': 'someone else', 'nameForURL': 'someone-else'}, GAME, READ, table=TABLE)
        # the Arabic already published is not replaced, and the Latin it lacked is filled from 365
        self.assertEqual(action, 'latin_from_365')
        self.assertEqual(doc['referee']['name_ar'], 'محمود البنا')
        self.assertEqual(doc['referee']['name_ar_source'], 'source')
        self.assertEqual(doc['referee']['name_latin'], 'Someone Else')
        self.assertNotIn('referee.name_ar', doc['absent'])
        self.assertFalse(rn.state_the_block(doc))

    def test_no_source_read_for_the_fixture_is_its_own_word(self):
        doc = a_doc()
        doc['coverage'] = {'referee': {'state': 'not_probed', 'not_read': [{'source': '365scores'}]}}
        self.assertTrue(rn.state_the_block(doc))
        self.assertEqual(doc['absent']['referee'], rn.NO_ARABIC_NOT_READ)

    def test_a_latin_slug_becomes_a_name_and_never_an_arabic_one(self):
        self.assertEqual(rn.latin_from_name_for_url('victor-manuel-rivas'), 'Victor Manuel Rivas')
        self.assertIsNone(rn.latin_from_name_for_url(''))
        fields = rn.official_fields({'name': 'Víctor Manuel Rivas', 'nameForURL': 'victor-manuel-rivas'})
        self.assertIsNone(fields['name_ar'])
        self.assertEqual(fields['name_latin'], 'Victor Manuel Rivas')

class ACarriedRowTakesTheReasonItsDocumentStates(unittest.TestCase):
    """A carried index entry is a copy of the last published row, so it kept `absent.referee: null` for good.

    Owner 2026-12-15 10:34 Cairo (parent): 118 referee blocks were counted `missing` with "no written reason" on the
    served index while the documents behind them already said `not_published`.
    """

    def setUp(self):
        import build_match_details_feed as b
        self.b = b

    def test_a_blank_is_filled_from_the_document(self):
        import json as _json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'a.json')
            with open(path, 'w', encoding='utf-8') as f:
                _json.dump({'absent': {'referee': 'not_published'}}, f)
            row = {'file': path, 'absent': {'referee': None}}
            got = self.b.a_carried_row_takes_the_reason_its_document_states(row)
        self.assertEqual(got, {'referee': 'not_published'})

    def test_a_row_that_already_states_a_reason_is_left_alone(self):
        got = self.b.a_carried_row_takes_the_reason_its_document_states(
            {'file': 'no/such/file.json', 'absent': {'referee': 'source_not_read'}})
        self.assertEqual(got, {})

    def test_a_document_that_says_nothing_does_not_invent_one(self):
        import json as _json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'b.json')
            with open(path, 'w', encoding='utf-8') as f:
                _json.dump({'absent': {}}, f)
            got = self.b.a_carried_row_takes_the_reason_its_document_states({'file': path, 'absent': {}})
        self.assertEqual(got, {})



if __name__ == '__main__':
    unittest.main()
