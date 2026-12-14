"""The commit-and-push step of refresh-competition-tables, run against a remote that keeps moving.

Owner 2026-12-07: the run at 11:28:30Z lost three races in a row and published nothing, because the old loop
re-ran both builders on the new base after a rejection - about two minutes - and main moved again inside that
window. The fix keeps the built files and puts them back on the new base, so the window between fetch and push
is seconds. This test runs the workflow's own step against a bare remote that another lane pushes to during the
first attempts: the step must still publish, and it must not go back to rebuilding inside the loop.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-competition-tables.yml')
STEP = 'State, check, commit, push'
BUILT = ('competition_standings.json', 'competition_scorers.json', 'player_names_ar.json')

if HERE not in sys.path:
    sys.path.insert(0, HERE)
from workflow_steps import step_script as read_step  # noqa: E402


def step_script():
    return read_step(WORKFLOW, STEP)


def git(cwd, *args):
    return subprocess.run(('git',) + args, cwd=cwd, capture_output=True, text=True, check=False)


class CompetitionTablesPushLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='tables-loop-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.origin = os.path.join(self.tmp, 'origin.git')
        self.work = os.path.join(self.tmp, 'work')
        self.racer = os.path.join(self.tmp, 'racer')
        subprocess.run(['git', 'init', '-q', '--bare', self.origin], check=True)
        for repo in (self.work, self.racer):
            subprocess.run(['git', 'clone', '-q', self.origin, repo], check=True,
                           capture_output=True)
        git(self.work, 'config', 'user.name', 'bot')
        git(self.work, 'config', 'user.email', 'bot@example.invalid')
        git(self.racer, 'config', 'user.name', 'racer')
        git(self.racer, 'config', 'user.email', 'racer@example.invalid')
        os.makedirs(os.path.join(self.work, 'scripts'))
        # make_state writes the file it is asked to, --check succeeds; push_verify is a no-op here.
        with open(os.path.join(self.work, 'scripts', 'make_state.py'), 'w', encoding='utf-8') as fh:
            fh.write('import json, os, sys\n'
                     'p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state.json")\n'
                     'if "--check" in sys.argv:\n'
                     '    sys.exit(0 if os.path.exists(p) else 1)\n'
                     'import time; time.sleep(0.3)\n'
                     'json.dump({"generated_at": "x", "files": {"n": 1}}, open(p, "w"))\n')
        with open(os.path.join(self.work, 'scripts', 'push_verify.py'), 'w', encoding='utf-8') as fh:
            fh.write('import sys\nsys.exit(0)\n')
        # the step runs its own suite before pushing; this harness is about the retry loop, so the fixture carries a
        # suite that passes. Without the file the step died on 'can't open file scripts/run_tests.py' - a harness gap
        # that read as a publish failure.
        with open(os.path.join(self.work, 'scripts', 'run_tests.py'), 'w', encoding='utf-8') as fh:
            fh.write('import sys\nprint("fixture suite: ok")\nsys.exit(0)\n')
        # the step pushes through scripts/push.sh; the guard itself is proved in tests/test_push_script.py, and this
        # harness is about the loop, so the fixture carries a guard that runs the command it is given.
        with open(os.path.join(self.work, 'scripts', 'push.sh'), 'w', encoding='utf-8') as fh:
            fh.write('#!/usr/bin/env bash\n'
                     'bash -c "$PUSH_CMD"\n')
        for name in BUILT:
            with open(os.path.join(self.work, name), 'w', encoding='utf-8') as fh:
                fh.write('{"rows": [], "built": "%s"}\n' % name)
        with open(os.path.join(self.work, 'unrelated.json'), 'w', encoding='utf-8') as fh:
            fh.write('{}\n')
        git(self.work, 'add', '-A')
        git(self.work, 'commit', '-qm', 'base')
        git(self.work, 'push', '-q', 'origin', 'HEAD:main')
        git(self.racer, 'pull', '-q', 'origin', 'main')

    def tearDown(self):
        subprocess.run(['pkill', '-f', os.path.join(self.tmp, 'racer')], capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_cup(self):
        """The cup-panel step ran and produced its file, as it does when the source answers."""
        with open(os.path.join(self.work, 'cup_panels_rendered.json'), 'w', encoding='utf-8') as fh:
            fh.write('{"panels": [], "built": "cup_panels_rendered.json"}\n')

    def racer_commits(self, count, gap=0.2):
        """Another lane pushing to main while this step runs, as happened three times at 11:28-11:34Z."""
        cmd = ('i=0; while [ "$i" -lt %d ]; do i=$((i+1)); '
               'git pull -q --rebase origin main >/dev/null 2>&1 || true; '
               'echo "{\\"race\\": $i}" > race-$i.json && git add -A && git commit -qm "race $i" && '
               'git push -q origin HEAD:main || true; sleep %s; done' % (count, gap))
        return subprocess.Popen(['bash', '-c', cmd], cwd=self.racer,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_the_step_publishes_through_a_remote_that_keeps_moving(self):
        self.write_cup()
        racer = self.racer_commits(12)
        try:
            run = subprocess.run(['bash', '-c', step_script()], cwd=self.work, capture_output=True, text=True,
                                 timeout=180)
        finally:
            racer.wait(timeout=30)
        self.assertEqual(run.returncode, 0, 'the step gave up instead of publishing:\n%s\n%s'
                         % (run.stdout[-3000:], run.stderr[-3000:]))
        # the published tree is the remote tip, and it carries this lane's built files on top of the racer's commits
        subprocess.run(['git', 'clone', '-q', '-b', 'main', self.origin, os.path.join(self.tmp, 'check')],
                       check=True, capture_output=True)
        check = os.path.join(self.tmp, 'check')
        for name in BUILT + ('cup_panels_rendered.json',):
            body = open(os.path.join(check, name), encoding='utf-8').read()
            self.assertIn('"built": "%s"' % name, body, '%s did not survive the race' % name)
        races = [f for f in os.listdir(check) if f.startswith('race-')]
        self.assertTrue(races, 'the test proved nothing: the racer never landed a commit')

    def test_the_step_publishes_when_the_cup_panels_were_not_built(self):
        """The cup-panel step is allowed to fail, so its file may be missing. The tables must still publish, and the
        run must say the panels are missing instead of failing quietly."""
        run = subprocess.run(['bash', '-c', step_script()], cwd=self.work, capture_output=True, text=True,
                             timeout=180)
        self.assertEqual(run.returncode, 0, 'a missing cup-panel file took the tables down:\n%s\n%s'
                         % (run.stdout[-3000:], run.stderr[-3000:]))
        self.assertIn('cup_panels_rendered.json was not produced this run', run.stdout + run.stderr)
        subprocess.run(['git', 'clone', '-q', '-b', 'main', self.origin, os.path.join(self.tmp, 'check2')],
                       check=True, capture_output=True)
        check = os.path.join(self.tmp, 'check2')
        self.assertFalse(os.path.exists(os.path.join(check, 'cup_panels_rendered.json')),
                         'a file nobody built must not appear in the published tree')
        for name in BUILT:
            self.assertTrue(os.path.exists(os.path.join(check, name)), '%s was not published' % name)

    def test_the_loop_does_not_rebuild_the_files_it_is_racing_to_publish(self):
        body = step_script()
        loop = body[body.index('for i in'):]
        self.assertNotIn('build_competition_tables.py', loop,
                         'the loop re-runs the slow builders again: that is the 11:28Z failure, where the rebuild '
                         'took two minutes and main moved again inside it')
        self.assertNotIn('build_player_names_ar.py', loop)
        self.assertIn('git reset', loop, 'the loop must move onto the new base, not merge into it')
        self.assertIn('cp /tmp/built', loop, 'the loop must put the built files back on the new base')


if __name__ == '__main__':
    unittest.main()
