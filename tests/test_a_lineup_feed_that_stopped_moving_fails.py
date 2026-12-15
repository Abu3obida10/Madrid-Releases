"""A lineup feed that stopped moving is a red run, not a green one.

Owner 2026-12-13 (parent 20:44Z): of 164 fixtures in the served expected_lineups.json, none had been read inside the
three hours before its own kickoff, the median read was 90.6 hours early, and 35 were read after their match had
started. The file had not been written since 2026-12-12T22:57:57Z while refresh-lineups reported success every few
minutes: the lane skipped its build and passed.

The rule pinned here: a file older than the ceiling, while the centre holds a fixture whose kickoff is inside the
window, fails. A frozen feed with nothing waiting on it is not a freeze, and an unreadable file is not a pass.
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


class AStoppedFeed(unittest.TestCase):
    def test_a_file_older_than_the_ceiling_with_a_fixture_waiting_is_frozen(self):
        doc = {'generated_at': '2026-12-12T22:54:00Z'}
        frozen, why = G.verdict(doc, centre('2026-12-13T19:00:00Z'), NOW)
        self.assertTrue(frozen)
        self.assertIn('19.9 h old', why)

    def test_a_fresh_file_is_not_frozen(self):
        doc = {'generated_at': '2026-12-13T17:30:00Z'}
        frozen, _ = G.verdict(doc, centre('2026-12-13T19:00:00Z'), NOW)
        self.assertFalse(frozen)

    def test_an_old_file_is_a_freeze_even_with_nothing_waiting(self):
        """Owner 2026-12-15 (parent, this lane): the age is absolute.

        The rule used to be that an old file with nothing waiting on it was not a freeze, and that is the state the
        guard stayed silent about for a whole day: at 2026-12-15T20:54Z expected_lineups.json was 20.4 h old and the
        guard answered "no fixture inside the 6 h window; age 20.4 h is not a freeze", because the next kickoff was
        18 h away. A feed nobody is waiting on is still a feed that stopped moving, and the window is the alarm on
        top of the age, not a condition on it."""
        doc = {'generated_at': '2026-12-10T22:54:00Z'}
        frozen, why = G.verdict(doc, centre('2026-12-20T19:00:00Z'), NOW)
        self.assertTrue(frozen)
        self.assertIn('no fixture kicks off inside', why)

    def test_a_file_with_no_clock_is_frozen(self):
        frozen, why = G.verdict({}, centre('2026-12-13T19:00:00Z'), NOW)
        self.assertTrue(frozen)
        self.assertIn('no readable build clock', why)

    def test_the_cli_fails_on_a_frozen_feed_and_passes_on_a_fresh_one(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        json.dump(centre('2026-12-13T19:00:00Z'), open(os.path.join(d, 'match_center.json'), 'w'))
        json.dump({'generated_at': '2026-12-12T22:54:00Z'}, open(os.path.join(d, 'expected_lineups.json'), 'w'))
        frozen = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'guard_lineups_are_not_frozen.py'),
                                 '--root', d, '--now', '2026-12-13T18:45:00Z'], capture_output=True, text=True)
        self.assertEqual(1, frozen.returncode, frozen.stdout + frozen.stderr)
        json.dump({'generated_at': '2026-12-13T18:00:00Z'}, open(os.path.join(d, 'expected_lineups.json'), 'w'))
        fresh = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'guard_lineups_are_not_frozen.py'),
                                '--root', d, '--now', '2026-12-13T18:45:00Z'], capture_output=True, text=True)
        self.assertEqual(0, fresh.returncode, fresh.stdout + fresh.stderr)

    def test_the_lane_runs_the_guard(self):
        wf = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-lineups.yml'), encoding='utf8').read()
        self.assertIn('scripts/guard_lineups_are_not_frozen.py', wf)


if __name__ == '__main__':
    unittest.main()
