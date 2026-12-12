"""A fixture match_center.json does not carry says `not_in_centre`, not `not_read_this_cycle`.

Owner 2026-12-12 (parent): 257 of the 1,063 rows in the served index have no row in the centre, and all 257 are in
46 competitions the centre does not carry at all. The mark is written on the INDEX: the first attempt ran on the
built documents, which only ever hold fixtures the centre carries, and it renamed 0 fields on the served tree.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as F  # noqa: E402


class TheMarkIsWrittenOnTheIndex(unittest.TestCase):
    def test_a_read_act_word_becomes_not_in_centre(self):
        rows = {'k': {'absent': {'venue': 'not_read_this_cycle', 'form': 'not_probed'}}}
        self.assertEqual(F.mark_index_rows_the_centre_does_not_carry(rows, {'other'}), (1, 2))
        self.assertEqual(rows['k']['absent'], {'venue': 'not_in_centre', 'form': 'not_in_centre'})
        self.assertEqual(rows['k']['centre_state'], 'not_in_centre')

    def test_a_row_the_centre_carries_is_not_touched(self):
        rows = {'k': {'absent': {'venue': 'not_read_this_cycle'}}}
        self.assertEqual(F.mark_index_rows_the_centre_does_not_carry(rows, {'k'}), (0, 0))
        self.assertEqual(rows['k']['absent']['venue'], 'not_read_this_cycle')
        self.assertNotIn('centre_state', rows['k'])

    def test_a_written_source_answer_is_not_overwritten(self):
        rows = {'k': {'absent': {'venue': 'no_source'}}}
        rows_n, fields_n = F.mark_index_rows_the_centre_does_not_carry(rows, set())
        self.assertEqual(fields_n, 0)
        self.assertEqual(rows['k']['absent']['venue'], 'no_source')
        self.assertEqual(rows['k']['centre_state'], 'not_in_centre')

    def test_every_orphan_row_is_marked_even_with_no_absent_map(self):
        rows = {'a': {}, 'b': {'absent': {}}, 'c': {'absent': {'venue': 'not_read_this_cycle'}}}
        self.assertEqual(F.mark_index_rows_the_centre_does_not_carry(rows, set())[0], 3)
        self.assertEqual([rows[k]['centre_state'] for k in ('a', 'b', 'c')], ['not_in_centre'] * 3)

    def test_the_token_buckets_as_unknown_and_not_as_the_sources_answer(self):
        self.assertEqual(F.reason_bucket('not_in_centre', 'venue'), 'unknown')


if __name__ == '__main__':
    unittest.main()
