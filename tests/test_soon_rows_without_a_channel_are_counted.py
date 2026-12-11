"""The rows that matter are the ones whose kickoff is inside the window the viewer is about to watch.

Pipeline parent 2026-12-11: `not_yet` is not a defect by itself - a match a month away has no announced channel
and that is normal. What is a defect is a match inside the next 48 hours with no channel behind it: the viewer
opens the card and finds nothing. Measured on the served file at 2026-12-11T04:50Z: 95 rows with a kickoff inside
48 hours still said `not_yet`, and 93 of them had never been read at all - "nobody looked" and "we looked and
found none" are two different facts and the file has to tell them apart.
"""
import datetime
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('cm_soon', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)

NOW = datetime.datetime(2026, 12, 11, 4, 50, 0)


def row(hours_ahead, state='not_yet', attempted=None):
    kick = NOW + datetime.timedelta(hours=hours_ahead)
    r = {'match_key': 'k%+d' % hours_ahead, 'kickoff_utc': kick.strftime('%Y-%m-%dT%H:%M:%SZ'),
         'channel_state': state}
    if attempted:
        r['read_attempted_at'] = attempted
    return r


class TheSoonCounterCountsTheWindowThatMatters(unittest.TestCase):
    def test_the_window_is_the_module_constant_not_a_number_in_the_test(self):
        rows = [row(cm.SOON_HOURS - 1), row(cm.SOON_HOURS + 1)]
        out = cm.soon_without_a_channel(rows, NOW)
        self.assertEqual(out['soon'], 1)
        self.assertEqual(out['soon_not_yet'], 1)

    def test_a_row_already_announced_is_not_counted(self):
        out = cm.soon_without_a_channel([row(3, state='announced')], NOW)
        self.assertEqual(out['soon'], 1)
        self.assertEqual(out['soon_not_yet'], 0)

    def test_a_row_that_was_read_and_named_nothing_is_counted_apart_from_one_nobody_looked_at(self):
        rows = [row(3), row(4, attempted='2026-12-11T04:00:00Z')]
        out = cm.soon_without_a_channel(rows, NOW)
        self.assertEqual(out['soon_not_yet'], 2)
        self.assertEqual(out['soon_not_yet_no_attempt'], 1)
        self.assertEqual(out['soon_not_yet_no_attempt_keys'], ['k+3'])

    def test_a_row_past_its_kickoff_is_not_in_the_window(self):
        out = cm.soon_without_a_channel([row(-1)], NOW)
        self.assertEqual(out['soon'], 0)

    def test_a_row_with_no_readable_kickoff_is_skipped_not_guessed(self):
        out = cm.soon_without_a_channel([{'match_key': 'x', 'kickoff_utc': None, 'channel_state': 'not_yet'}], NOW)
        self.assertEqual(out['soon'], 0)


if __name__ == '__main__':
    unittest.main()
