"""The Arabic spelling of a referee comes from the one curated table, and the row says how it was obtained.

2026-12-12 (parent): a flat map, `referee_ar_filled.json`, sat beside `data/referee_names_ar.json` and disagreed with
it. It carried no page and no read time for any entry, it was applied after the referee cell had already settled (so
13 rows published a name and an absence at once), and 6 of its 11 spellings contradicted the curated table. The map is
gone. The table is the one place a spelling is kept, and every entry says whether a source stated it or a person
reviewed it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as B  # noqa: E402


class TheCuratedTableFillsOnlyWhatItKnows(unittest.TestCase):
    def setUp(self):
        self.table = B.load_referee_ar_table()

    def test_the_table_is_not_empty_so_this_proves_something(self):
        self.assertGreater(len(self.table), 10, 'data/referee_names_ar.json is missing or empty')

    def test_a_latin_name_takes_the_curated_arabic(self):
        rec = {'referee_latin': 'Lewis Smith'}
        self.assertEqual(1, B.apply_curated_referee_ar(rec, self.table))
        self.assertEqual('لويس سميث', rec['referee_ar'])
        prov = rec['referee_ar_provenance']
        self.assertEqual('data/referee_names_ar.json', prov['source'])
        self.assertIn(prov['name_ar_source'], ('source', 'reviewed_transliteration'))

    def test_the_lookup_folds_case_because_the_table_key_is_folded(self):
        rec = {'referee_latin': 'lewis smith'}
        self.assertEqual(1, B.apply_curated_referee_ar(rec, self.table))

    def test_a_name_the_table_does_not_hold_is_left_alone(self):
        rec = {'referee_latin': 'Shukri Al Hanfosh'}
        self.assertEqual(0, B.apply_curated_referee_ar(rec, self.table))
        self.assertIsNone(rec.get('referee_ar'))
        self.assertNotIn('referee_ar_provenance', rec)

    def test_a_name_already_on_the_row_is_never_replaced(self):
        rec = {'referee_ar': 'موجود', 'referee_latin': 'Lewis Smith'}
        self.assertEqual(0, B.apply_curated_referee_ar(rec, self.table))
        self.assertEqual('موجود', rec['referee_ar'])

    def test_a_reviewed_spelling_carries_its_reviewer_and_no_invented_read_time(self):
        table = {'x': {'name_ar': 'إكس', 'name_ar_source': 'reviewed_transliteration',
                       'reviewed_at': '2026-12-11', 'reviewed_by': 'instinct agent',
                       'source_url': 'u', 'read_at_utc': None, 'name_latin': 'X'}}
        rec = {'referee_latin': 'X'}
        B.apply_curated_referee_ar(rec, table)
        prov = rec['referee_ar_provenance']
        self.assertNotIn('read_at_utc', prov, 'a read time the entry does not carry is never written')
        self.assertEqual('instinct agent', prov['reviewed_by'])
        self.assertTrue(B.referee_witnessed(rec))
        self.assertEqual('review', B.referee_witness_kind(rec))

    def test_a_spelling_with_neither_a_page_nor_a_review_is_not_witnessed(self):
        rec = {'referee_ar': 'اسم', 'referee_ar_provenance': {'source': 'referee_ar_filled.json'}}
        self.assertFalse(B.referee_witnessed(rec))
        self.assertIsNone(B.referee_witness_kind(rec))


class TheCellHoldsANameOrAState(unittest.TestCase):
    def test_a_name_the_row_cannot_witness_comes_off_and_the_row_keeps_it(self):
        rec = {'match_key': 'k', 'referee_ar': 'اسم',
               'referee_ar_provenance': {'source': 'referee_ar_filled.json'}}
        state = B.settle_referee_line(rec)
        self.assertIsNone(rec.get('referee_ar'))
        self.assertEqual(B.REFEREE_ABSENT_REMOVED, state)
        self.assertEqual('اسم', rec['referee_dropped']['value'])
        self.assertNotIn('referee_ar_provenance', rec)

    def test_the_old_word_is_not_the_word_any_more(self):
        self.assertEqual('sources_read_none_named_one', B.REFEREE_PAGE_HAS_NONE)


if __name__ == '__main__':
    unittest.main()
