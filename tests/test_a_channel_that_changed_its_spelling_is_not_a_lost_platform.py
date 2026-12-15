"""A channel that is still on the row under another spelling is not a lost platform.

Parent 2026-12-15 23:20 Cairo. match-channels-file and refresh-channels-30 both refused for 8.6 hours over one row:
2026-12-15|18:00|ys:189639|ys:9864 carried `name:mbcشاهد platform=MBC` in the previous file, and this run carried the
same channel as `MBC شاهد`. `platforms_not_carried` builds `present` and `values_now` from broadcasts that carry a
platform, so a broadcast with no platform was invisible, the previous key was not found, and the row was reported LOST
- which blocks the whole file.

`mbcشاهد` and `MBC شاهد` are one channel: the difference is a space and the case of the letters. The fold those two
need already exists in `norm`; what it did not strip is a quality tag, so `MBC شاهد HD` is the same channel too.

Both directions are pinned in one run: the real pair is merged, and a channel that really is different is still lost.
A test that only proves the first would pass by making the guard blind.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import channel_merge as M  # noqa: E402

MATCH = '2026-12-15|18:00|ys:189639|ys:9864'


def verdicts(prev, rows):
    M.platforms_not_carried(rows, prev)
    return M.platforms_not_carried.last_verdicts, M.platforms_not_carried(rows, prev)


class TheFold(unittest.TestCase):
    def test_the_space_and_the_case_do_not_make_two_channels(self):
        self.assertEqual(M.channel_name_fold('MBC شاهد'), M.channel_name_fold('mbcشاهد'))

    def test_a_quality_tag_does_not_make_two_channels(self):
        for tag in ('HD', 'FHD', 'Full HD', '4K', 'UHD', 'SD'):
            self.assertEqual(M.channel_name_fold('MBC شاهد ' + tag), M.channel_name_fold('mbcشاهد'),
                             '%s made a second channel out of one' % tag)

    def test_two_channels_that_are_not_one_stay_different(self):
        self.assertNotEqual(M.channel_name_fold('beIN Sports 1'), M.channel_name_fold('mbcشاهد'))


class TheRowThatHeldTheLane(unittest.TestCase):
    def test_the_real_pair_is_merged_and_not_lost(self):
        prev = {(MATCH, ('name', 'mbcشاهد')): 'MBC'}
        rows = [{'match_key': MATCH, 'broadcasts': [{'channel': 'MBC شاهد', 'channel_id': 'mbcshahid'}]}]
        v, missing = verdicts(prev, rows)
        self.assertEqual([x['identity'] for x in v.get('merged') or []], ['name:mbcشاهد'])
        self.assertEqual(missing, [], 'the row that held the lane for 8.6 hours is still reported as a loss')

    def test_a_channel_that_really_left_is_still_lost(self):
        prev = {(MATCH, ('name', 'beIN Sports 1')): 'beIN'}
        rows = [{'match_key': MATCH, 'broadcasts': [{'channel': 'MBC شاهد', 'channel_id': 'mbcshahid'}]}]
        v, missing = verdicts(prev, rows)
        self.assertEqual(v.get('merged') or [], [])
        self.assertEqual(len(missing), 1, 'the guard went blind: a channel that is gone was not reported')
        self.assertEqual(missing[0]['verdict'], 'lost')

    def test_both_in_the_same_run(self):
        prev = {(MATCH, ('name', 'mbcشاهد')): 'MBC',
                (MATCH, ('name', 'beIN Sports 1')): 'beIN'}
        rows = [{'match_key': MATCH, 'broadcasts': [{'channel': 'MBC شاهد HD', 'channel_id': 'mbcshahid'}]}]
        v, missing = verdicts(prev, rows)
        self.assertEqual(len(v.get('merged') or []), 1)
        self.assertEqual([x['identity'] for x in missing], ['name:beIN Sports 1'])


if __name__ == '__main__':
    unittest.main()
