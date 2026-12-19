"""A name comparison against a frozen served file says so, instead of reading as today's state.

Owner 2026-12-19 (parent 09:36 EET). `match-channels-file` run #488 reported success while `match_channels.json`
stayed at `2026-12-19T06:11:45Z` for 79 minutes. Every name number (`missing_in_served`, `differs_when_both_name_one`,
`both_agree`) was computed against that frozen copy and reported without the fact attached. A counter that measures
an older file is not wrong; a counter that does not say which file it measured is.

`stale_source` is true when the served stamp predates the centre's own `generated_utc`, false when the served copy
has caught up, and null when the served file carries no stamp - unknown is never treated as fresh.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'pipeline', 'channels_lane', 'code'))
import build_upcoming as B  # noqa: E402


class TheServedCopySaysHowOldItIs(unittest.TestCase):
    def test_a_served_file_older_than_the_centre_is_flagged(self):
        d = B.served_source_staleness('2026-12-19T06:11:45Z', '2026-12-19T07:17:27Z')
        self.assertTrue(d['stale_source'])
        self.assertEqual(d['served_generated_utc'], '2026-12-19T06:11:45Z')
        self.assertIsNone(d['served_stale_why'])

    def test_a_served_file_that_caught_up_is_not_flagged(self):
        for served in ('2026-12-19T07:17:27Z', '2026-12-19T07:20:00Z'):
            self.assertFalse(B.served_source_staleness(served, '2026-12-19T07:17:27Z')['stale_source'], served)

    def test_a_missing_stamp_is_unknown_not_fresh(self):
        d = B.served_source_staleness(None, '2026-12-19T07:17:27Z')
        self.assertIsNone(d['stale_source'])
        self.assertIsNone(d['served_generated_utc'])
        self.assertIn('no generated_utc', d['served_stale_why'])

    def test_an_unparseable_stamp_is_not_treated_as_fresh(self):
        d = B.served_source_staleness('not-a-date', '2026-12-19T07:17:27Z')
        self.assertTrue(d['stale_source'])
        self.assertIn('could not be parsed', d['served_stale_why'])


if __name__ == '__main__':
    unittest.main()
