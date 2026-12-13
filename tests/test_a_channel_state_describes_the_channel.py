#!/usr/bin/env python3
"""A channel state describes the channel; the age of the read describes the age.

2026-12-13 (parent): `source_stale` was written on every row whose lane stamp was older than
`CHANNEL_ROW_STALE_HOURS`, and a reader treats it as silence - so a channel we know and publish left the card
because time passed. Measured on the built file: 358 of the 360 rows carrying a `channel_ar` were published
`source_stale`, every one of them naming a channel. And a verdict written when the row had no channel
(`none_available`, dated 2026-12-09) sat on 5 rows whose channel had arrived, because the branch that would
have revisited it skipped every row with a channel.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center',
                                               os.path.join(ROOT, 'scripts', 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

KEY = '2026-12-14|18:00|ys:101745|ys:139526'
OLD = '2026-12-13T02:33:49Z'
NOW = '2026-12-13T15:00:00Z'


def lane(stamp=OLD, word='announced'):
    return lambda now: ({KEY: (word, stamp, {'channel_state': word})}, '2026-12-13T11:42:13Z')


class AStaleReadIsNotAStaleChannel(unittest.TestCase):
    def setUp(self):
        self._real = B.load_channel_states_from_the_lane
        B.load_channel_states_from_the_lane = lane()

    def tearDown(self):
        B.load_channel_states_from_the_lane = self._real

    def test_a_row_that_names_a_channel_keeps_its_state(self):
        rec = {'match_key': KEY, 'channel_ar': 'أون سبورت'}
        B.apply_channel_state_export([rec], now=NOW)
        self.assertEqual(rec['channel_state'], 'announced')

    def test_and_the_age_is_written_beside_it(self):
        rec = {'match_key': KEY, 'channel_ar': 'أون سبورت'}
        B.apply_channel_state_export([rec], now=NOW)
        self.assertTrue(12.0 < rec['channel_state_age_hours'] < 13.0, rec['channel_state_age_hours'])

    def test_a_row_with_no_channel_and_an_old_read_is_still_stale(self):
        rec = {'match_key': KEY}
        B.apply_channel_state_export([rec], now=NOW)
        self.assertEqual(rec['channel_state'], 'source_stale')


class AChannelClearsTheVerdictItDisplaced(unittest.TestCase):
    def row(self, **kw):
        rec = {'match_key': KEY, 'channel_ar': 'أون سبورت',
               'channel_state_read_at': OLD,
               'channel_provenance': {'state': 'none_available',
                                      'reason': 'لم يُعلن ناقل هذه المباراة بعد',
                                      'checked_at': '2026-12-09T22:14:55Z',
                                      'source': 'match_channels'}}
        rec.update(kw)
        return rec

    def test_a_no_channel_verdict_does_not_survive_the_channel(self):
        rec = self.row()
        B.settle_channel_provenance({'matches': [rec]})
        self.assertEqual(rec['channel_provenance']['state'], 'announced')

    def test_the_verdict_it_displaced_is_kept_whole(self):
        rec = self.row()
        B.settle_channel_provenance({'matches': [rec]})
        self.assertEqual(rec['channel_provenance_was']['state'], 'none_available')
        self.assertEqual(rec['channel_provenance_was']['checked_at'], '2026-12-09T22:14:55Z')
        self.assertEqual(rec['channel_provenance_was']['reason'], 'لم يُعلن ناقل هذه المباراة بعد')

    def test_a_row_with_no_channel_keeps_its_verdict(self):
        # `none_available` is a finding, so it needs a read behind it; without one the row says not_checked.
        rec = self.row(channel_ar=None, channel_read_at_utc=OLD)
        B.settle_channel_provenance({'matches': [rec]})
        self.assertEqual(rec['channel_provenance']['state'], 'none_available')


if __name__ == '__main__':
    unittest.main()
