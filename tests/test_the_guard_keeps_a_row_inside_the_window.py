"""The content guard may only let a row leave when the row itself proves the fixture is over.

2026-12-15 (parent 21:26 Cairo). The guard refused every mirror run over three keys, and it was right to: one of them,
2026-12-15|19:00|ys:101628|ys:101629, was 28 minutes past kickoff - a match on a screen. The finished check was the
only proof a row could offer, so a current row had no way to be kept.

2026-12-15 (parent 21:30 Cairo): "the allowance's ceiling is 6 - that is not a guard, that is a pass." The fixed
ceiling is gone. What replaces it is the proof: finished in the base copy, or kickoff past the window the worker
publishes. A row inside the window is refused BY NAME.

Pinned here, against a real git history rather than a mocked one:
  1. a lost row inside the window stops the push, and is named;
  2. the two rows that are seven hours past kickoff do not, on their own;
  3. the ceiling is gone: eleven provably-over rows leave without a number being asked about.
"""
import datetime as _dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import guard_content_not_lost as G  # noqa: E402
import live_window as W  # noqa: E402

WINDOW = 210


def _at(minutes_ago):
    """(match_key, kickoff_utc) for a fixture that kicked off `minutes_ago` minutes ago.

    2026-12-17 (parent 19:24 EET): these were pinned to 2026-12-15 and `main()` reads the real clock, so two days
    later every row in this file was past the 210 minute window and the guard was right to let it go. The case the
    test exists for - a row 28 minutes past kickoff - had stopped existing. The rows are built from the moment the
    test runs, so the 28 minute row is always 28 minutes old.
    """
    t = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=minutes_ago)
    return t.strftime('%Y-%m-%d|%H:%M') + '|ys:101628|ys:101629', t.strftime('%Y-%m-%dT%H:%M:%SZ')


INSIDE, INSIDE_ISO = _at(28)          # 28 minutes past kickoff - a match on a screen
OUTSIDE_A, OUTSIDE_A_ISO = _at(7 * 60)
OUTSIDE_B, OUTSIDE_B_ISO = _at(7 * 60 + 10)


def _row(key, kickoff, status='live'):
    return {'match_key': key, 'kickoff_utc': kickoff, 'status': status}


ROWS = [
    _row(_at(-120)[0], _at(-120)[1], 'not_started'),
    _row(INSIDE, INSIDE_ISO),
    _row(OUTSIDE_A, OUTSIDE_A_ISO),
    _row(OUTSIDE_B, OUTSIDE_B_ISO),
]


class GuardWindowTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._cwd = os.getcwd()
        os.chdir(self.dir)
        self.git('init', '-q')
        self.git('config', 'user.email', 't@example.com')
        self.git('config', 'user.name', 't')
        self.write(ROWS)
        self.commit('base')

    def tearDown(self):
        os.chdir(self._cwd)

    def git(self, *args):
        return subprocess.run(['git'] + list(args), capture_output=True, text=True, cwd=self.dir)

    def write(self, rows):
        with open(os.path.join(self.dir, 'match_live.json'), 'w', encoding='utf-8') as fh:
            json.dump({'rows': rows}, fh)

    def commit(self, message):
        self.git('add', 'match_live.json')
        self.git('commit', '-q', '-m', message)

    def run_guard(self):
        argv = ['guard', '--base', 'HEAD~1', '--no-record', '--message', 'x']
        with mock.patch.object(sys, 'argv', argv), \
                mock.patch.object(W, 'read_max_kick_min', return_value=(WINDOW, 'debug')):
            return G.main()

    def test_a_lost_row_inside_the_window_stops_the_push_and_is_named(self):
        self.write([ROWS[0], ROWS[2], ROWS[3]])
        self.commit('drop the 19:00 row')
        self.assertEqual(1, self.run_guard(), 'a row 28 minutes past kickoff may not leave, so the push is refused')

    def test_the_two_seven_hour_rows_may_leave(self):
        self.write([ROWS[0], ROWS[1]])
        self.commit('drop the two finished fixtures')
        self.assertEqual(0, self.run_guard(), 'both are past the window, so neither is a loss')

    def test_the_ceiling_is_gone(self):
        many = [_row(_at(60 * (8 + i))[0], _at(60 * (8 + i))[1]) for i in range(1, 10)]
        many += [_row(_at(60 * (30 + i))[0], _at(60 * (30 + i))[1]) for i in range(0, 3)]
        self.write([ROWS[0]] + many)
        self.commit('add eleven rows that are all hours old')
        self.write([ROWS[0]])
        self.commit('drop all eleven')
        self.assertEqual(0, self.run_guard(),
                         'eleven rows all prove they are over; a fixed ceiling of six would have refused this')
