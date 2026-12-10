"""The listing cache: a day with a fixture inside two hours is read now, any other day keeps six hours."""
import datetime
import os
import sys
import unittest

# the module lives in scripts/, and a test that only imports by bare name passes under one runner and fails under
# the next: `python3 -m unittest tests.test_listing_ttl` from the repo root could not find it at all.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import listing_ttl  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 8, 22, 0, tzinfo=UTC)


def ko(h, m=0, day=8):
    return datetime.datetime(2026, 12, day, h, m, tzinfo=UTC)


class ListingTtl(unittest.TestCase):
    def test_a_fixture_starting_within_two_hours_reads_the_listing_now(self):
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(23, 30)], NOW), 0)

    def test_a_fixture_that_started_recently_reads_the_listing_now(self):
        # the build keeps a started fixture for three hours, so its listing is never older than the last cycle
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(20, 30)], NOW), 0)
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(19, 30)], NOW), 0)

    def test_the_boundary_counts_as_near(self):
        # three hours back, two hours forward
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(19, 0)], NOW), 0)
        # and two hours forward, measured from a clock that makes it the same day
        later = datetime.datetime(2026, 12, 8, 20, 0, tzinfo=UTC)
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(22, 0)], later), 0)
        # one second past it is not near
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(18, 59)], NOW), listing_ttl.FAR_TTL)

    def test_a_day_whose_fixtures_are_further_out_keeps_six_hours(self):
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(18, 0)], NOW), listing_ttl.FAR_TTL)
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(1, 0, day=9)], NOW), listing_ttl.FAR_TTL)

    def test_a_fixture_on_another_day_does_not_hold_this_listing(self):
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [ko(21, 0, day=9)], NOW), listing_ttl.FAR_TTL)

    def test_a_day_with_no_fixture_at_all_keeps_six_hours(self):
        self.assertEqual(listing_ttl.ttl_for_day(ko(0).date(), [], NOW), listing_ttl.FAR_TTL)


if __name__ == '__main__':
    unittest.main()
