"""A row that finished may leave the file; a row that did not, or a block of them, still stops the push.

Owner 2026-12-15 (parent 19:48 Cairo): "the reference is the entry, not the last file written - a guard that compares
against its own previous output protects once and then passes the damage."

Measured on 2026-12-15: the mirror refused every ~3 minutes from n4133 to n4136 because three finished matches left
`match_live.json`'s window, and `match_scorers` refused at n81 and n82 over one fixture each. Neither was damage; both
were the lane doing its job, and both froze the screen.

The allowance is two conditions: the lost row's own copy in the base must say the fixture is finished, and the number
of such rows must be under the file's written ceiling. A row that is still in play is never allowed out, whatever the
count, and `match_satellite_verified.json` has no allowance at all - its lost row was a future fixture, which proves
nothing about leaving.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'guard_content_not_lost.py')


def git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True)


class AFinishedMatchMayLeave(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        git(self.tmp, 'init', '-q')
        git(self.tmp, 'config', 'user.email', 't@example.invalid')
        git(self.tmp, 'config', 'user.name', 't')
        os.makedirs(os.path.join(self.tmp, 'scripts'), exist_ok=True)
        shutil.copy(SCRIPT, os.path.join(self.tmp, 'scripts', 'guard_content_not_lost.py'))
        # 2026-12-17 (parent): the guard imports live_window at run time, and this fixture copied the guard alone
        # - so the copy failed with ModuleNotFoundError and five tests here measured a module that was never
        # there. The copy is the tree the guard runs in, or the test is measuring the fixture.
        shutil.copy(os.path.join(os.path.dirname(SCRIPT), 'live_window.py'),
                    os.path.join(self.tmp, 'scripts', 'live_window.py'))

    def commit(self, name, doc, message):
        with open(os.path.join(self.tmp, name), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', message)
        return git(self.tmp, 'rev-parse', 'HEAD').stdout.strip()

    def run_guard(self, base):
        return subprocess.run([sys.executable, os.path.join(self.tmp, 'scripts', 'guard_content_not_lost.py'),
                               '--base', base, '--no-record'], cwd=self.tmp, capture_output=True, text=True)

    @staticmethod
    def rows(*specs):
        out = []
        for key, status in specs:
            out.append({'match_key': key, 'status': status})
        return {'matches': out}

    def test_three_finished_matches_leaving_is_not_a_loss(self):
        base = self.commit('match_live.json', self.rows(
            ('k1', 'FT'), ('k2', 'FT'), ('k3', 'FT'), ('k4', 'LIVE')), 'base')
        self.commit('match_live.json', self.rows(('k4', 'LIVE')), 'mirror cycle')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        # 2026-12-17 (parent): the assertion pinned the sentence the guard used to print. What the test is for is
        # the VERDICT and the NUMBER: three finished rows left, and the guard called it not a loss.
        self.assertIn('3 row(s) left a file', out.stdout)
        self.assertIn('which is not a loss', out.stdout)
        self.assertIn('match_key=k1', out.stdout)

    def test_a_match_still_in_play_leaving_is_refused_even_beside_finished_ones(self):
        base = self.commit('match_live.json', self.rows(
            ('k1', 'FT'), ('k2', 'LIVE')), 'base')
        self.commit('match_live.json', self.rows(('k7', 'LIVE')), 'mirror cycle')
        out = self.run_guard(base)
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('match_key=k2', out.stdout)

    def test_a_block_of_finished_rows_leaving_is_not_a_loss(self):
        """Owner 2026-12-17 (parent): the ceiling was a sample, not a rule.

        The rule is the window: a row that left because its fixture is over is not a loss, however many of them there
        are, and a row that left while it was still a match is a loss, even one. This test used to assert a refusal at
        seven finished rows - a ceiling that turned a correct mirror cycle into a red run. What it holds now is that
        the seven leave and the guard says so with the number.
        """
        seven = [('k%d' % i, 'FT') for i in range(7)]
        base = self.commit('match_live.json', self.rows(*seven), 'base')
        self.commit('match_live.json', self.rows(('k9', 'LIVE')), 'mirror cycle')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn('7 row(s) left a file', out.stdout)
        self.assertIn('which is not a loss', out.stdout)

    def test_a_future_fixture_leaving_has_no_allowance(self):
        base = self.commit('match_satellite_verified.json',
                           self.rows(('2027-01-07|20:00|ys:10260|ys:10261', 'SCHEDULED'), ('k9', 'FT')), 'base')
        self.commit('match_satellite_verified.json', self.rows(('k9', 'FT')), 'scorers cycle')
        out = self.run_guard(base)
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('2027-01-07|20:00|ys:10260|ys:10261', out.stdout)

    def test_a_file_emptied_of_its_rows_is_every_row_lost(self):
        base = self.commit('match_live.json', self.rows(('k1', 'FT'), ('k2', 'FT')), 'base')
        self.commit('match_live.json', {'matches': []}, 'a build that produced nothing')
        out = self.run_guard(base)
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('missing_rows', out.stdout)

    def test_the_guard_holds_no_ceiling_at_all(self):
        """Owner 2026-12-17 (parent): no number at all.

        The ceiling was a number per file and it is gone: the guard asks who left, not how many. This test used to read
        the numbers out of ROW_LEFT_ALLOWANCE; it now holds the absence, so a ceiling cannot come back quietly.
        """
        sys.path.insert(0, os.path.join(self.tmp, 'scripts'))
        import guard_content_not_lost as G
        self.assertFalse(hasattr(G, 'ROW_LEFT_ALLOWANCE'),
                         'a per-file ceiling is back in the guard: the rule is the window and the name, not a number')
        self.assertIn('match_live.json', G.WINDOW_SCOPED)
        self.assertIn('match_scorers.json', G.WINDOW_SCOPED)


if __name__ == '__main__':
    unittest.main()
