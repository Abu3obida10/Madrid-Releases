#!/usr/bin/env python3
"""A lane that runs a writer which records an attempt stages the record, and the tree is clean afterwards.

2026-12-13: refresh-stats run 49143390017 died on `health/write_attempts/... was written by this run and is not
in the commit (untracked)` after the dataset had been rebuilt, so the fix in that commit never reached the file.
The guard was right - something was written and left behind - so the guard is untouched and the staging line
names the directory instead.

The check that matters is not "the line exists": it is that a tree holding a written record is clean once the
lane's own `git add` has run.
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import write_attempt as W  # noqa: E402

WRITERS = ('build_match_stats.py', 'build_match_center.py', 'derive_match_satellite.py',
           'build_match_scorers.py', 'build_match_table.py', 'build_league_scorers.py',
           'build_competition_tables.py', 'build_player_names_ar.py', 'build_channels_frequencies.py',
           'add_crests_to_channels.py', 'live_job.py', 'stamp_build_refusal.py')


def _workflows():
    d = os.path.join(ROOT, '.github', 'workflows')
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith('.yml'))


class ALaneStagesTheRecordItWrites(unittest.TestCase):
    def test_every_lane_that_commits_and_runs_a_writer_stages_the_directory(self):
        missing = []
        for path in _workflows():
            src = open(path, encoding='utf-8').read()
            if not any(w in src for w in WRITERS):
                continue
            if 'git add' not in src:
                continue          # a lane that commits nothing cannot leave a staging gap
            if 'health/write_attempts' in src:
                continue
            if re.search(r'git add -A\b', src):
                continue          # stages the whole tree, so the record goes with it
            missing.append(os.path.basename(path))
        self.assertEqual(missing, [], 'a lane runs a writer but never stages its record: %r' % (missing,))

    def test_a_written_record_is_clean_once_staged(self):
        with tempfile.TemporaryDirectory() as root:
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
            # the directory is read once at import, so the module constant is what a caller can move
            old = W.ATTEMPT_DIR
            W.ATTEMPT_DIR = os.path.join(root, 'health', 'write_attempts')
            try:
                W.write_attempt({}, 417, False, before=417, path=os.path.join(root, 'match_stats.json'))
            finally:
                W.ATTEMPT_DIR = old
            dirty = subprocess.run(['git', 'status', '--porcelain'], cwd=root,
                                   capture_output=True, text=True).stdout
            self.assertTrue(dirty.strip(), 'the record must be visible to the guard before staging')
            subprocess.run(['git', 'add', 'health/write_attempts'], cwd=root, check=True)
            after = subprocess.run(['git', 'status', '--porcelain'], cwd=root,
                                   capture_output=True, text=True).stdout
            # staged additions are the point; anything still untracked or unstaged is what the guard refuses
            leftover = [l for l in after.splitlines() if l.strip() and not l.startswith('A ')]
            self.assertEqual(leftover, [], 'staging the directory must leave nothing unstaged or untracked')


if __name__ == '__main__':
    unittest.main()
