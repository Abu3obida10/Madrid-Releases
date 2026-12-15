"""A lane is stamped by the clock its content was made, not by the clock it was written.

2026-12-15 (parent 18:49 Cairo). Three lanes were being judged on a write stamp:

  * `channels_age_guard.py` tried `updated` first, then `updated_at`, and only then `generated_at`. A file whose
    `updated` moves on every rewrite says it is fresh without anything having been read - measured on
    channel_ys_layer.json: it said fresh at 22:54Z while the newest page behind it was read at 08:03Z.
  * `stamp_cycle.py` tried `updated_at` first for every lane, including `scores` (match_live.json), whose
    `updated_at` has been frozen at 2026-12-15T12:18:57Z while every row inside the file was read seconds ago.

The rule both now follow: a generation clock first (`generated_utc`, `generated_at`), a write stamp only as the
fallback for a file that carries no generation clock at all. These tests hold that order, and hold the fallback so a
file that carries only a write stamp is still stamped exactly as before.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ChannelsAgeGuardReadsTheGenerationClock(unittest.TestCase):
    def setUp(self):
        self.guard = load('channels_age_guard_under_test', 'scripts/channels_age_guard.py')

    def test_generation_utc_wins_over_the_write_stamp(self):
        doc = {'generated_utc': '2026-12-15T12:00:00Z', 'updated': '2026-12-15T16:00:00Z'}
        self.assertEqual(self.guard.stamp_of(doc), '2026-12-15T12:00:00Z',
                         'the generation clock, not the write stamp')

    def test_generated_at_wins_over_updated(self):
        doc = {'generated_at': '2026-12-15T09:00:00Z', 'updated': '2026-12-15T16:00:00Z'}
        self.assertEqual(self.guard.stamp_of(doc), '2026-12-15T09:00:00Z')

    def test_a_file_with_only_a_write_stamp_is_still_stamped(self):
        doc = {'updated': '2026-12-15T16:00:00Z'}
        self.assertEqual(self.guard.stamp_of(doc), '2026-12-15T16:00:00Z',
                         'the fallback still works, so no file loses its age')

    def test_the_version_marker_is_still_cut(self):
        doc = {'generated_at': '2026-12-15T12:00:00Z#196012bb'}
        self.assertEqual(self.guard.stamp_of(doc), '2026-12-15T12:00:00Z')


class StampCycleReadsTheGenerationClock(unittest.TestCase):
    def setUp(self):
        self.sc = load('stamp_cycle_under_test', 'scripts/stamp_cycle.py')

    def test_every_lane_tries_generation_first(self):
        for lane, (_file, fields) in self.sc.LANE_FILES.items():
            with self.subTest(lane=lane):
                self.assertIn(fields[0], ('generated_utc', 'generated_at'),
                              'lane %s is stamped by %s first' % (lane, fields[0]))
                self.assertIn('updated_at', fields,
                              'and a file with only a write stamp still has one to read')

    def test_scores_is_not_stamped_by_match_live_updated_at(self):
        _file, fields = self.sc.LANE_FILES['scores']
        self.assertNotEqual(fields[0], 'updated_at',
                            'match_live.json carries updated_at frozen at 12:18:57Z; it is not the lane clock')


if __name__ == '__main__':
    unittest.main()
