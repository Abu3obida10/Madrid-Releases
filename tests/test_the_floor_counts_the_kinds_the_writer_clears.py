"""The floor excludes exactly the kinds the writer treats as carrying no platform.

Owner 2026-12-16 20:09 (parent). Measured on run 349 of match-channels-file: the guard refused with
`platform value would fall to 63 from the 76 this file already carries` on every cycle since 09:39Z, while its own
row audit said `0 lost | 0 absent | 3 respelled`. The thirteen were tv rows: `platform_value` excluded only
`terrestrial`, and `platform_losses` clears `platform` on `tv` rows too (PLATFORM_KINDS_WITHOUT_ONE). A rule the
floor did not know about was reading as a loss.

A real loss still refuses: a value gone from a row that may carry one reaches `blocking`, not `recorded`.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('cm', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)

KIND = '2026-12-16|20:00|ys:1|ys:2'


def row(*broadcasts):
    return [{'match_key': KIND, 'broadcasts': list(broadcasts)}]


def bcast(channel, platform, kind):
    # 2026-12-16 (parent 22:53 EET): identity is the registry id, so a fixture broadcast carries one; the channel name
    # alone is only an identity when the registry knows it.
    return {'channel': channel, 'channel_id': 'id_' + channel, 'platform': platform, 'channel_kind': kind}


class TheFloorCountsTheKindsTheWriterClears(unittest.TestCase):
    def test_a_tv_row_is_not_counted_on_either_side(self):
        self.assertEqual(cm.platform_value(row(bcast('A', 'P', 'tv')), since=None), 0)
        self.assertEqual(cm.platform_value(row(bcast('A', 'P', 'app')), since=None), 1)

    def test_the_same_values_with_the_tv_cleared_publish(self):
        before = row(bcast('A', 'P', 'tv'), bcast('B', 'Q', 'app'))
        after = row(bcast('A', None, 'tv'), bcast('B', 'Q', 'app'))
        floor = cm.platform_value(before, since=None)
        comparable = cm.platform_value(after, since=None)
        self.assertEqual(floor, comparable)
        self.assertIsNone(cm.platform_refusal(entries=2, value=comparable, null=1,
                                              floor=floor, comparable=comparable))

    def test_a_deleted_value_still_refuses(self):
        before = row(bcast('A', 'P', 'app'), bcast('B', 'Q', 'app'))
        after = row(bcast('A', None, 'app'), bcast('B', 'Q', 'app'))
        floor = cm.platform_value(before, since=None)
        comparable = cm.platform_value(after, since=None)
        refusal = cm.platform_refusal(entries=2, value=comparable, null=1,
                                      floor=floor, comparable=comparable)
        self.assertTrue(refusal)
        self.assertIn('would fall to 1', refusal)


if __name__ == '__main__':
    unittest.main()
