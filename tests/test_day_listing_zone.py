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

    def test_a_page_with_no_zone_is_no_longer_a_refusal(self):
        # Owner 2026-12-09 (parent 12:42): a page whose zone this layer cannot use publishes its matches with no
        # time instead of refusing the layer, so a fragment carrying no rows has nothing to refuse.
        self.assertIsNone(Y.session_zone(FRAGMENT, '<html></html>'))
        rows, skipped, problems, needs = Y.build([(Y.dt.date(2026, 12, 10), FRAGMENT, 'u', None)],
                                                 {'matches': []}, {}, {})
        self.assertEqual(problems, [])
        self.assertEqual(rows, [])

    def test_an_unknown_zone_name_is_not_accepted(self):
        self.assertIsNone(Y.session_zone(FRAGMENT, SESSION_PAGE.replace('America/Los_Angeles', 'Mars/Base')))


class PinnedZone(unittest.TestCase):
    """Owner 2026-12-09 (parent 12:37): the layer is written in one zone, and a page that names another is refused."""

    def test_a_page_that_names_another_zone_is_read_in_that_zone(self):
        # Owner 2026-12-09 (parent 13:55): the policy changed from refusing the layer to converting with the zone
        # the page named, so this asserts the new policy and not the old refusal.
        self.assertEqual(Y.pinned_listing_zone(FRAGMENT, SESSION_PAGE),
                         ('America/Los_Angeles', 'America/Los_Angeles'))

    def test_a_page_that_names_the_pinned_zone_is_read(self):
        page = SESSION_PAGE.replace('America/Los_Angeles', 'Africa/Cairo')
        self.assertEqual(Y.pinned_listing_zone(FRAGMENT, page), ('Africa/Cairo', 'Africa/Cairo'))

    def test_a_page_that_names_no_zone_is_read_as_the_pin_and_says_the_page_said_nothing(self):
        self.assertEqual(Y.pinned_listing_zone(FRAGMENT, '<html></html>'), ('Africa/Cairo', ''))

    def test_a_zone_the_fragment_prints_wins_over_the_session_page(self):
        frag = SESSION_PAGE.replace('America/Los_Angeles', 'Asia/Riyadh') + FRAGMENT
        self.assertEqual(Y.pinned_listing_zone(frag, SESSION_PAGE), ('Asia/Riyadh', 'Asia/Riyadh'))

    def test_a_zone_that_changes_between_runs_is_visible_in_the_value_returned(self):
        # The field is written every cycle, so a page that changes its zone changes this value before the times go
        # wrong: the same call on two pages must not return the same zone.
        first = Y.pinned_listing_zone(FRAGMENT, SESSION_PAGE)
        second = Y.pinned_listing_zone(FRAGMENT, SESSION_PAGE.replace('America/Los_Angeles', 'Asia/Riyadh'))
        self.assertNotEqual(first[0], second[0])
        self.assertEqual((first[1], second[1]), ('America/Los_Angeles', 'Asia/Riyadh'))


if __name__ == '__main__':
    unittest.main()
