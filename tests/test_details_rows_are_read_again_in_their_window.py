#!/usr/bin/env python3
"""A fixture inside its kickoff window is read again, and the two stamps answer two different questions.

A published row used to be read once, when nothing had been read for it, and never again: a lineup read a day
before the ball stayed on the screen until kickoff. The window and the 45-minute rate live in the code, not in the
cron expression. And a read is not a change: `read_at_utc` moves on every read, `value_changed_at` only when what
the page states became this.
"""
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

NOW = 1796000000  # a fixed instant, so the window is arithmetic and not the wall clock


def rec(kickoff_utc):
    return {'match_key': '2026-12-09|20:00|ys:9825|ys:8633', 'kickoff_utc': kickoff_utc}


def iso(offset_seconds):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(NOW + offset_seconds))


class TheWindowIsSixHoursEitherWay(unittest.TestCase):
    def test_a_fixture_three_hours_away_is_in_the_window(self):
        self.assertTrue(feed.in_refresh_window(rec(iso(3 * 3600)), now=NOW))

    def test_a_fixture_three_hours_played_is_in_the_window(self):
        self.assertTrue(feed.in_refresh_window(rec(iso(-3 * 3600)), now=NOW))

    def test_the_edges_are_inside(self):
        self.assertTrue(feed.in_refresh_window(rec(iso(6 * 3600)), now=NOW))
        self.assertTrue(feed.in_refresh_window(rec(iso(-6 * 3600)), now=NOW))

    def test_a_fixture_two_days_away_is_outside(self):
        self.assertFalse(feed.in_refresh_window(rec(iso(48 * 3600)), now=NOW))

    def test_a_row_with_no_kickoff_is_outside(self):
        self.assertFalse(feed.in_refresh_window(rec(None), now=NOW))


class TheRateIsFortyFiveMinutesPerRow(unittest.TestCase):
    def test_a_row_never_read_is_due(self):
        self.assertTrue(feed.refresh_due(rec(iso(3600)), {}, now=NOW))

    def test_a_row_read_twenty_minutes_ago_is_not_due(self):
        prev = {'last_read_at': iso(-20 * 60)}
        self.assertFalse(feed.refresh_due(rec(iso(3600)), prev, now=NOW))

    def test_a_row_read_fifty_minutes_ago_is_due(self):
        prev = {'last_read_at': iso(-50 * 60)}
        self.assertTrue(feed.refresh_due(rec(iso(3600)), prev, now=NOW))

    def test_the_stamp_may_carry_a_hash_suffix(self):
        prev = {'last_read_at': iso(-50 * 60) + '#3f2a'}
        self.assertTrue(feed.refresh_due(rec(iso(3600)), prev, now=NOW))

    def test_outside_the_window_the_rate_never_makes_it_due(self):
        prev = {'last_read_at': iso(-72 * 3600)}
        self.assertFalse(feed.refresh_due(rec(iso(48 * 3600)), prev, now=NOW))


class AReadIsNotAChange(unittest.TestCase):
    def test_the_stamps_that_only_say_when_the_build_ran_are_not_values(self):
        doc = {'venue': {'name_ar': 'استاد'}, 'written_at': 'a', 'value_changed_at': 'b',
               'renderings': [1], 'conflicts': [], 'first_read': {'reads': []}}
        self.assertEqual(feed.published_values(doc), {'venue': {'name_ar': 'استاد'}})

    def test_a_new_value_is_a_difference_and_the_same_value_is_not(self):
        before = {'venue': {'name_ar': 'استاد'}, 'written_at': 'a'}
        same = {'venue': {'name_ar': 'استاد'}, 'written_at': 'b'}
        other = {'venue': {'name_ar': 'استاد آخر'}, 'written_at': 'b'}
        self.assertEqual(feed.published_values(before), feed.published_values(same))
        self.assertNotEqual(feed.published_values(before), feed.published_values(other))


if __name__ == '__main__':
    unittest.main()


class TheValueStampIsNotAField(unittest.TestCase):
    """`value_changed_at` is written by this build, so no build may name it as a lost field.

    It went into VALUE_STAMP_IGNORED, which decides what counts as a value change, and not into BUILD_METADATA,
    which decides what counts as a field. The first build after it shipped stopped every row it rewrote: 282 of
    951 rows on the served index at 2026-12-09T21:57:09Z, each one stopped on this field alone.
    """

    def test_the_stamp_is_build_metadata(self):
        self.assertIn('value_changed_at', feed.BUILD_METADATA)

    def test_the_stamp_is_not_a_loss(self):
        self.assertFalse(feed.is_loss('value_changed_at'))

    def test_a_stop_that_names_only_the_stamp_is_not_a_stop(self):
        row = feed.stopped_row({'match_key': 'k'},
                               {'fields': ['value_changed_at'], 'reasons': {'value_changed_at': 'x'}}, {})
        self.assertNotIn('stopped', row)

    def test_the_stamp_is_stripped_from_a_stop_left_by_an_earlier_build(self):
        doc = {'stopped': {'fields': ['value_changed_at'], 'reasons': {'value_changed_at': 'x'}}, 'absent': {}}
        self.assertEqual(feed.strip_build_stamps(doc), 1)
        self.assertNotIn('stopped', doc)
