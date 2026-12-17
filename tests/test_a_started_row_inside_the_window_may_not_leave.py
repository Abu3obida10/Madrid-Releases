"""A started fixture that is still a match on a screen may not leave the file.

2026-12-15 (parent 21:26 Cairo). The content guard refused every mirror run since at least 18:00Z over three keys:
2026-12-15|12:20|ys:1017726|ys:1017737, 2026-12-15|12:30|ys:582823|ys:150413 (both finished hours earlier, both
correctly gone) and 2026-12-15|19:00|ys:101628|ys:101629, which was 28 minutes past kickoff. The rule that was
missing is the window: a row whose kickoff is inside `max_kick_min` minutes of now is current, and current rows are
carried from origin/main instead of being dropped.

The number is the worker's (`KICKOFF_AGE_UNKNOWN_MIN`, published in /debug as tickGuard.max_kick_min). It is read
from there, and when the read fails the fallback is used AND SAID - a fallback that does not say it is a fallback is
a number from nowhere. Both paths are pinned here, because the row that would be lost if the fallback went wrong is
exactly the 28-minute one.
"""
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import live_scope as S  # noqa: E402
import live_window as W  # noqa: E402

NOW = '2026-12-15T19:28:00Z'


def _answer(payload):
    return io.BytesIO(json.dumps(payload).encode())


class WindowReadTest(unittest.TestCase):

    def test_debug_answers_and_its_number_is_used(self):
        with mock.patch.object(W.urllib.request, 'urlopen', return_value=_answer({'tickGuard': {'max_kick_min': 240}})):
            self.assertEqual((240, 'debug'), W.read_max_kick_min())

    def test_a_route_that_does_not_answer_uses_the_widest_window_and_says_why(self):
        # Owner 2026-12-17 (parent 22:50 Cairo): a guard may not use a fallback number silently, and a fallback that
        # is NARROWER than the truth lets a live row leave. An unreadable route is the widest window, named, with the
        # reason kept for the report.
        with mock.patch.object(W.urllib.request, 'urlopen', side_effect=OSError('down')):
            self.assertEqual((W.WIDEST_MAX_KICK_MIN, 'unavailable'), W.read_max_kick_min())
        self.assertIn('OSError', W.LAST_READ['reason'])
        self.assertEqual('unavailable', W.LAST_READ['source'])

    def test_a_route_without_the_key_uses_the_widest_window_and_says_why(self):
        with mock.patch.object(W.urllib.request, 'urlopen', return_value=_answer({'tickGuard': {}})):
            self.assertEqual((W.WIDEST_MAX_KICK_MIN, 'unavailable'), W.read_max_kick_min())
        self.assertIn('max_kick_min', W.LAST_READ['reason'])

    def test_the_widest_window_is_wider_than_the_worker_documented_value(self):
        self.assertGreater(W.WIDEST_MAX_KICK_MIN, W.FALLBACK_MAX_KICK_MIN,
                           'the unavailable window must refuse MORE rows than the real one, never fewer')


class StartedRowTest(unittest.TestCase):

    def _row(self, key, kickoff):
        return {'match_key': key, 'kickoff_utc': kickoff, 'status': 'live'}

    def test_the_28_minute_row_is_kept_and_carries_the_window(self):
        live = {'rows': [self._row('2026-12-15|19:00|ys:101628|ys:101629', '2026-12-15T19:00:00Z')]}
        kept_in, up, unread, in_window, dropped = S.drop_out_of_scope(
            live, [{'match_key': 'other'}], now_utc=NOW, read_keys={'2026-12-15|19:00|ys:101628|ys:101629'},
            window_min=210, window_source='debug')
        self.assertEqual((0, 0, 0, 1, 0), (kept_in, up, unread, in_window, dropped))
        self.assertEqual('2026-12-15|19:00|ys:101628|ys:101629', live['rows'][0]['match_key'])
        self.assertEqual(210, live['rows'][0]['window_min'], 'the row carries the number it was judged by')
        self.assertEqual('debug', live['rows'][0]['window_source'], 'and where the number came from')

    def test_the_seven_hour_rows_may_leave(self):
        live = {'rows': [self._row('2026-12-15|12:20|ys:1017726|ys:1017737', '2026-12-15T12:20:00Z'),
                         self._row('2026-12-15|12:30|ys:582823|ys:150413', '2026-12-15T12:30:00Z')]}
        kept = S.drop_out_of_scope(live, [{'match_key': 'other'}], now_utc=NOW,
                                   read_keys={'2026-12-15|12:20|ys:1017726|ys:1017737',
                                              '2026-12-15|12:30|ys:582823|ys:150413'},
                                   window_min=210, window_source='debug')
        self.assertEqual((0, 0, 0, 0, 2), kept)
        self.assertEqual([], live['rows'], 'both are past the window, so both may go')

    def test_an_unavailable_window_is_visible_on_the_row(self):
        live = {'rows': [self._row('2026-12-15|19:00|ys:101628|ys:101629', '2026-12-15T19:00:00Z')]}
        S.drop_out_of_scope(live, [{'match_key': 'other'}], now_utc=NOW,
                            read_keys={'2026-12-15|19:00|ys:101628|ys:101629'},
                            window_min=W.WIDEST_MAX_KICK_MIN, window_source='unavailable')
        self.assertEqual('unavailable', live['rows'][0]['window_source'],
                         'a fallback must read as a fallback on the row, not as a published number')

    def test_a_row_with_no_kickoff_is_not_kept_by_this_rule(self):
        live = {'rows': [{'match_key': 'no-ko', 'status': 'live'}]}
        kept = S.drop_out_of_scope(live, [{'match_key': 'other'}], now_utc=NOW, read_keys={'no-ko'},
                                   window_min=210, window_source='debug')
        self.assertEqual((0, 0, 0, 0, 1), kept, 'a row that cannot prove it is current is not kept by a rule that '
                                                 'would then keep it forever')
