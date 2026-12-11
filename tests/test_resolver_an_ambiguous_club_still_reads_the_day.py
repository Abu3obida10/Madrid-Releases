#!/usr/bin/env python3
"""An ambiguous club name is a reason to read the day, not a reason to stop.

Owner 2026-12-11 (parent): 10 fixtures inside the backfill window stayed unresolved. Two of them came back
`ambiguous_club` on one side and `no_club_named` on the other, and the third pass - the one that reads 365's day
listing - was skipped for them, because `ambiguous_club` was the one club verdict the guard did not admit. The
games were in the listing the whole time. The listing matches the pair of names and the kickoff, not one club, so
it is a stricter test than the one that failed.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import resolve_365_fixtures as resolver  # noqa: E402


class TheListingIsReadForEveryVerdictThatHasNoGame(unittest.TestCase):
    def test_an_ambiguous_club_still_reads_the_day(self):
        self.assertTrue(resolver.needs_day_listing({'club_route': 'ambiguous_club'}))

    def test_the_two_routes_that_were_already_admitted_still_are(self):
        self.assertTrue(resolver.needs_day_listing({'club_route': 'no_club_named'}))
        self.assertTrue(resolver.needs_day_listing({'club_route': 'not_found'}))

    def test_a_competition_with_no_id_still_reads_the_day(self):
        self.assertTrue(resolver.needs_day_listing({'state': 'no_competition_named'}))

    def test_a_resolved_row_never_reads_it(self):
        self.assertFalse(resolver.needs_day_listing({'state': 'resolved',
                                                     'club_route': 'ambiguous_club'}))

    def test_a_route_that_has_its_own_error_still_stops(self):
        # a club search that failed for its own reason is a source problem, not a naming one
        self.assertFalse(resolver.needs_day_listing({'club_route': 'club_search_failed'}))


if __name__ == '__main__':
    unittest.main()
