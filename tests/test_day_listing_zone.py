"""The day listing: the zone comes from the session page when the POST fragment has none, and a failed run is recorded.

Owner 2026-12-09 (parent 11:35): 30 pages refused from 06:00Z because the POST fragment prints no settings block.
"""
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import ys_day_fixtures as Y  # noqa: E402

SESSION_PAGE = ('<h6>منطقتك الزمنية</h6>\n   <div class="action">\n  <span>America/Los_Angeles</span>')
FRAGMENT = '<div class="matches-wrapper " id="943229" champ_title="x"></div>'


class SessionZone(unittest.TestCase):
    def test_fragment_without_zone_takes_the_session_page_zone(self):
        self.assertIsNone(Y.listing_zone(FRAGMENT))
        self.assertEqual(Y.session_zone(FRAGMENT, SESSION_PAGE), 'America/Los_Angeles')

    def test_a_zone_the_fragment_prints_wins(self):
        frag = SESSION_PAGE.replace('America/Los_Angeles', 'Africa/Cairo') + FRAGMENT
        self.assertEqual(Y.session_zone(frag, SESSION_PAGE), 'Africa/Cairo')

    def test_neither_prints_a_zone_means_none_and_the_layer_is_refused(self):
        self.assertIsNone(Y.session_zone(FRAGMENT, '<html></html>'))
        rows, skipped, problems, needs = Y.build([(Y.dt.date(2026, 12, 10), FRAGMENT, 'u', None)],
                                                 {'matches': []}, {}, {})
        self.assertTrue(problems)
        self.assertEqual(rows, [])

    def test_an_unknown_zone_name_is_not_accepted(self):
        self.assertIsNone(Y.session_zone(FRAGMENT, SESSION_PAGE.replace('America/Los_Angeles', 'Mars/Base')))


if __name__ == '__main__':
    unittest.main()
