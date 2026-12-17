#!/usr/bin/env python3
"""A row that names its channel in `channel_primary` never publishes an empty `channel_ar`.

Measured on the published centre 2026-12-17: nine rows carried a real channel in `channel_primary`
(تطبيق ثمانية x6, ثمانية 1 x2, ثمانية 2 x1) and an empty `channel_ar`, the field the card draws, so a channel a
person could watch was drawn as nothing. The fill copies the name and marks where it came from.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as centre  # noqa: E402


class T(unittest.TestCase):
    def test_the_name_the_row_already_holds_reaches_the_field_the_card_draws(self):
        rows = [{'channel_ar': '', 'channel_primary': 'تطبيق ثمانية'}]
        self.assertEqual(centre.fill_the_display_name_from_the_primary(rows), 1)
        self.assertEqual(rows[0]['channel_ar'], 'تطبيق ثمانية')
        self.assertEqual(rows[0]['channel_ar_source'], 'primary_fallback')

    def test_a_name_already_there_is_not_replaced_and_carries_no_mark(self):
        rows = [{'channel_ar': 'بي إن سبورت 1', 'channel_primary': 'تطبيق ثمانية'}]
        self.assertEqual(centre.fill_the_display_name_from_the_primary(rows), 0)
        self.assertEqual(rows[0]['channel_ar'], 'بي إن سبورت 1')
        self.assertNotIn('channel_ar_source', rows[0])

    def test_a_row_with_no_channel_at_all_is_left_alone(self):
        rows = [{'channel_ar': None, 'channel_primary': None}, {'channel_ar': '', 'channel_primary': '  '}]
        self.assertEqual(centre.fill_the_display_name_from_the_primary(rows), 0)
        self.assertNotIn('channel_ar_source', rows[0])

    def test_after_the_fill_no_row_announces_a_channel_with_no_name(self):
        rows = [{'channel_state': 'announced', 'channel_ar': '', 'channel_primary': 'ثمانية 1'}]
        centre.fill_the_display_name_from_the_primary(rows)
        self.assertEqual(centre.announced_with_no_channel(rows), [])


if __name__ == '__main__':
    unittest.main()
