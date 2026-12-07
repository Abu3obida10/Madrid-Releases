"""A team record's lists are deduplicated where the file is written.

Owner 2026-12-07: the published canon carried 278 duplicate list entries across 21 teams - the same merged_from
name 14-15 times each - so a rebuild of identical content looked 282 values lighter than the published file and
the publisher's shrink guard refused it. The writer drops the repetition; the value stays.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_canon  # noqa: E402


class Dedupe(unittest.TestCase):
    def test_the_same_merged_from_name_fifteen_times_becomes_one(self):
        rec = {'cid': 'ys:101668', 'merged_from': ['fm:101668'] * 15}
        self.assertEqual(build_canon.dedupe_record_lists(rec), 14)
        self.assertEqual(rec['merged_from'], ['fm:101668'])

    def test_distinct_entries_keep_their_order(self):
        rec = {'names_ar': ['ب', 'أ', 'ب', 'ج']}
        self.assertEqual(build_canon.dedupe_record_lists(rec), 1)
        self.assertEqual(rec['names_ar'], ['ب', 'أ', 'ج'])

    def test_two_entries_that_only_print_alike_are_two_values(self):
        rec = {'x': [1, '1', 1.0]}
        self.assertEqual(build_canon.dedupe_record_lists(rec), 0)
        self.assertEqual(rec['x'], [1, '1', 1.0])

    def test_a_repeated_object_is_one_value(self):
        rec = {'x': [{'a': 1, 'b': 2}, {'b': 2, 'a': 1}]}
        self.assertEqual(build_canon.dedupe_record_lists(rec), 1)
        self.assertEqual(rec['x'], [{'a': 1, 'b': 2}])

    def test_it_is_idempotent(self):
        rec = {'merged_from': ['a', 'a', 'b']}
        build_canon.dedupe_record_lists(rec)
        self.assertEqual(build_canon.dedupe_record_lists(rec), 0)
        self.assertEqual(rec['merged_from'], ['a', 'b'])

    def test_a_record_without_lists_is_untouched(self):
        rec = {'cid': 'ys:1', 'source': 'team_crests.json'}
        self.assertEqual(build_canon.dedupe_record_lists(rec), 0)
        self.assertEqual(rec, {'cid': 'ys:1', 'source': 'team_crests.json'})

    def test_a_single_entry_list_is_left_alone(self):
        rec = {'fotmob_ids': ['101668']}
        self.assertEqual(build_canon.dedupe_record_lists(rec), 0)
        self.assertEqual(rec['fotmob_ids'], ['101668'])


if __name__ == '__main__':
    unittest.main()
