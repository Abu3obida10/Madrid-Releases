#!/usr/bin/env python3
"""A failed read is not a pending announcement, and the guard says so with the row that broke the rule.

2026-12-18 (parent 05:41 EET): three fixtures reached the screen as «القناة لسه ماتعلنتش · تتعاد القراية
2026-12-16T14:30:00Z» while the read behind them had returned HTTP 500. The two failures this pins:

  1. the same row says `channel_not_announced_yet` and `channel_absent.reason == 'read_failed'`;
  2. the row says `channel_not_announced_yet` with an `announce_by` that has already gone by.

A row whose window has not opened yet, and a row that carries its failure as its own reason, are both
clean - the guard must not turn a correct row into a red run.
"""
import datetime
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location(
    'a_failed_read_is_not_a_pending_announcement',
    os.path.join(ROOT, 'pipeline', 'channels_lane', 'code',
                 'assert_a_failed_read_is_not_a_pending_announcement.py'))
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)

NOW = datetime.datetime(2026, 12, 18, 5, 41, tzinfo=datetime.timezone.utc)
STAMP = '2026-12-18T03:39:23Z'


def feed(*rows):
    return {'generated_at_utc': STAMP, 'matches': list(rows)}


class AFailedReadIsNotAPendingAnnouncement(unittest.TestCase):
    def test_a_failed_read_written_as_not_announced_yet_is_a_failure(self):
        doc = feed({'match_key': 'k1', 'channel_status': 'channel_not_announced_yet',
                    'channel_absent': {'reason': 'read_failed', 'http': '500',
                                       'read_at_utc': '2026-12-18T03:38:23Z'}})
        got = G.check(doc, NOW)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]['rule'], 'a_failed_read_is_written_as_not_announced_yet')
        self.assertEqual(got[0]['match_key'], 'k1')
        self.assertEqual(got[0]['http'], '500')

    def test_an_unread_row_whose_window_opened_is_a_failure(self):
        doc = feed({'match_key': 'k2', 'channel_status': 'channel_not_announced_yet',
                    'announce_by': '2026-12-16T14:30:00Z', 'hours_to_kickoff': 34.8})
        got = G.check(doc, NOW)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]['rule'], 'the_read_window_opened_and_nothing_read_the_page')

    def test_a_row_whose_window_has_not_opened_is_clean(self):
        doc = feed({'match_key': 'k3', 'channel_status': 'channel_not_announced_yet',
                    'announce_by': '2026-12-20T14:30:00Z', 'hours_to_kickoff': 80.0})
        self.assertEqual(G.check(doc, NOW), [])

    def test_a_failed_read_that_carries_its_own_reason_is_clean(self):
        doc = feed({'match_key': 'k4', 'channel_status': 'channel_absent',
                    'channel_absent': {'reason': 'read_failed', 'http': '500',
                                       'read_at_utc': '2026-12-18T03:38:23Z',
                                       'next_recheck_at': '2026-12-18T07:38:23Z'}})
        self.assertEqual(G.check(doc, NOW), [])

    def test_a_pending_announcement_that_was_read_is_clean(self):
        doc = feed({'match_key': 'k5', 'channel_status': 'channel_absent',
                    'channel_absent': {'reason': 'not_announced_yet',
                                       'read_at_utc': '2026-12-18T02:07:05Z',
                                       'next_recheck_at': '2026-12-18T06:07:05Z'}})
        self.assertEqual(G.check(doc, NOW), [])

    def test_a_feed_with_no_matches_is_clean_and_says_nothing(self):
        self.assertEqual(G.check({'generated_at_utc': STAMP, 'matches': []}, NOW), [])


if __name__ == '__main__':
    unittest.main()
