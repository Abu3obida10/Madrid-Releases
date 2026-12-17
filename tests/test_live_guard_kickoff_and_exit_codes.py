"""The guard sees a match that has kicked off even when no row says LIVE, and a paused lane is not an unreadable one.

Owner 2026-12-08 (parent 12:35Z): live_lane_guard.in_play() read only a row's status. A preseeded row carries none and
the centre had no LIVE row, so with the lane standing still the guard passed four hours of silence. And
live_from_lane returned 2 for both a paused lane and an unreadable one, which the retry loop accepted.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_lane_guard as G  # noqa: E402
import live_from_lane as L  # noqa: E402

# 2026-12-17 (parent 16:41 EET): NOW and the kickoffs were pinned to 2026-12-08. The relations between them are the
# test; the day they name is not, and a fixture that only ever describes one afternoon cannot notice a rule that
# breaks today. NOW is the moment the test runs, and every kickoff below is an offset from it.
NOW = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)


def _at(minutes):
    """A kickoff `minutes` away from NOW, in the stamp the guard reads."""
    return (NOW + dt.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')


def _root(rows):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, 'match_live.json'), 'w', encoding='utf8') as f:
        json.dump({'rows': rows}, f)
    return d


def _row(key, kickoff, status=None):
    return {'match_key': key, 'kickoff_utc': kickoff, 'status': status}


class InPlayByKickoff(unittest.TestCase):
    def test_a_statusless_row_that_kicked_off_thirty_minutes_ago_is_in_play(self):
        self.assertEqual(G.in_play(_root([_row('a', _at(-30))]), NOW), ['a'])

    def test_a_row_kicking_off_within_two_hours_is_in_play(self):
        self.assertEqual(G.in_play(_root([_row('a', _at(30), 'not_started')]), NOW), ['a'])

    def test_a_row_kicking_off_three_hours_ahead_is_not_in_play(self):
        self.assertEqual(G.in_play(_root([_row('a', _at(180), 'not_started')]), NOW), [])

    def test_a_row_recorded_as_over_is_not_in_play(self):
        self.assertEqual(G.in_play(_root([_row('a', _at(-30), 'finished'),
                                          _row('b', _at(-30), 'postponed')]), NOW), [])

    def test_a_row_past_the_play_window_is_not_in_play(self):
        self.assertEqual(G.in_play(_root([_row('a', _at(-270), 'not_started')]), NOW), [])

    def test_a_row_without_a_readable_kickoff_is_not_guessed_at(self):
        self.assertEqual(G.in_play(_root([_row('a', None), _row('b', 'garbage')]), NOW), [])


class ExitCodes(unittest.TestCase):
    def test_paused_and_unreadable_are_different_codes(self):
        self.assertNotEqual(L.RC_PAUSED, L.RC_UNREADABLE)
        self.assertEqual((L.RC_PAUSED, L.RC_UNREADABLE), (2, 3))

    def test_an_unreadable_lane_returns_the_unreadable_code(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        old = sys.argv
        sys.argv = ['live_from_lane.py', '--input', os.path.join(d, 'missing.json'), '--root', d]
        try:
            self.assertEqual(L.main(), L.RC_UNREADABLE)
        finally:
            sys.argv = old

    def test_the_retry_loop_accepts_the_paused_code_and_keeps_the_unreadable_one_for_the_end(self):
        """Owner 2026-12-08 (parent): rc 3 used to end the step on the spot, and the reset just before it had thrown
        away the stale header the failed read publishes, so the served file stayed frozen with a header that still
        called itself live. The loop now carries 3 and the step ends on it after the header is committed, so the
        run is still red and the file still tells the truth."""
        text = open(os.path.join(ROOT, '.github', 'workflows', 'live-lane-mirror.yml'), encoding='utf8').read()
        self.assertIn('if [ "${rc:-0}" -eq 3 ]; then LANE_RC=3;', text)
        self.assertIn('exit "${LANE_RC:-0}"', text)
        self.assertNotIn('[ "$rc" -eq 3 ] || exit "$rc"', text)


if __name__ == '__main__':
    unittest.main()
