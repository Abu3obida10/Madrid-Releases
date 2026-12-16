"""The platform guard counts channels, not spellings.

2026-12-16 (parent 22:53 EET). The guard refused the channels file on `comparable 31` against a floor of 42 while its
own row audit on the same run printed `0 lost | 0 absent | 7 respelled`. Eleven rows lost a counted entry because two
spellings of one channel collapsed into one line: the count was measuring the file's own normalisation, not a value
that left the source. A guard whose number moves when nothing is lost cannot protect anything.

The ceiling stays where it was (PLATFORM_LOST_CEILING = 8). What changed is the unit: one entry per (match, registry
id), and an entry that carries a platform and that nothing can name is refused outright.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import channel_merge as C  # noqa: E402


def row(match_key, *broadcasts):
    return {'match_key': match_key, 'broadcasts': list(broadcasts)}


def bcast(channel, platform, channel_id=None, kind='app'):
    return {'channel': channel, 'platform': platform, 'channel_id': channel_id, 'channel_kind': kind}


class TheUnitIsTheChannel(unittest.TestCase):

    def test_two_spellings_of_one_channel_are_one_value(self):
        rows = [row('2026-12-16|20:00|ys:4032|ys:9783',
                    bcast('MBC شاهد', 'MBC'),
                    bcast('إم بي سي شاهد رياضة', 'شاهد'))]
        self.assertEqual(C.platform_value(rows), 1)
        self.assertEqual(len(C.platform_entry_list(rows)), 1)

    def test_two_broadcasts_carrying_one_id_are_one_value(self):
        rows = [row('k', bcast('a', 'MBC', channel_id='shahid'), bcast('b', 'شاهد', channel_id='shahid'))]
        self.assertEqual(C.platform_value(rows), 1)

    def test_a_platform_renamed_for_the_same_id_is_not_a_loss(self):
        before = [row('k', bcast('MBC شاهد', 'MBC', channel_id='shahid'))]
        after = [row('k', bcast('MBC شاهد', 'شاهد', channel_id='shahid'))]
        self.assertEqual(C.platform_value(before), C.platform_value(after))
        self.assertIsNone(C.platform_refusal(3, 1, 2, floor=C.platform_floor(before),
                                             comparable=C.platform_value(after),
                                             ceiling=C.PLATFORM_LOST_CEILING))

    def test_an_entry_with_no_identity_is_refused(self):
        rows = [row('k', bcast('قناة لا يعرفها السجل', 'شاهد'))]
        kept, unidentified = C.platform_entries(rows)
        self.assertEqual(kept, {})
        self.assertEqual(len(unidentified), 1)
        verdict = C.platform_refusal(3, 0, 3, unidentified=unidentified)
        self.assertTrue(verdict and verdict.startswith('REFUSED'), verdict)
        self.assertIn('no identity', verdict)

    def test_a_channel_id_that_disappears_still_refuses_over_the_ceiling(self):
        before = [row('k%d' % i, bcast('ch', 'شاهد', channel_id='id%d' % i)) for i in range(20)]
        after = [row('k%d' % i, bcast('ch', 'شاهد', channel_id='id%d' % i)) for i in range(5)]
        verdict = C.platform_refusal(5, 5, 0, floor=C.platform_floor(before),
                                     comparable=C.platform_value(after),
                                     ceiling=C.PLATFORM_LOST_CEILING)
        self.assertTrue(verdict and verdict.startswith('REFUSED'), verdict)
        self.assertIn('15', verdict)


if __name__ == '__main__':
    unittest.main()
