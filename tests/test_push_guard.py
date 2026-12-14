"""The push guard exists because a rebase silently reverted two home_team_id fills on 2026-12-07: the working
tree was right, the commit was wrong, and a person caught it. These tests pin the case that failed."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import push_guard as pg


def centre(home=None, away=101904, key='2026-12-07|16:00|ys:101919|ys:101904', extra=None):
    row = {'match_key': key, 'home_team_id': home, 'away_team_id': away,
           'canon': '2026-12-07T16:00:00Z|ys:101919|ys:101904',
           'home_team_id_source': 'canon ys:101919', 'legacy_keys': ['2026-12-07|16:00|x6e8577|x7fc4af']}
    if extra:
        row.update(extra)
    return {'matches': [row]}


class ChangedTest(unittest.TestCase):
    def test_a_field_the_commit_set_is_recorded(self):
        c = pg.changed(centre(home=None), centre(home=101919))
        self.assertEqual(c['matches[2026-12-07|16:00|ys:101919|ys:101904].home_team_id'], 101919)

    def test_unchanged_fields_are_not_recorded(self):
        c = pg.changed(centre(home=101919), centre(home=101919))
        self.assertEqual(c, {})

    def test_a_field_the_commit_removed_is_recorded_as_absent(self):
        old = centre(home=101919, extra={'home_team_id_refused': 'left empty until the two agree'})
        new = centre(home=101919)
        c = pg.changed(old, new)
        self.assertEqual(list(c), ['matches[2026-12-07|16:00|ys:101919|ys:101904].home_team_id_refused'])
        self.assertEqual(c['matches[2026-12-07|16:00|ys:101919|ys:101904].home_team_id_refused'], pg.ABSENT)

    def test_a_moved_key_is_recorded_under_the_new_row_id(self):
        c = pg.changed(centre(key='2026-12-07|16:00|ys:101714|ys:101904'),
                       centre(key='2026-12-07|16:00|ys:101919|ys:101904'))
        self.assertIn('matches[2026-12-07|16:00|ys:101919|ys:101904].match_key', c)
        self.assertIn('matches[2026-12-07|16:00|ys:101714|ys:101904].match_key', c)


class LostTest(unittest.TestCase):
    def test_a_surviving_field_is_not_reported(self):
        snap = {'match_center.json': pg.changed(centre(home=None), centre(home=101919))}
        self.assertEqual(pg.lost(snap, {'match_center.json': centre(home=101919)}), [])

    def test_the_rebase_that_dropped_the_fill_is_reported(self):
        snap = {'match_center.json': pg.changed(centre(home=None), centre(home=101919))}
        bad = pg.lost(snap, {'match_center.json': centre(home=None)})
        self.assertEqual(len(bad), 1)
        name, path, want, got = bad[0]
        self.assertEqual(name, 'match_center.json')
        self.assertEqual(path, 'matches[2026-12-07|16:00|ys:101919|ys:101904].home_team_id')
        self.assertEqual((want, got), (101919, None))

    def test_a_row_that_lost_its_key_move_is_reported_for_every_field(self):
        snap = {'match_center.json': pg.changed(centre(key='2026-12-07|16:00|ys:101714|ys:101904'),
                                                centre(key='2026-12-07|16:00|ys:101919|ys:101904'))}
        bad = pg.lost(snap, {'match_center.json': centre(key='2026-12-07|16:00|ys:101714|ys:101904')})
        gone = [b for b in bad if b[3] == pg.ABSENT]        # every field under the key the commit moved to
        back = [b for b in bad if b[2] == pg.ABSENT]        # and the retired key is back on the row
        self.assertTrue(gone and back, bad)

    def test_a_removed_field_that_comes_back_is_reported(self):
        old = centre(home=101919, extra={'home_team_id_refused': 'left empty'})
        new = centre(home=101919)
        snap = {'match_center.json': pg.changed(old, new)}
        self.assertEqual(pg.lost(snap, {'match_center.json': new}), [])
        back = pg.lost(snap, {'match_center.json': old})
        self.assertEqual(len(back), 1)
        self.assertEqual(back[0][2], pg.ABSENT)

    def test_a_file_the_commit_touched_and_the_tree_lost_is_reported(self):
        snap = {'match_stats.json': pg.changed({'matches': [{'match_key': 'a'}]}, {'matches': [{'match_key': 'b'}]})}
        bad = pg.lost(snap, {'match_stats.json': None})
        self.assertTrue(bad)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.root)
        self.git = ['git', '-C', self.root, '-c', 'user.name=t', '-c', 'user.email=t@t']
        subprocess.run(self.git + ['init', '-q'], check=True)
        self.write(centre(home=None))
        subprocess.run(self.git + ['add', '-A'], check=True)
        subprocess.run(self.git + ['commit', '-qm', 'base'], check=True)
        self.write(centre(home=101919))
        subprocess.run(self.git + ['add', '-A'], check=True)
        subprocess.run(self.git + ['commit', '-qm', 'fill'], check=True)

    def write(self, doc):
        with open(os.path.join(self.root, 'match_center.json'), 'w', encoding='utf-8') as f:
            json.dump(doc, f)

    def run_guard(self, *args):
        cwd = os.getcwd()
        os.chdir(self.root)
        try:
            return pg.main(list(args))
        finally:
            os.chdir(cwd)

    def test_snapshot_then_verify_passes_when_the_tree_is_intact(self):
        self.assertEqual(self.run_guard('--snapshot', 'snap.json'), 0)
        self.assertEqual(self.run_guard('--verify', 'snap.json'), 0)

    def test_snapshot_then_verify_refuses_after_the_field_is_reverted(self):
        self.assertEqual(self.run_guard('--snapshot', 'snap.json'), 0)
        self.write(centre(home=None))          # what the rebase did: took the other side of the hunk
        self.assertEqual(self.run_guard('--verify', 'snap.json'), 1)

    def test_a_new_root_data_file_is_snapshotted_and_checked(self):
        with open(os.path.join(self.root, 'match_stats.json'), 'w', encoding='utf-8') as f:
            json.dump({'matches': [{'match_key': 'k', 'goals': 1}]}, f)
        subprocess.run(self.git + ['add', '-A'], check=True)
        subprocess.run(self.git + ['commit', '-qm', 'stats'], check=True)
        self.assertEqual(self.run_guard('--snapshot', 'snap.json'), 0)
        with open(os.path.join(self.root, 'match_stats.json'), 'w', encoding='utf-8') as f:
            json.dump({'matches': [{'match_key': 'k', 'goals': 0}]}, f)
        self.assertEqual(self.run_guard('--verify', 'snap.json'), 1)


if __name__ == '__main__':
    unittest.main()
