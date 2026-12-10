"""A table the file cannot date says so, a table with no source says which one it would need, and a drop is named.

Pipeline parent 2026-12-11: nine published tables carried no `fetched_at` at all, so an absent key read as fresh to
every consumer that checks `if row.get(...)`, and three of them carried another season's rows inside a file stamped
today. The file now carries the fact instead of the silence: `fetched_at` present and null, `rows_dated` false, the
reason on the row, and `no_source` with the competition it would have to be linked to.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_table as B  # noqa: E402

LINKS = {'no_source': {'943489': {'reason': 'no source competition is established', 'competition_label': 'كأس الرابطة المصرية', 'group': 'A'}},
         'hold': {'9468': {'reason': 'the source returns four groups in one array'}},
         'drop': {'9322': 'state error with zero rows'}}


class AnUndatedTableSaysSo(unittest.TestCase):
    def test_a_table_with_no_fetched_at_gets_an_explicit_null_and_a_reason(self):
        doc = {'tables': [{'league_id': '268', 'state': 'ok', 'rows': [{'rank': 1}]}]}
        B.apply_source_marks(doc, LINKS)
        t = doc['tables'][0]
        self.assertIn('fetched_at', t)
        self.assertIsNone(t['fetched_at'])
        self.assertFalse(t['rows_dated'])
        self.assertTrue(t['rows_not_dated_reason'])

    def test_a_dated_table_is_marked_dated_and_loses_the_reason(self):
        doc = {'tables': [{'league_id': '48', 'fetched_at': '2026-12-10T22:20:15Z',
                           'rows_not_dated_reason': 'stale text'}]}
        B.apply_source_marks(doc, LINKS)
        t = doc['tables'][0]
        self.assertTrue(t['rows_dated'])
        self.assertNotIn('rows_not_dated_reason', t)

    def test_a_table_with_no_source_is_named_with_the_competition_it_needs(self):
        doc = {'tables': [{'league_id': '943489', 'state': 'ok', 'rows': [{'rank': 1}]}]}
        B.apply_source_marks(doc, LINKS)
        t = doc['tables'][0]
        self.assertEqual(t['state'], 'no_source')
        self.assertEqual(t['no_source_competition_label'], 'كأس الرابطة المصرية')
        self.assertEqual(t['group'], 'A')

    def test_a_held_table_carries_the_reason_it_is_held(self):
        doc = {'tables': [{'league_id': '9468', 'state': 'incomplete_names', 'rows': [{'rank': 1}]}]}
        B.apply_source_marks(doc, LINKS)
        self.assertIn('four groups', doc['tables'][0]['rows_not_dated_reason'])

    def test_a_dropped_table_is_removed_and_its_values_counted_so_the_write_is_not_read_as_loss(self):
        doc = {'tables': [{'league_id': '9322', 'state': 'error', 'league_name_latin': '2. Division A'},
                          {'league_id': '48', 'fetched_at': 'x'}]}
        dropped = B.apply_source_marks(doc, LINKS)
        self.assertEqual([t['league_id'] for t in doc['tables']], ['48'])
        self.assertGreater(dropped, 0)


class TheLinkFileCarriesItsEvidence(unittest.TestCase):
    def test_every_link_names_the_competition_and_why(self):
        doc = json.load(open(os.path.join(ROOT, 'data', 'table_sources.json'), encoding='utf-8'))
        for lid, link in (doc.get('links') or {}).items():
            self.assertTrue(str(link.get('competition_id') or '').isdigit(), 'link %s has no source id' % lid)
            self.assertTrue(link.get('name_ar'), 'link %s has no published name' % lid)
            self.assertGreater(len(link.get('basis') or ''), 40, 'link %s carries no evidence' % lid)
            self.assertTrue(link.get('verified_at'), 'link %s is not dated' % lid)
        for lid, held in (doc.get('hold') or {}).items():
            self.assertTrue(held.get('reason'), 'held %s carries no reason' % lid)


if __name__ == '__main__':
    unittest.main()
