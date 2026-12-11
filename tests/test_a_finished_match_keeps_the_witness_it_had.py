#!/usr/bin/env python3
"""A match that has already started is judged on the witness that stood then; one still to come is not.

2026-12-12 (parent): the remaining refusals in match_satellite_verified.json were not neglect - they are today's
finished matches. Their live-feed card was read at 12:54Z and has since been removed from the page, because the page
turned over to tomorrow. There is no page left to read, so a fresh stamp on them would be a lie, and demanding one
refused every finished match for ever.
"""
import datetime as dt
import os
import sys
import unittest
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import check_match_satellite as G  # noqa: E402

BUILD = dt.datetime(2026, 12, 11, 22, 23, tzinfo=dt.timezone.utc)


def _row(read_at):
    return {'frequency_source': G.FEED_SOURCE,
            'witnesses': [{'url': 'https://example.test/page', 'read_at_utc': read_at}]}


class TheWitnessAndTheClock(unittest.TestCase):
    def test_a_finished_match_is_accepted_on_the_witness_it_had(self):
        row = _row('2026-12-11T11:00:00Z')
        ok, why = G.witness_verdict(row, BUILD, started=True)
        self.assertTrue(ok, why)

    def test_a_match_still_to_come_with_an_old_witness_is_still_refused(self):
        row = _row('2026-12-11T11:00:00Z')
        ok, why = G.witness_verdict(row, BUILD, started=False)
        self.assertFalse(ok)
        self.assertIn('older than this build', why)

    def test_a_fresh_witness_passes_whether_started_or_not(self):
        row = _row('2026-12-11T22:00:00Z')
        self.assertTrue(G.witness_verdict(row, BUILD, started=False)[0])
        self.assertTrue(G.witness_verdict(row, BUILD, started=True)[0])

    def test_a_row_with_no_witness_is_refused_even_when_the_match_started(self):
        ok, why = G.witness_verdict({'frequency_source': G.FEED_SOURCE, 'witnesses': []}, BUILD, started=True)
        self.assertFalse(ok, 'a started match still needs a page it was read from')
        self.assertIn('no witnesses', why)

    def test_started_is_read_from_the_fixture_key_in_cairo_time(self):
        self.assertTrue(G._started({'match_key': '2026-12-11|20:00|ys:1|ys:2'}, BUILD))
        self.assertFalse(G._started({'match_key': '2026-12-12|17:30|ys:1|ys:2'}, BUILD))
        self.assertFalse(G._started({'match_key': 'nonsense'}, BUILD))
        self.assertFalse(G._started({'match_key': '2026-12-11|20:00|ys:1|ys:2'}, None))


if __name__ == '__main__':
    unittest.main()
