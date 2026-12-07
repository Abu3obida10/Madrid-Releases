"""Every fixture in the window gets an index entry, with the state that says what is true.

Owner 2026-12-07: 47 of the 68 matches in the next three days had no lineups_index entry, so the day shards
said not_indexed for two thirds of them. An entry is added for each fixture the app serves; an existing entry is
never overwritten, and a fixture with no published XI is indexed as unavailable rather than left out.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'index_lineups_window.py')


def run(script, *args):
    """The copy inside the temp tree, so the script's ROOT is that tree and not this repo."""
    return subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True)


class Window(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, 'scripts'))
        self.script = os.path.join(self.d, 'scripts', 'index_lineups_window.py')
        with open(SCRIPT, encoding='utf-8') as src, open(self.script, 'w', encoding='utf-8') as dst:
            dst.write(src.read())
        json.dump({'matches': [
            {'match_key': '2026-12-07|17:00|ys:1|ys:2'},
            {'match_key': '2026-12-07|19:00|ys:3|ys:4'},
            {'match_key': '2026-12-20|19:00|ys:5|ys:6'},
        ]}, open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 1},
                   'matches': {'2026-12-07|19:00|ys:3|ys:4': {'file': 'lineups/x.json', 'lineup_type': 'standard'}}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        json.dump({'fixtures': []}, open(os.path.join(self.d, 'expected_lineups.json'), 'w'))

    def test_a_window_fixture_with_no_entry_gets_one_and_nothing_else_changes(self):
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertEqual(idx['matches']['2026-12-07|17:00|ys:1|ys:2']['lineup_type'], 'unavailable')
        self.assertEqual(idx['matches']['2026-12-07|19:00|ys:3|ys:4']['lineup_type'], 'standard')   # untouched
        self.assertNotIn('2026-12-20|19:00|ys:5|ys:6', idx['matches'])                              # outside the window

    def test_a_fixture_with_a_predicted_xi_is_indexed_as_predicted(self):
        json.dump({'fixtures': [{'match_key': '2026-12-07|17:00|ys:1|ys:2',
                                 'home': {'starters': [{'name_ar': 'لاعب'}]}}]},
                  open(os.path.join(self.d, 'expected_lineups.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertEqual(idx['matches']['2026-12-07|17:00|ys:1|ys:2']['lineup_type'], 'predicted')

    def test_an_entry_follows_a_centre_key_that_moved(self):
        # the centre rekeyed 277 rows on 2026-12-07 and keeps the old key in legacy_keys: an entry under the old
        # key must move with the row, or the shard built from the new key loses a lineup the index already knew.
        json.dump({'matches': [{'match_key': '2026-12-07|19:00|ys:3|ys:4',
                                'legacy_keys': ['2026-12-07|19:00|old-slug|old-slug']}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 1},
                   'matches': {'2026-12-07|19:00|old-slug|old-slug':
                               {'file': 'lineups/x.json', 'lineup_type': 'standard'}}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))['matches']
        self.assertNotIn('2026-12-07|19:00|old-slug|old-slug', idx)
        self.assertEqual(idx['2026-12-07|19:00|ys:3|ys:4']['lineup_type'], 'standard')

    def test_dry_run_writes_nothing(self):
        before = open(os.path.join(self.d, 'lineups_index.json')).read()
        r = run(self.script, '--window', '1', '--today', '2026-12-07')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(os.path.join(self.d, 'lineups_index.json')).read(), before)


if __name__ == '__main__':
    unittest.main()
