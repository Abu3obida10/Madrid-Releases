"""2026-12-15 (parent 22:09 Cairo). Run #83 of refresh-match-scorers (created 18:30:06Z) failed in step 3 and its
`if: always()` step 4 reported SUCCESS - and health/match_scorers_status.json was still absent from main afterwards:
404 on raw.githubusercontent.com, `unknown_file` on both worker routes.

Cause: the step compared with `git diff --quiet -- health/match_scorers_status.json` BEFORE staging the file. `git diff`
compares tracked content only, so on the first run that ever wrote the record the file was untracked, the check said
"unchanged", and the step exited 0 without committing. The record has never been written by any run.

This test holds the premise (an untracked file is invisible to `git diff --quiet`) and the fix (staging first makes the
index comparison see it), then checks the workflow file itself carries the fixed shape.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

WORKFLOW = os.path.join(os.path.dirname(__file__), '..', '.github', 'workflows', 'refresh-match-scorers.yml')


def git(repo, *args):
    return subprocess.run(['git'] + list(args), cwd=repo, capture_output=True, text=True)


class AnUntrackedRecordIsNotAnUnchangedRecord(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        git(self.repo, 'init', '-q', '.')
        git(self.repo, 'config', 'user.email', 'a@b')
        git(self.repo, 'config', 'user.name', 'a')
        with open(os.path.join(self.repo, 'README'), 'w') as fh:
            fh.write('x\n')
        git(self.repo, 'add', 'README')
        git(self.repo, 'commit', '-qm', 'base')
        os.makedirs(os.path.join(self.repo, 'health'), exist_ok=True)
        self.record = os.path.join(self.repo, 'health', 'match_scorers_status.json')
        with open(self.record, 'w') as fh:
            fh.write('{"ok": false}\n')

    def test_git_diff_quiet_does_not_see_an_untracked_file(self):
        r = git(self.repo, 'diff', '--quiet', '--', 'health/match_scorers_status.json')
        self.assertEqual(0, r.returncode,
                         'git diff --quiet reports "no change" for a file git has never tracked - this is the bug')

    def test_staging_first_makes_the_change_visible(self):
        git(self.repo, 'add', '--', 'health/match_scorers_status.json')
        r = git(self.repo, 'diff', '--cached', '--quiet', '--', 'health/match_scorers_status.json')
        self.assertEqual(1, r.returncode,
                         'after staging, the index comparison sees the new record and the step goes on to commit')

    def test_the_workflow_stages_before_it_compares(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            text = fh.read()
        stage = text.find('git add -- health/match_scorers_status.json\n          if git diff --cached --quiet')
        self.assertNotEqual(-1, stage, 'the workflow stages the record and then compares the index')
        self.assertNotIn('if git diff --quiet -- health/match_scorers_status.json;', text,
                         'the comparison that could never see a new file is gone')


if __name__ == '__main__':
    unittest.main()
