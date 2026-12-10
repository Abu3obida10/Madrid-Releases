"""A stats row the centre does not hold at its key, while the centre holds the same two teams under another key.

That pair is one fixture filed under two identities. The app computes the key from the centre row, looks for it in
match_stats, and finds nothing, so the fixture card says "no stats for this match yet" while the row it wanted sits
in the file under a kickoff or a team id that no longer matches. The guard has to fail on that pair and name both
keys and the field that differs, because otherwise the next writer has to find the second row by hand.

The pair is made of the teams, not the slot. Two different matches kicking off at the same day and time are normal:
measured on the feed, all 36 pairs of rows sharing a day and a time share zero teams. A guard that failed on the
slot would be 36 false positives, so the second case here pins that it does not.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GUARD = os.path.join(ROOT, 'scripts', 'stats_guard.py')


def centre_row(home, away, home_id, away_id, kickoff, key=None):
    row = {'home_ar': home, 'away_ar': away, 'home_team_id': home_id, 'away_team_id': away_id,
           'kickoff_utc': kickoff}
    if key:
        row['match_key'] = key
    return row


def stats_row(home, away, kickoff, key, home_id=None, away_id=None):
    row = {'home_name_ar': home, 'away_name_ar': away, 'kickoff_utc': kickoff, 'match_key': key,
           'stats': [{'name': 'Possession', 'home': '55', 'away': '45'}]}
    if home_id is not None:
        row['home_team_id'] = home_id
    if away_id is not None:
        row['away_team_id'] = away_id
    return row


def run_guard(stats_rows, centre_rows, fenced=()):
    root = tempfile.mkdtemp(prefix='stats_guard_rekey_')
    with open(os.path.join(root, 'match_stats.json'), 'w', encoding='utf-8') as fh:
        json.dump({'matches': stats_rows, 'orphans': [], 'key_map': {}}, fh, ensure_ascii=False)
    with open(os.path.join(root, 'match_center.json'), 'w', encoding='utf-8') as fh:
        json.dump({'matches': centre_rows}, fh, ensure_ascii=False)
    os.makedirs(os.path.join(root, 'data'), exist_ok=True)
    with open(os.path.join(root, 'data', 'scope_dropped.json'), 'w', encoding='utf-8') as fh:
        json.dump({'rows': [{'match_key': k} for k in fenced]}, fh, ensure_ascii=False)
    proc = subprocess.run([sys.executable, GUARD, '--root', root], capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


class StatsGuardNamesTheRekey(unittest.TestCase):
    def test_the_same_two_teams_under_another_key_fail_and_both_keys_are_named(self):
        """The kickoff moved, the teams did not: the row is the same fixture under a second identity."""
        centre = [centre_row('الأهلي', 'الزمالك', '111', '222', '2026-12-20T20:00:00Z')]
        stats = [stats_row('الأهلي', 'الزمالك', '2026-12-20T18:00:00Z',
                           '2026-12-20|18:00|ys:111|ys:222')]
        code, out = run_guard(stats, centre, fenced=['2026-12-20|18:00|ys:111|ys:222'])
        self.assertEqual(code, 1, out)
        self.assertIn('identity drift', out)
        self.assertIn('2026-12-20|18:00|ys:111|ys:222', out)
        self.assertIn('2026-12-20|20:00|ys:111|ys:222', out)
        self.assertIn('kickoff_utc differs', out)

    def test_every_drifting_row_is_counted_and_not_just_the_first(self):
        """Two fixtures under two identities are two rows, and the count says so."""
        centre = [centre_row('الأهلي', 'الزمالك', '111', '222', '2026-12-20T20:00:00Z'),
                  centre_row('بيراميدز', 'إنبي', '333', '444', '2026-12-21T18:00:00Z')]
        stats = [stats_row('الأهلي', 'الزمالك', '2026-12-20T18:00:00Z', '2026-12-20|18:00|ys:111|ys:222'),
                 stats_row('بيراميدز', 'إنبي', '2026-12-21T16:00:00Z', '2026-12-21|16:00|ys:333|ys:444')]
        code, out = run_guard(stats, centre, fenced=['2026-12-20|18:00|ys:111|ys:222',
                                                     '2026-12-21|16:00|ys:333|ys:444'])
        self.assertEqual(code, 1, out)
        self.assertIn('2 row(s) carry a key the centre does not hold', out)

    def test_another_match_at_the_same_day_and_time_is_not_identity_drift(self):
        """The slot is not the identity: two fixtures at one kickoff with different teams are two fixtures."""
        centre = [centre_row('الأهلي', 'الزمالك', '111', '222', '2026-12-20T20:00:00Z')]
        stats = [stats_row('فنربخشة', 'إيرزوروم سبور', '2026-12-20T20:00:00Z',
                           '2026-12-20|20:00|ys:333|ys:444')]
        code, out = run_guard(stats, centre, fenced=['2026-12-20|20:00|ys:333|ys:444'])
        self.assertNotIn('identity drift', out)

    def test_a_row_on_the_key_the_centre_holds_passes(self):
        """The control: nothing to drift from, and the guard stays green."""
        centre = [centre_row('الأهلي', 'الزمالك', '111', '222', '2026-12-20T20:00:00Z')]
        stats = [stats_row('الأهلي', 'الزمالك', '2026-12-20T20:00:00Z',
                           '2026-12-20|20:00|ys:111|ys:222')]
        code, out = run_guard(stats, centre)
        self.assertEqual(code, 0, out)
        self.assertNotIn('identity drift', out)


if __name__ == '__main__':
    unittest.main()
