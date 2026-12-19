"""A centre row with no channel says absent with a reason, not nothing.

Owner 2026-12-19 (parent 09:18 EET): the served centre carried 2026-12-19|12:30|ys:10003|ys:8411 with
commentator, commentator_state and channel_ar all null - silence, which is an absence with no reason. The value
must be `absent`, not `source_page_has_no_field`: that word is a measurement match_channels made by reading a page,
and a centre row with no channel never had one read for it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_center as bmc  # noqa: E402


class SilenceBecomesAbsentWithAReason(unittest.TestCase):
    def test_a_row_with_no_channel_and_no_commentator_gets_absent_and_a_reason(self):
        rows = [{'match_key': 'k', 'channel_ar': None, 'commentator_ar': None}]
        bmc.state_every_row(rows)
        self.assertEqual(rows[0]['channel_state'], 'absent')
        self.assertEqual(rows[0]['commentator_state'], 'absent')
        self.assertTrue(rows[0]['channel_absent_reason'])
        self.assertTrue(rows[0]['commentator_absent_reason'])

    def test_it_never_claims_a_page_was_read(self):
        rows = [{'match_key': 'k'}]
        bmc.state_every_row(rows)
        self.assertNotEqual(rows[0]['channel_state'], 'source_page_has_no_field')
        self.assertNotIn('source_page_has_no_field', rows[0]['channel_absent_reason'])

    def test_a_measured_state_is_not_overwritten(self):
        rows = [{'match_key': 'k', 'channel_ar': 'X', 'channel_state': 'announced',
                 'commentator_state': 'source_page_has_no_field'}]
        bmc.state_every_row(rows)
        self.assertEqual(rows[0]['channel_state'], 'announced')
        self.assertEqual(rows[0]['commentator_state'], 'source_page_has_no_field')

    def test_a_row_that_holds_a_channel_is_left_alone(self):
        rows = [{'match_key': 'k', 'channel_ar': 'beIN 1'}]
        bmc.state_every_row(rows)
        self.assertNotIn('channel_state', rows[0])
        self.assertEqual(rows[0]['commentator_state'], 'absent')


if __name__ == '__main__':
    unittest.main()
