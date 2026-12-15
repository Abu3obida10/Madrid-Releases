"""A small platform loss is recorded and published; a block of it still stops the lane.

Owner 2026-12-15 (parent 19:48 Cairo): "RESPELLED is recorded and allowed. LOST is allowed up to a small written
ceiling, and after the ceiling it fails and names the rows."

Measured on run n461 (49591297375, 17:10:57Z):
    REFUSED: platform value would fall to 63 from the 67 this file already carries: 1647 entries, 60 null.
    A row may be added without a platform; a value may not be lost.
Four values, and the lane published nothing: `match_channels.json` stood at 12:39:33Z for five hours while the card
showed the names from before. A guard that stops a lane on a four-value drop is a guard that freezes the screen.

The ceiling is 8, twice the largest shortfall measured on this lane. Below it the run passes and every lost value is
written to `health/channels_platform_lost.json` with its row; above it the refusal names the shortfall and the ceiling.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_merge as C  # noqa: E402


class ASmallLossIsPublished(unittest.TestCase):
    def test_the_drop_that_froze_the_lane_is_allowed(self):
        # a four-value shortfall, the size the measured run lost (the file's own value count is the basis, and the
        # entries must close: 1647 entries = 1587 valued + 60 null)
        self.assertIsNone(C.platform_refusal(1647, 1587, 60, floor=1591, comparable=1587,
                                             ceiling=C.PLATFORM_LOST_CEILING))

    def test_the_ceiling_is_the_number_it_says(self):
        self.assertEqual(C.PLATFORM_LOST_CEILING, 8)

    def test_a_drop_at_the_ceiling_passes_and_one_past_it_stops(self):
        self.assertIsNone(C.platform_refusal(100, 92, 8, floor=100, comparable=92, ceiling=8))
        line = C.platform_refusal(100, 91, 9, floor=100, comparable=91, ceiling=8)
        self.assertIsNotNone(line)
        self.assertIn('91', line)
        self.assertIn('9 below the ceiling of 8', line)

    def test_without_a_ceiling_the_old_refusal_stands(self):
        line = C.platform_refusal(100, 96, 4, floor=100, comparable=96)
        self.assertIsNotNone(line)
        self.assertIn('A row may be added without a platform; a value may not be lost', line)

    def test_the_arithmetic_still_has_to_close(self):
        line = C.platform_refusal(100, 90, 5, floor=None, comparable=90, ceiling=8)
        self.assertIsNotNone(line)
        self.assertIn('does not close', line)


class TheLossIsWrittenDown(unittest.TestCase):
    def test_every_lost_value_lands_in_the_health_file_with_its_row(self):
        lost = [
            {'match_key': '2026-12-15|17:00|ys:1|ys:2', 'identity': 'name=beIN 1', 'platform': 'beIN'},
            {'match_key': '2026-12-15|19:00|ys:3|ys:4', 'identity': 'name=SSC 1', 'platform': 'SSC'},
        ]
        respelled = [{'match_key': '2026-12-15|21:00|ys:5|ys:6', 'identity': 'name=ON Sport', 'platform': 'ON'}]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'health', 'channels_platform_lost.json')
            doc = C.record_platform_loss(4, 67, 63, lost, respelled, path=path)
            with open(path, encoding='utf-8') as fh:
                on_disk = json.load(fh)
        self.assertEqual(on_disk['shortfall'], 4)
        self.assertEqual(on_disk['ceiling'], C.PLATFORM_LOST_CEILING)
        self.assertEqual(len(on_disk['lost']), 2)
        self.assertEqual(on_disk['lost'][0]['match_key'], '2026-12-15|17:00|ys:1|ys:2')
        self.assertEqual(len(on_disk['respelled']), 1)
        self.assertIn('not a loss', on_disk['rule'])
        self.assertEqual(doc['floor'], 67)


if __name__ == '__main__':
    unittest.main()
