"""A channel id comes from the registry or it is null: this lane used to publish the display name as the id.

Owner 2026-12-09 (parent 00:26 EET): three gate tests on the channel id registry failed on one row,
2026-12-09|13:00|ys:8153|ys:2015789, whose pair carried channel_id «الوطنية 2» - the channel's own name where a
registry key belongs. channels_frequencies.json has that name as the channel_ar of `watania-2`, so the row was
resolvable and the lane simply did not ask.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ys_channel_layer as Y  # noqa: E402


class PairChannelId(unittest.TestCase):
    def test_a_registry_name_resolves_to_its_key(self):
        self.assertEqual(Y.pair_channel_id('الوطنية 2')[0], 'watania-2')

    def test_the_display_name_is_never_the_id(self):
        pair = Y.make_pair('الوطنية 2', None, 'arabic', None)
        self.assertEqual(pair['channel_id'], 'watania-2')
        self.assertNotEqual(pair['channel_id'], 'الوطنية 2')
        self.assertNotIn('channel_id_state', pair)

    def test_a_name_outside_the_registry_carries_no_id_and_says_why(self):
        cid, state = Y.pair_channel_id('قناة لا توجد بهذا الاسم')
        self.assertIsNone(cid)
        self.assertIn('registry', state)
        pair = Y.make_pair('قناة لا توجد بهذا الاسم', None, None, None)
        self.assertIsNone(pair['channel_id'])
        self.assertTrue(pair.get('channel_id_state'))

    def test_every_id_this_lane_writes_is_a_registry_key(self):
        """The rule the gate enforces, applied to the names this lane actually sees."""
        keys = set(Y._registry_ids().values())
        for name in ('الوطنية 2', 'بي إن سبورت 1', 'قناة لا توجد بهذا الاسم'):
            cid, _state = Y.pair_channel_id(name)
            if cid is not None:
                self.assertIn(cid, keys, name)


if __name__ == '__main__':
    unittest.main()
