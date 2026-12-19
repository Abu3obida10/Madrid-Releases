"""A published row the page did not name is carried, and the row says so.

Owner 2026-12-19 (parent 06:25/06:29 EET): 2026-12-19|19:00|ys:149599|ys:102199 was published in the layer, the
next cycle did not name it, the layer dropped it and the content guard refused the push (base 23 -> local 22,
`undeclared match_key`). Every run of match-channels-file was refused on that one row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import channel_listing_layer as cll  # noqa: E402

KEY = '2026-12-19|19:00|ys:149599|ys:102199'


class TheCarryIsWrittenOnTheRow(unittest.TestCase):
    def test_a_published_row_the_page_did_not_name_is_carried_with_both_fields(self):
        previous = [{'match_key': KEY, 'read_at': '2026-12-19T00:40:00Z', 'channel': 'A'}]
        carried = cll.carry_the_rows_the_page_went_quiet_about([], [{'match_key': KEY}], previous, '2026-12-19T02:00:00Z')
        self.assertEqual(len(carried), 1)
        self.assertEqual(carried[0]['carried_from_previous_publish'], '2026-12-19T00:40:00Z')
        self.assertEqual(carried[0]['source_silent_since'], '2026-12-19T00:40:00Z')
        self.assertEqual(carried[0]['carried_at'], '2026-12-19T02:00:00Z')

    def test_a_row_the_page_named_this_cycle_is_not_carried(self):
        previous = [{'match_key': KEY, 'read_at': '2026-12-19T00:40:00Z'}]
        carried = cll.carry_the_rows_the_page_went_quiet_about([{'match_key': KEY}], [{'match_key': KEY}],
                                                               previous, '2026-12-19T02:00:00Z')
        self.assertEqual(carried, [])

    def test_a_row_whose_match_left_the_centre_is_not_carried(self):
        # the centre is the judge of whether a match exists; the page is only a source for its channel
        previous = [{'match_key': KEY, 'read_at': '2026-12-19T00:40:00Z'}]
        carried = cll.carry_the_rows_the_page_went_quiet_about([], [], previous, '2026-12-19T02:00:00Z')
        self.assertEqual(carried, [])

    def test_a_second_carry_keeps_the_first_stamp(self):
        previous = [{'match_key': KEY, 'read_at': '2026-12-19T02:00:00Z',
                     'carried_from_previous_publish': '2026-12-19T00:40:00Z',
                     'source_silent_since': '2026-12-19T00:40:00Z'}]
        carried = cll.carry_the_rows_the_page_went_quiet_about([], [{'match_key': KEY}], previous, '2026-12-19T03:00:00Z')
        self.assertEqual(carried[0]['carried_from_previous_publish'], '2026-12-19T00:40:00Z')
        self.assertEqual(carried[0]['source_silent_since'], '2026-12-19T00:40:00Z')


class TheCountsSayHowManyWereCarried(unittest.TestCase):
    def test_the_stats_carry_the_number(self):
        src = open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'channel_listing_layer.py'),
                   encoding='utf-8').read()
        self.assertIn("'carried_from_previous_publish': len(carried_rows)", src)


if __name__ == '__main__':
    unittest.main()
