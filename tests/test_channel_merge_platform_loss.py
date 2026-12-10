"""A platform that disappears on a TV channel is the rule being applied, not a value being lost.

Owner 2026-12-09 (parent 00:34 EET): channel_merge.py --write refused to publish the whole file because three rows
named «ثمانية 3» / «قنوات ثمانية» lost a platform, and the 32 ids it had repaired were never written. Those rows are
TV channels, and no source names a platform for them, so the refusal held the file for a change it could record. An
empty platform says no source named one; it never says the channel needs none. The value still has to be recorded - a row that quietly loses a field is the defect this guard exists to catch - so it
is written on the row and in the log, and only a loss on a row that is not a TV channel still stops the run.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import channel_merge as M  # noqa: E402


def row(kind, channel='ثمانية 3', cid='thmanyah3', platform=None, match_key='2026-12-06|12:20|ys:463259|ys:101917'):
    return {'match_key': match_key,
            'broadcasts': [{'channel': channel, 'channel_id': cid, 'platform': platform, 'channel_kind': kind}]}


class PlatformLosses(unittest.TestCase):
    def _prev(self, row_, platform='Thmanyah'):
        b = row_['broadcasts'][0]
        return {M.row_key(row_['match_key'], b): platform}

    def test_a_tv_row_that_loses_its_platform_is_recorded_and_publishes(self):
        r = row('tv')
        recorded, blocking = M.platform_losses(self._prev(r), [r])
        self.assertEqual(len(recorded), 1)
        self.assertEqual(blocking, [])
        self.assertEqual(r['broadcasts'][0]['platform_dropped_from'], 'Thmanyah')
        self.assertIn('no platform', r['broadcasts'][0]['platform_dropped_reason'])

    def test_an_app_row_that_loses_its_platform_still_stops_the_run(self):
        r = row('app', channel='تطبيق ثمانية', cid='thmanyahapp')
        recorded, blocking = M.platform_losses(self._prev(r), [r])
        self.assertEqual(recorded, [])
        self.assertEqual(len(blocking), 1)
        self.assertNotIn('platform_dropped_from', r['broadcasts'][0])

    def test_a_row_that_does_not_say_what_it_is_counts_as_a_loss(self):
        r = row(None)
        recorded, blocking = M.platform_losses(self._prev(r), [r])
        self.assertEqual(recorded, [])
        self.assertEqual(len(blocking), 1)

    def test_a_row_that_keeps_its_platform_is_not_a_loss(self):
        r = row('tv', platform='Thmanyah')
        self.assertEqual(M.platform_losses(self._prev(r), [r]), ([], []))


if __name__ == '__main__':
    unittest.main()
