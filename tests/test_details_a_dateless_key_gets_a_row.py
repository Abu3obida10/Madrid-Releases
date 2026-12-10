"""A fixture the centre publishes without a kickoff time gets a details row.

The centre keys a fixture it has no time for with `NA` in the time field, publishes `kickoff_utc: null`, and the app
draws it. The index held that row out whole, so five fixtures the centre carries had a file on disk and no row to
reach it - the same silence the postponed exception was added to end. These tests pin the boundary: the centre's own
dateless shape walks in and says the time is unknown, and every other unusable key stays held.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as bf  # noqa: E402

NA_KEY = '2027-01-08|NA|ys:102049|ys:101745'


class ADatelessKeyTheCentrePublishes(unittest.TestCase):
    def test_a_centre_fixture_with_no_time_walks_into_the_index(self):
        row = {'kickoff_utc': None, 'status': 'not_started'}
        self.assertFalse(bf.holds_out(NA_KEY, row))
        self.assertTrue(row['kickoff_time_unknown'])

    def test_the_row_says_the_time_is_unknown_rather_than_missing(self):
        row = {'kickoff_utc': None, 'status': 'not_started'}
        bf.a_dateless_key_the_centre_publishes(NA_KEY, row)
        self.assertIs(row['kickoff_time_unknown'], True)

    def test_a_finished_fixture_with_no_time_stays_held(self):
        row = {'kickoff_utc': None, 'status': 'finished'}
        self.assertTrue(bf.holds_out(NA_KEY, row))
        self.assertNotIn('kickoff_time_unknown', row)

    def test_a_key_that_is_not_a_time_and_not_na_stays_held(self):
        row = {'kickoff_utc': None, 'status': 'not_started'}
        self.assertTrue(bf.holds_out('2027-01-08|banana|ys:1|ys:2', row))
        self.assertNotIn('kickoff_time_unknown', row)

    def test_a_key_with_a_real_time_is_not_held(self):
        row = {'kickoff_utc': '2027-01-08T17:00:00Z', 'status': 'not_started'}
        self.assertFalse(bf.holds_out('2027-01-08|17:00|ys:1|ys:2', row))
        self.assertNotIn('kickoff_time_unknown', row)

    def test_the_postponed_shape_still_walks_in(self):
        row = {'status': 'postponed', 'kickoff_time_unknown': True}
        self.assertFalse(bf.holds_out('postponed|ys:1|ys:2', row))

    def test_na_is_read_without_regard_to_case(self):
        row = {'kickoff_utc': None, 'status': 'not_started'}
        self.assertFalse(bf.holds_out('2027-01-08|na|ys:1|ys:2', row))


if __name__ == '__main__':
    unittest.main()
