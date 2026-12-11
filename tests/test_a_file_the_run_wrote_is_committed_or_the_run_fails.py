"""A file the run wrote is in the commit, or the run fails.

Pipeline parent 2026-12-11: `data/team_results_365.json` was written by the collector, read by the builder in the
same job, and never staged. So no cycle committed it, every cycle re-fetched 51 competition plus up to 256 club
requests, and a partial run could not be caught by comparing it with the last full copy because there was none.

The step under test does not read a list of paths. It asks git what the run changed, so the next file a lane starts
writing is caught the first time it is written instead of the first time someone notices the source is being hit
for nothing.
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import assert_nothing_written_is_left_unstaged as G  # noqa: E402


def git(repo, *args):
    return subprocess.run(['git', '-c', 'user.email=t@t', '-c', 'user.name=t'] + list(args),
                          cwd=repo, capture_output=True, text=True)


class AFileTheRunWroteIsCommittedOrTheRunFails(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = self._tmp.name
        git(self.repo, 'init', '-q')
        os.makedirs(os.path.join(self.repo, 'data'))
        with open(os.path.join(self.repo, '.gitignore'), 'w', encoding='utf-8') as fh:
            fh.write('.365_cache/\n')
        for rel in ('data/kept.json', 'README.md'):
            with open(os.path.join(self.repo, rel), 'w', encoding='utf-8') as fh:
                fh.write('{}\n')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-qm', 'base')

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, body='{"x": 1}\n'):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(body)

    def test_a_file_the_run_wrote_and_nobody_staged_fails_the_run_by_name(self):
        self.write('data/team_results_365.json')
        self.assertEqual(G.main(['--root', self.repo]), 1)
        self.assertIn('data/team_results_365.json',
                      [p for _, p in G.left_out(G.status_entries(self.repo))])

    def test_the_same_file_staged_passes(self):
        self.write('data/team_results_365.json')
        git(self.repo, 'add', 'data/team_results_365.json')
        self.assertEqual(G.main(['--root', self.repo]), 0)

    def test_a_change_after_staging_still_fails(self):
        self.write('data/kept.json', '{"x": 1}\n')
        git(self.repo, 'add', 'data/kept.json')
        self.write('data/kept.json', '{"x": 2}\n')
        self.assertEqual(G.main(['--root', self.repo]), 1)

    def test_a_working_file_the_lane_declares_is_allowed(self):
        self.write('pipeline/lineup_candidates.json')
        self.assertEqual(G.main(['--root', self.repo]), 1)
        self.assertEqual(G.main(['--root', self.repo, '--allow', 'pipeline/lineup_candidates.json']), 0)

    def test_an_ignored_cache_never_fails_the_run(self):
        self.write('.365_cache/game_1.json')
        self.assertEqual(G.main(['--root', self.repo]), 0)

    def test_a_clean_worktree_passes_and_says_so(self):
        self.assertEqual(G.main(['--root', self.repo]), 0)

    # --print-keep: the set a rejected push carries, which used to be a second hand-written list
    def keep(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(G.main(['--root', self.repo, '--print-keep']), 0)
        return [ln for ln in buf.getvalue().splitlines() if ln.strip()]

    def test_the_keep_set_is_what_the_run_wrote(self):
        self.write('data/team_results_365.json')
        self.write('match_details/a.json')
        self.assertEqual(self.keep(), ['data/team_results_365.json', 'match_details/a.json'])

    def test_the_keep_set_names_its_one_exception_with_a_reason(self):
        self.write('lineups_index.json')
        self.write('data/team_results_365.json')
        self.assertEqual(self.keep(), ['data/team_results_365.json'])
        self.assertIn('lineups_index.json', G.NOT_KEPT)
        self.assertIn('rebuilt on the new base', G.NOT_KEPT['lineups_index.json'])
        self.assertIn('checked_at', G.NOT_KEPT['lineups_index.json'])

    def test_a_staged_file_is_still_in_the_keep_set(self):
        # the defect this closes: a file could be staged and still be lost on the first rejected push
        self.write('data/team_results_365.json')
        git(self.repo, 'add', 'data/team_results_365.json')
        self.assertEqual(self.keep(), ['data/team_results_365.json'])

    def test_the_keep_set_of_a_run_that_wrote_nothing_is_empty(self):
        self.assertEqual(self.keep(), [])


if __name__ == '__main__':
    unittest.main()
