"""A red guard has to say how long it has been red.

Owner 2026-12-13 (parent 20:50Z): a guard that stays red for a week is a guard people learn to ignore. The line the
guard prints said "the feed is frozen" and nothing about since when, so the difference between a freeze that started
this morning and one that started five days ago was invisible.

The record lives in `health/lineups_freeze.json` - a run record, not data for the app, so it is not in the served
root. `first_frozen_at` is the start of an episode: a second run in the same minute leaves it where it was, and only a
run that passes clears it, writing `last_recovered_at` and how long the episode stood.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_lineups_are_not_frozen as G  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 18, 45, tzinfo=dt.timezone.utc)


def centre(*kickoffs):
    return {'matches': [{'match_key': 'k%d' % i, 'kickoff_utc': k} for i, k in enumerate(kickoffs)]}


class TheFreezeRecord(unittest.TestCase):
    def state(self, prev, frozen, now, age_h=19.9, waiting=5, published='2026-12-12T22:57:40Z'):
        return G.next_state(prev, frozen, now, 'frozen', age_h, waiting, published)

    def test_the_first_red_run_opens_the_episode(self):
        s = self.state({}, True, NOW)
        self.assertEqual('2026-12-13T18:45:00+00:00', s['first_frozen_at'])
        self.assertIsNone(s['last_recovered_at'])

    def test_a_second_run_a_minute_later_keeps_the_start(self):
        first = self.state({}, True, NOW)
        second = self.state(first, True, NOW + dt.timedelta(minutes=1))
        self.assertEqual(first['first_frozen_at'], second['first_frozen_at'])
        self.assertEqual('2026-12-13T18:46:00+00:00', second['last_checked_at'])

    def test_a_feed_that_moves_again_records_the_recovery_and_how_long_it_stood(self):
        first = self.state({}, True, NOW)
        five_h_later = self.state(first, True, NOW + dt.timedelta(hours=5))
        self.assertEqual('2026-12-13T18:45:00+00:00', five_h_later['first_frozen_at'])
        recovered = self.state(five_h_later, False, NOW + dt.timedelta(hours=5, minutes=1), age_h=0.1)
        self.assertIsNone(recovered['first_frozen_at'])
        self.assertEqual('2026-12-13T23:46:00+00:00', recovered['last_recovered_at'])
        self.assertEqual(5.02, recovered['frozen_for_hours'])

    def test_the_next_freeze_is_a_new_window(self):
        first = self.state({}, True, NOW)
        recovered = self.state(first, False, NOW + dt.timedelta(hours=5), age_h=0.1)
        again = self.state(recovered, True, NOW + dt.timedelta(hours=6))
        self.assertEqual('2026-12-14T00:45:00+00:00', again['first_frozen_at'])
        self.assertEqual(recovered['last_recovered_at'], again['last_recovered_at'])


class TheRedLineCarriesTheNumbers(unittest.TestCase):
    def run_guard(self, d, now, frozen_age_hours, kickoff=None):
        written = now - dt.timedelta(hours=frozen_age_hours)
        ko = kickoff or (now + dt.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
        json.dump(centre(ko), open(os.path.join(d, 'match_center.json'), 'w'))
        json.dump({'generated_at': written.strftime('%Y-%m-%dT%H:%M:%SZ')},
                  open(os.path.join(d, 'expected_lineups.json'), 'w'))
        return subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'guard_lineups_are_not_frozen.py'),
                               '--root', d, '--now', now.strftime('%Y-%m-%dT%H:%M:%SZ')],
                              capture_output=True, text=True)

    def test_a_freeze_of_five_hours_says_five(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        now = dt.datetime(2026, 12, 13, 18, 45)
        self.run_guard(d, now, 5.0)                      # opens the episode at 18:45
        later = now + dt.timedelta(hours=5)
        out = self.run_guard(d, later, 10.0)             # five hours later, feed ten hours old
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('frozen for 5.0 h', out.stdout)

    def test_it_still_fails_while_frozen_and_writes_the_record(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        now = dt.datetime(2026, 12, 13, 18, 45)
        out = self.run_guard(d, now, 19.9)
        self.assertEqual(1, out.returncode)
        st = json.load(open(os.path.join(d, 'health', 'lineups_freeze.json')))
        self.assertEqual('2026-12-13T18:45:00+00:00', st['first_frozen_at'])
        self.assertEqual(1, st['waiting_fixtures'])
        self.assertEqual(3.0, st['ceiling_hours'])

    def test_a_feed_that_moves_passes_and_records_the_recovery(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        now = dt.datetime(2026, 12, 13, 18, 45)
        self.run_guard(d, now, 19.9)
        out = self.run_guard(d, now + dt.timedelta(hours=1), 0.1)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        st = json.load(open(os.path.join(d, 'health', 'lineups_freeze.json')))
        self.assertIsNone(st['first_frozen_at'])
        self.assertEqual('2026-12-13T19:45:00+00:00', st['last_recovered_at'])
        self.assertIn('RECOVERED', out.stdout)


if __name__ == '__main__':
    unittest.main()
