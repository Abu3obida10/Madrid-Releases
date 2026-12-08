"""The unkeyed counter: it must separate "old key the centre already maps" from "nothing maps this key".

The two files it was built for are not in an end state. Measured 2026-12-08 against a 495-row centre carrying 570
recorded legacy keys: match_satellite 128 rows, 119 of their keys recorded on a centre row, 9 not; team_stats 98
rows, 97 recorded, 1 not. A single "unkeyed: 128" would have read as 128 fixtures nobody can join, which is wrong
by a factor of fifteen.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import centre_legacy_map as clm  # noqa: E402

CENTRE = [
    {'match_key': '2026-12-05|12:15|ys:1|ys:2', 'legacy_keys': ['2026-12-05|12:15|al-fayha-fc|al-fateh-sc']},
    {'match_key': '2026-12-04|12:30|ys:3|ys:4', 'legacy_keys': []},
]


class TestUnkeyedCounts(unittest.TestCase):
    def test_three_buckets(self):
        rows = [{'match_key': '2026-12-05|12:15|ys:1|ys:2'},                      # canonical
                {'match_key': '2026-12-05|12:15|al-fayha-fc|al-fateh-sc'},        # the centre records it
                {'match_key': '2026-12-04|12:30|baladiyat|dayrout'},              # nothing maps it
                {'match_key': None}]                                              # no key at all
        c = clm.unkeyed_counts(rows, CENTRE)
        self.assertEqual(c['rows'], 4)
        self.assertEqual(c['canonical'], 1)
        self.assertEqual(c['name_keyed'], 2)
        self.assertEqual(c['centre_records_it'], 1)
        self.assertEqual(c['no_record'], 1)
        self.assertEqual(c['no_key'], 1)
        self.assertEqual(c['centre_records_it'] + c['no_record'], c['name_keyed'])

    def test_dict_keyed_container_is_read_with_its_key(self):
        """team_stats.json keeps its rows in a dict keyed by match_key; reading only lists reported zero rows."""
        doc = {'matches': {'2026-12-05|12:15|al-fayha-fc|al-fateh-sc': {'home': {}}}}
        rows = clm.rows_of_doc(doc)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['match_key'], '2026-12-05|12:15|al-fayha-fc|al-fateh-sc')
        self.assertEqual(clm.unkeyed_counts(rows, CENTRE)['centre_records_it'], 1)


class TestRealFiles(unittest.TestCase):
    def test_counter_matches_the_files(self):
        centre_rows = clm.load_centre_rows(os.path.join(ROOT, 'match_center.json'))
        if not centre_rows:
            self.skipTest('match_center.json not in this checkout')
        for name in ('match_satellite.json', 'team_stats.json'):
            p = os.path.join(ROOT, name)
            if not os.path.exists(p):
                continue
            with self.subTest(file=name):
                with open(p, encoding='utf-8') as f:
                    doc = json.load(f)
                rows = clm.rows_of_doc(doc)
                c = clm.unkeyed_counts(rows, centre_rows)
                self.assertEqual(c['rows'], len(rows), '%s: rows counted twice or skipped' % name)
                self.assertGreater(c['rows'], 0, '%s: no rows read, so the counter proves nothing' % name)
                self.assertEqual(c['canonical'] + c['name_keyed'] + c['no_key'], c['rows'])
                self.assertEqual(c['centre_records_it'] + c['no_record'], c['name_keyed'])


if __name__ == '__main__':
    unittest.main()
