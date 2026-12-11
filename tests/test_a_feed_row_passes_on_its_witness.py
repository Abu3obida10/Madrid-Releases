"""A channels-pass row passes the satellite check on its witnesses, never on the name of a field.

Owner 2026-12-11 (parent): if the check accepted `frequency_source: channels_freq_feed.json` as a field, any writer
could type it and walk through, and the check would be a rubber stamp. It needs a page url, a read time, and a read
from this build's cycle - all three, on the row.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import check_match_satellite as C  # noqa: E402

AT = dt.datetime(2026, 12, 11, 13, 0, tzinfo=dt.timezone.utc)


def row(wits, src=C.FEED_SOURCE):
    return {'channel': 'ثمانية 2', 'channel_id': 'thmanyah2', 'frequency_source': src,
            'satellite': 'Arabsat Badr 8', 'position': '26.0E', 'frequency_mhz': 11919, 'witnesses': wits}


class AFeedRowNeedsAllThree(unittest.TestCase):
    def test_a_page_and_a_read_time_and_this_cycle_is_accepted(self):
        ok, why = C.witness_verdict(row([{'url': 'https://live-feed.net/tv-guide',
                                          'read_at_utc': '2026-12-11T12:34:00Z'}]), AT)
        self.assertTrue(ok, why)

    def test_a_row_with_no_witnesses_is_refused(self):
        ok, why = C.witness_verdict(row([]), AT)
        self.assertFalse(ok)
        self.assertIn('no witnesses', why)

    def test_a_witness_with_no_page_url_is_refused(self):
        ok, why = C.witness_verdict(row([{'read_at_utc': '2026-12-11T12:34:00Z'}]), AT)
        self.assertFalse(ok)
        self.assertIn('page url', why)

    def test_a_witness_with_no_read_time_is_refused(self):
        ok, why = C.witness_verdict(row([{'url': 'https://live-feed.net/tv-guide'}]), AT)
        self.assertFalse(ok)
        self.assertIn('read time', why)

    def test_a_read_from_an_older_cycle_is_refused(self):
        ok, why = C.witness_verdict(row([{'url': 'https://live-feed.net/tv-guide',
                                          'read_at_utc': '2026-12-11T02:00:00Z'}]), AT)
        self.assertFalse(ok)
        self.assertIn('older than this build', why)

    def test_one_good_witness_beside_one_bad_one_is_still_refused(self):
        ok, _ = C.witness_verdict(row([{'url': 'https://live-feed.net/tv-guide',
                                        'read_at_utc': '2026-12-11T12:34:00Z'},
                                       {'url': '', 'read_at_utc': '2026-12-11T12:34:00Z'}]), AT)
        self.assertFalse(ok)


if __name__ == '__main__':
    unittest.main()
