"""A row may not say its channel was announced and name none.

Pipeline parent 2026-12-13. The served 08:32Z centre carried four rows with `channel_state: announced` and an empty
`channel_ar` - الفيحاء × النصر, الرياض × الاتحاد, الهلال × أبها, إسبانيا ١٧ × إيطاليا ١٧. The card draws the channel
slot from that pair, so an empty name beside an announced state is the app telling the owner "this match has no
channel", which the row never said. The state is what is wrong, and it is replaced from the row's own evidence:
a page that was read and named nobody is `source_has_no_broadcaster`, a row with no read behind it is
`not_announced_yet`. The build then refuses to write any row that still contradicts itself.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402


class AnAnnouncedChannelHasAName(unittest.TestCase):
    def test_a_read_page_that_named_nobody_replaces_the_announced_state(self):
        rec = {'match_key': 'K', 'channel_state': 'announced', 'channel_ar': None,
               'channel_read_at_utc': '2026-12-13T08:32:00Z'}
        self.assertEqual(B.refuse_an_announced_channel_with_no_name([rec]), 1)
        self.assertEqual(rec['channel_state'], 'source_has_no_broadcaster')
        self.assertEqual(rec['channel_state_was'], 'announced')
        self.assertEqual(B.announced_with_no_channel([rec]), [])

    def test_a_row_with_no_read_behind_it_says_nobody_has_told_us_yet(self):
        rec = {'match_key': 'K', 'channel_state': 'announced', 'channel_ar': ''}
        B.refuse_an_announced_channel_with_no_name([rec])
        self.assertEqual(rec['channel_state'], 'not_announced_yet')
        self.assertEqual(B.announced_with_no_channel([rec]), [])

    def test_a_row_that_names_its_channel_is_left_alone(self):
        rec = {'match_key': 'K', 'channel_state': 'announced', 'channel_ar': 'بي إن سبورت 1'}
        self.assertEqual(B.refuse_an_announced_channel_with_no_name([rec]), 0)
        self.assertEqual(rec['channel_state'], 'announced')

    def test_the_guard_finds_a_row_the_correction_did_not_run_on(self):
        rows = [{'match_key': 'X', 'channel_state': 'announced', 'channel_ar': '  '},
                {'match_key': 'Y', 'channel_state': 'announced', 'channel_ar': 'بي إن سبورت 2'}]
        self.assertEqual(B.announced_with_no_channel(rows), ['X'])

    def test_a_postponed_row_is_not_a_channel_gap(self):
        rec = {'match_key': 'K', 'channel_state': 'announced', 'channel_ar': None, 'status': 'postponed'}
        self.assertEqual(B.refuse_an_announced_channel_with_no_name([rec]), 0)


if __name__ == '__main__':
    unittest.main()
