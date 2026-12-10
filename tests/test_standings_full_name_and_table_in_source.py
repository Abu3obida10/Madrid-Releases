#!/usr/bin/env python3
"""The full name finds the league, and a missing table never reads as an empty one.

16:44 Cairo (parent): a screen searched «الدوري المصري الممتاز» and found nothing, because the standings entry is
keyed «دوري ORA» and carried only «الدوري المصري». The rows were there the whole time - 20 rows, published - so the
fix is a spelling on the same entry, not a new entry and not a row moved. The same message asked that a competition
with `status: no_table_in_source` read as "no table at the source" rather than as an empty table, in a field a reader
can read without knowing this build's status vocabulary.
"""
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_competition_tables', os.path.join(ROOT, 'scripts',
                                                                                       'build_competition_tables.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

EGYPT_CID = 'c365:552'
FULL_NAME = 'الدوري المصري الممتاز'
HIS_NAME = 'دوري ORA'


def table_doc():
    tbl = {'kind': 'league', 'name_ar': 'الدوري المصري', 'row_count': 2, 'status': 'single_source',
           'season': '2026/2027',
           'rows': [{'rank': 1, 'name_ar': 'بيراميدز', 'points': 27},
                    {'rank': 2, 'name_ar': 'الزمالك', 'points': 23}]}
    return {'block': 'competition_standings', 'competitions': {
        HIS_NAME: {'status': 'league', 'competition_id': '552', 'tables': [tbl], 'row_count': 2,
                   'published_table': {'published': True, 'published_rows': 2}},
        'كأس مصر': {'status': 'no_table_in_source', 'competition_id': '553', 'tables': [], 'row_count': None,
                    'reason': '365 answered id 553 with no standings block (knockout competition)'},
        'بطولة بلا id': {'status': 'unreachable', 'tables': [], 'row_count': None},
        'دوري بلا صفوف': {'status': 'league', 'tables': [], 'row_count': 0},
    }}


class TheFullNameFindsTheLeague(unittest.TestCase):
    def test_the_registry_carries_the_full_name_for_the_egyptian_league(self):
        _, _, cid_of, _ = B.load_scope()
        self.assertEqual(cid_of.get(FULL_NAME), EGYPT_CID,
                         'the full name does not resolve to the Egyptian league in data/competition_canonical.json')

    def test_the_entry_answers_to_the_full_name_and_keeps_his_key(self):
        doc = table_doc()
        B.annotate([doc], fill_missing=True)
        B.apply_list_keys(doc)
        rec = doc['competitions'][HIS_NAME]
        self.assertIn(FULL_NAME, rec['aliases'], 'a screen holding the full name still finds nothing')
        self.assertIn(FULL_NAME, rec['keys'], 'keys is what a screen looks up, and it does not carry the full name')
        self.assertEqual(rec['row_count'], 2, 'the rows moved; the fix was supposed to be a spelling only')

    def test_no_second_entry_is_made_for_the_same_competition(self):
        doc = table_doc()
        B.annotate([doc], fill_missing=True)
        B.apply_list_keys(doc)
        holders = [k for k, r in doc['competitions'].items()
                   if FULL_NAME in (r.get('keys') or []) or FULL_NAME in (r.get('aliases') or [])]
        self.assertEqual(holders, [HIS_NAME], 'the full name landed on %r entries' % (holders,))


class AMissingTableIsNotAnEmptyTable(unittest.TestCase):
    def marked(self):
        doc = table_doc()
        B.mark_table_in_source(doc)
        return doc

    def test_a_knockout_the_source_has_no_table_for_says_false(self):
        self.assertIs(self.marked()['competitions']['كأس مصر']['table_in_source'], False)

    def test_a_competition_with_rows_says_true(self):
        self.assertIs(self.marked()['competitions'][HIS_NAME]['table_in_source'], True)

    def test_an_unconfirmed_id_is_null_not_false(self):
        self.assertIsNone(self.marked()['competitions']['بطولة بلا id']['table_in_source'],
                          'a false here blames the source for our own missing id')

    def test_a_league_with_no_rows_is_not_the_same_as_no_table(self):
        rec = self.marked()['competitions']['دوري بلا صفوف']
        self.assertIs(rec['table_in_source'], True)
        self.assertIsNot(rec['table_in_source'], self.marked()['competitions']['كأس مصر']['table_in_source'])

    def test_every_entry_carries_the_answer_and_the_rule_is_written_down(self):
        doc = self.marked()
        missing = [k for k, r in doc['competitions'].items() if 'table_in_source' not in r]
        self.assertEqual(missing, [], 'entries with no answer: %r' % (missing,))
        self.assertIn('no table', doc['table_in_source_rule'])
        for rec in doc['competitions'].values():
            self.assertIn(rec['table_in_source'], (True, False, None))


if __name__ == '__main__':
    unittest.main()
