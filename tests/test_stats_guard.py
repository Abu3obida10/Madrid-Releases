"""stats_guard: the key-space invariants that keep match_stats joinable to what the app renders.

Owner 2026-12-07 (relayed 03:50Z, from the verifier's read of the 0.1.24 bytecode). The app does not read a key
out of any file: StatsBook.key computes "yyyy-MM-dd|HH:mm|ys:<home_team_id>|ys:<away_team_id>" from match_center
and StatsBook.parse compares it to match_stats' match_key with exact string equality, no key_map, no fallback.
So the invariant that has to fail the run is a row whose key is not the string the app computes. The earlier
version of this guard compared rows against match_channels, where 320 of 366 sat outside and every one was
reachable - it was measuring the wrong thing and could only get quieter. These tests pin the new question, and
each of the first four goes red against a guard that only checks membership in another file.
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

CENTRE = {'match_key': 'd|10:00|a|b', 'kickoff_utc': '2026-12-07T10:00:00Z',
          'home_team_id': 111, 'away_team_id': 222, 'home_ar': 'أ', 'away_ar': 'ب'}
APP_KEY = '2026-12-07|10:00|ys:111|ys:222'


def run_guard(root):
    p = subprocess.run([sys.executable, GUARD, '--root', root], capture_output=True, text=True)
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def write(root, name, doc):
    with open(os.path.join(root, name), 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)


def stat_row(key, possession=50, kickoff='2026-12-07T10:00:00Z', home='أ', away='ب'):
    return {'match_key': key, 'kickoff_utc': kickoff, 'home_name_ar': home, 'away_name_ar': away,
            'stats': [{'key': 'possession', 'value': possession}]}


class StatsGuardAppKey(unittest.TestCase):
    def test_a_row_the_app_cannot_find_fails(self):
        """The whole point: the app computes its own key, so a row on any other key is a card with no stats."""
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'match_center.json', {'matches': [CENTRE]})
            write(tmp, 'match_stats.json', {'matches': [stat_row('d|10:00|a|b')], 'orphans': []})
            code, out = run_guard(tmp)
            self.assertEqual(code, 1, out)
            self.assertIn('the app cannot find', out)
            self.assertIn(APP_KEY, out)

    def test_a_row_with_no_centre_row_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'match_center.json', {'matches': [CENTRE]})
            write(tmp, 'match_stats.json', {'matches': [stat_row(APP_KEY),
                                                       stat_row('d|12:00|x|y', kickoff='2026-12-07T12:00:00Z',
                                                                home='ج', away='د')], 'orphans': []})
            code, out = run_guard(tmp)
            self.assertEqual(code, 1, out)
            self.assertIn('no match_center row', out)

    def test_a_row_the_centre_cannot_key_is_reported_not_failed(self):
        """Missing team ids in the centre are a centre gap: the app cannot form the key either."""
        with tempfile.TemporaryDirectory() as tmp:
            centre = dict(CENTRE, away_team_id=None)
            write(tmp, 'match_center.json', {'matches': [centre]})
            write(tmp, 'match_stats.json', {'matches': [stat_row('d|10:00|a|b')], 'orphans': []})
            code, out = run_guard(tmp)
            self.assertEqual(code, 0, out)
            self.assertIn('cannot be keyed', out)
            self.assertIn('away_team_id', out)

    def test_a_key_map_target_no_row_carries_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'match_center.json', {'matches': [CENTRE]})
            write(tmp, 'match_stats.json', {'matches': [stat_row(APP_KEY)], 'orphans': [],
                                            'key_map': {'d|10:00|old': 'd|10:00|gone'}})
            code, out = run_guard(tmp)
            self.assertEqual(code, 1, out)
            self.assertIn('key_map target', out)

    def test_duplicate_keys_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'match_center.json', {'matches': [CENTRE]})
            write(tmp, 'match_stats.json', {'matches': [stat_row(APP_KEY), stat_row(APP_KEY)], 'orphans': []})
            code, out = run_guard(tmp)
            self.assertEqual(code, 1, out)
            self.assertIn('duplicate match_key', out)

    def test_the_clean_case_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'match_center.json', {'matches': [CENTRE]})
            write(tmp, 'match_stats.json', {'matches': [stat_row(APP_KEY)], 'orphans': [],
                                            'key_map': {'d|10:00|a|b': APP_KEY}})
            code, out = run_guard(tmp)
            self.assertEqual(code, 0, out)
            self.assertIn('OK', out)
            self.assertIn('on the app key 1', out)


class StatsGuardFenceRecord(unittest.TestCase):
    """A row the centre no longer carries is either fenced or unexplained, and only one of them is an allowance.

    The competition fence took rows out of match_center.json, and data/scope_dropped.json names every one of them.
    Counting those against a recorded number is honest only if the record is what decides: a row with no centre row
    and no scope_dropped record is a row the centre should carry, and it must fail at any size rather than hide
    inside the same number.
    """

    def test_a_row_the_fence_dropped_is_reported_as_fenced(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'match_center.json', {'matches': [CENTRE]})
            gone = stat_row('d|12:00|x|y', kickoff='2026-12-07T12:00:00Z', home='ج', away='د')
            write(tmp, 'match_stats.json', {'matches': [stat_row(APP_KEY), gone], 'orphans': []})
            os.makedirs(os.path.join(tmp, 'data'))
            write(tmp, os.path.join('data', 'scope_dropped.json'), {'rows': [{'match_key': gone['match_key']}]})
            code, out = run_guard(tmp)
            self.assertIn('no_centre: 1 row(s) - 1 outside the competition fence', out)
            self.assertIn('0 unexplained', out)
            self.assertNotIn('no scope_dropped record', out)

    def test_a_row_with_no_fence_record_fails_on_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'match_center.json', {'matches': [CENTRE]})
            write(tmp, 'match_stats.json', {'matches': [stat_row(APP_KEY),
                                                       stat_row('d|12:00|x|y', kickoff='2026-12-07T12:00:00Z',
                                                                home='ج', away='د')], 'orphans': []})
            os.makedirs(os.path.join(tmp, 'data'))
            write(tmp, os.path.join('data', 'scope_dropped.json'), {'rows': []})
            code, out = run_guard(tmp)
            self.assertEqual(code, 1, out)
            self.assertIn('1 unexplained', out)
            self.assertIn('no scope_dropped record either', out)


if __name__ == '__main__':
    unittest.main()
