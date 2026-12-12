"""A stored clock re-read in another zone is not a new reading, and one source does not replace two.

Measured 2026-12-12 on three fixtures (Pyramids v National Bank, Al Hazem v Al Qadsiah, El Gouna v Abu Qir): each
moved eleven hours earlier - 18:00Z -> 07:00Z, 14:50Z -> 03:50Z, 15:00Z -> 04:00Z - and on all three `raw_clock`
stayed the same string ("10:00 ص") while `source_display_zone` went America/Los_Angeles to Asia/Riyadh. The zone
came from `source_display_zone_kind: reader_locale`, so the published time changed with the reader's settings and
no page was read again. 365 confirmed all three at the old times.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, HERE)

import kickoff_reread_worker as w
from test_kickoff_reread_worker import qrow, day_html, DAY_URL


class ZoneIsNotARead(unittest.TestCase):
    url = w.ydf.DATE_URL + '?' + w.ydf.locale_date(dt.date(2026, 12, 12))
    key = '2026-12-12|17:00|ys:9888|ys:7943'
    ko = '2026-12-12T17:00:00Z'

    def listing(self, hour='10', zone='Asia/Riyadh'):
        return {'2026-12-12': {'rows': [{'ids': ['9888', '7943'], 'clock': (hour, '00', 'ص')}],
                              'url': self.url, 'zone': zone, 'read_at_utc': '2026-12-12T15:11:57Z'}}

    def row_with_sources(self, n=2, clock='10:00 ص', ko=None):
        ko = ko or self.ko
        srcs = [{'kind': 'listing_read', 'url': 'u%d' % i, 'read_at_utc': '2026-12-08T12:32:25Z',
                 'value_utc': ko, 'raw_clock': clock, 'source_display_zone': 'America/Los_Angeles'}
                for i in range(n)]
        return qrow(self.key, ko, 0, sources=srcs)

    def test_the_same_clock_in_another_zone_does_not_move_the_time(self):
        out = w.plan([self.row_with_sources(1)], self.listing())
        self.assertEqual([], out['corrections'])
        self.assertTrue(any('same clock' in r['why'] for r in out['refused']), out['refused'])

    def test_one_source_does_not_replace_a_time_two_sources_recorded(self):
        out = w.plan([self.row_with_sources(2, clock='11:00 ص')], self.listing())
        self.assertEqual([], out['corrections'])
        self.assertTrue(any('does not replace' in r['why'] for r in out['refused']), out['refused'])

    def test_a_move_of_more_than_six_hours_is_refused(self):
        out = w.plan([self.row_with_sources(1, clock='11:00 ص')], self.listing(hour='23'))
        self.assertEqual([], out['corrections'])
        self.assertTrue(any('zone read as another zone' in r['why'] for r in out['refused']), out['refused'])


if __name__ == '__main__':
    unittest.main()
