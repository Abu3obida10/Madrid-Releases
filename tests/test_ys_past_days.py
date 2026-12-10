"""What the past-day path reads, and what the upcoming path must not start reading.

2026-12-10: `parse_day` keeps only a row that prints a clock. The two fixtures here are excerpts of real listings -
one competition block with two finished rows from 2026-12-09, one with the two live rows of 2026-12-10 - so the
markup under test is the markup the site serves, not a shape invented to pass.
"""
import os
import sys
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import ys_day_fixtures as UPCOMING  # noqa: E402
import ys_past_days as PAST  # noqa: E402

READ_AT = '2026-12-10T11:28:00Z'


def saved(name):
    with open(os.path.join(HERE, 'fixtures', name), encoding='utf-8') as fh:
        return fh.read()


FINISHED_PAGE = saved('ys_day_2026-12-09_finished_excerpt.html')
LIVE_PAGE = saved('ys_day_2026-12-10_live_excerpt.html')
UPCOMING_PAGE = saved('ys_day_2026-12-08.html')


class AFinishedRowIsRead(unittest.TestCase):
    def test_the_upcoming_parser_cannot_see_it(self):
        # the row prints its score where it would print its clock, so parse_day's clock regex fails and the row is
        # skipped before anything else looks at it
        self.assertEqual([], UPCOMING.parse_day(FINISHED_PAGE))

    def test_the_past_path_reads_it_with_no_time(self):
        rows = PAST.parse_past_day(FINISHED_PAGE, READ_AT)
        self.assertEqual(2, len(rows))
        for r in rows:
            self.assertEqual('finished', r['status'])
            self.assertIsNone(r['kickoff_utc'])
            self.assertEqual('finished_row_no_clock', r['kickoff_source_kind'])

    def test_the_score_is_the_one_the_row_prints(self):
        self.assertEqual({'home': 0, 'away': 3}, PAST.parse_past_day(FINISHED_PAGE, READ_AT)[0]['score'])

    def test_it_carries_the_same_identity_the_upcoming_row_carries(self):
        r = PAST.parse_past_day(FINISHED_PAGE, READ_AT)[0]
        for field in ('comp', 'champ_id', 'match_id', 'round', 'home', 'away', 'ids'):
            self.assertTrue(r.get(field) not in (None, '', []), field)
        self.assertEqual(2, len(r['ids']))


class ALiveRowIsRead(unittest.TestCase):
    def test_the_upcoming_parser_drops_it(self):
        self.assertEqual([], UPCOMING.parse_day(LIVE_PAGE))

    def test_it_is_read_as_a_bound_and_never_as_a_time(self):
        rows = PAST.parse_past_day(LIVE_PAGE, READ_AT)
        self.assertEqual(2, len(rows))
        for r in rows:
            self.assertEqual('live', r['status'])
            self.assertIsNone(r['kickoff_utc'])
            self.assertEqual('live_progress_upper_bound', r['kickoff_source_kind'])
            self.assertEqual(23, r['minutes_elapsed'])
            self.assertEqual('2026-12-10T11:05:00Z', r['kickoff_upper_bound_utc'])

    def test_the_break_is_added_back_after_the_first_half(self):
        self.assertEqual('2026-12-10T10:10:00Z', PAST.upper_bound('2026-12-10T11:28:00Z', 63))

    def test_no_minute_is_no_bound(self):
        self.assertIsNone(PAST.upper_bound(READ_AT, None))


class TheTwoPathsDoNotOverlap(unittest.TestCase):
    def test_the_upcoming_page_still_parses_on_its_own_path(self):
        self.assertGreater(len(UPCOMING.parse_day(UPCOMING_PAGE)), 0)

    def test_the_past_path_takes_no_upcoming_row(self):
        self.assertEqual([], PAST.parse_past_day(UPCOMING_PAGE, READ_AT))


class ARefusalStopsTheRead(unittest.TestCase):
    class Refusing(object):
        def __init__(self):
            self.calls = 0

        def open(self, req, timeout=None):
            self.calls += 1
            raise urllib.error.HTTPError(getattr(req, 'full_url', 'http://x'), 403, 'Forbidden', {}, None)

    def test_one_request_and_no_second_one(self):
        opener = self.Refusing()
        fetched, sources, stopped = PAST.read_past_days(3, opener, pace=0, sleep=lambda s: None)
        self.assertEqual([], fetched)
        self.assertEqual({}, sources)
        self.assertEqual(1, opener.calls)
        self.assertEqual(403, stopped['http'])
        self.assertEqual('http_403', stopped['why'])


class ThePaceIsANumberWithItsReason(unittest.TestCase):
    def test_the_number_is_not_below_what_the_source_accepts(self):
        self.assertGreaterEqual(PAST.PACE_SECONDS, 2.0)

    def test_the_reason_travels_with_the_number(self):
        self.assertIn('429', PAST.PACE_WHY)
        self.assertIn('403', PAST.PACE_WHY)


class AbsenceIsMatchedOnIds(unittest.TestCase):
    def test_a_shared_name_is_not_a_match(self):
        rows = [{'match_id': '1', 'ids': ['10', '20']}, {'match_id': '2', 'ids': ['30', '40']}]
        centre = {'matches': [{'match_key': '2026-12-09|20:00|ys:10|ys:20'}]}
        self.assertEqual({'count': 1, 'match_ids': ['2']}, PAST.absent_from_centre(rows, centre))

    def test_the_order_of_the_pair_does_not_matter(self):
        rows = [{'match_id': '1', 'ids': ['20', '10']}]
        centre = {'matches': [{'match_key': '2026-12-09|20:00|ys:10|ys:20'}]}
        self.assertEqual(0, PAST.absent_from_centre(rows, centre)['count'])


if __name__ == '__main__':
    unittest.main()
