"""The commit-and-push step of refresh-match-details, run against a remote that keeps moving.

Owner 2026-12-07 (parent): four runs in a row lost the push race between 08:18Z and 12:35Z, and this lane had no
retry at all, so today's lineup shard went three hours stale while the first fixture had already kicked off. The
step now keeps its built files and puts them back on the new base after a rejection. This runs the workflow's own
step against a bare remote another lane pushes to: it must publish, and it must not go back to re-reading the
sources inside the loop, which is what makes a lost race cost a whole cycle.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-match-details.yml')
STEP = 'Read filgoal pages, rebuild the deep dataset, commit'
BUILT = ('data/filgoal_match_pages.json', 'match_details', 'lineups_index.json', 'match_h2h.json')
# build_match_h2h.py is stubbed for the same reason as the rest: the step runs it, so the fixture has to exist for the
# step to reach the push loop this test is about. Added with details patch 6, which put the h2h
# builder inside the cycle; the test still asserts the push loop and the rebuild set, and nothing here loosens a check.
STUBS = ('fetch_filgoal_pages.py', 'build_match_details_feed.py', 'index_lineups_window.py',
         'assert_fresh.py', 'resolve_365_fixtures.py', 'build_match_h2h.py', 'build_match_h2h_ar.py',
         'resolve_fotmob_ids.py', 'record_resolver_run.py',
         # the step drops stamp-only files before it pushes, so the harness has to carry the tool it calls: a step
         # that names a script the work tree does not have stops there, and this test would never reach the push
         # loop it is about.
         'stamp_only_files.py',
         # 2026-12-11: two steps went into this cycle tonight and both name a script the fixture did not carry, so the
         # step stopped before the push loop this test is about. feed_freshness_guard.py is a stub like the rest;
         # build_team_results_365.py is stubbed but must write its file, because the step stages
         # data/team_results_365.json and `git add` on a path that does not exist ends the step.
         'feed_freshness_guard.py', 'build_team_results_365.py',
         # 2026-12-13 (parent 04:26): the coach-name pass went into this step on 2026-12-12 (parent 01:13) and the
         # fixture was never told, so the step stopped on a script the work tree did not have and this test never
         # reached the push loop it is about. A stub is right here for the same reason as the rest: its own behaviour
         # is proved in tests/test_coach_names_from_blocks.py, and it writes into match_details/, which the fixture
         # already has.
         'coach_names_from_blocks.py',
         # 2026-12-14 (parent 14:08 Cairo): the duplicate-details pass went into this step on 2026-12-13 (line 210 of
         # the workflow) and the fixture was never told - the step stopped on 'can't open file
         # scripts/resolve_duplicate_details.py' and this test never reached the push loop it is about. Measured on a
         # clean origin/main worktree at 7ce6f453f8: the same failure, so it was already red before this change. A
         # stub like the rest; its own behaviour is proved in tests/test_resolve_duplicate_details.py.
         'resolve_duplicate_details.py',
         # the same drift, measured in the same run: two more scripts this step calls and the fixture never carried
         'rekey_orphan_match_details.py', 'materialise_goal_player_ids.py')
# build_match_h2h_ar.py is stubbed for the same reason: the Arabic competition pass now runs in this step (patch 0053),
# so the fixture has to carry it or the step stops before the push loop this test is about. Its own behaviour is proved
# in tests/test_build_match_h2h_ar_league.py.
# the reads that cost a cycle, and the rebuilds that are cheap and must happen on the new base
READS = ('fetch_filgoal_pages.py', 'build_match_details_feed.py')
REBUILDS = ('index_lineups_window.py',)

if HERE not in sys.path:
    sys.path.insert(0, HERE)
from workflow_steps import step_script as read_step  # noqa: E402


def step_script():
    return read_step(WORKFLOW, STEP)


def git(cwd, *args):
    return subprocess.run(('git',) + args, cwd=cwd, capture_output=True, text=True, check=False)


class DetailsPushLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='details-loop-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.origin = os.path.join(self.tmp, 'origin.git')
        self.work = os.path.join(self.tmp, 'work')
        self.racer = os.path.join(self.tmp, 'racer')
        subprocess.run(['git', 'init', '-q', '--bare', self.origin], check=True)
        for repo in (self.work, self.racer):
            subprocess.run(['git', 'clone', '-q', self.origin, repo], check=True, capture_output=True)
        for repo in (self.work, self.racer):
            git(repo, 'config', 'user.name', 'bot')
            git(repo, 'config', 'user.email', 'bot@example.invalid')
        os.makedirs(os.path.join(self.work, 'scripts'))
        os.makedirs(os.path.join(self.work, 'data'))
        os.makedirs(os.path.join(self.work, 'match_details'))
        noop = 'import sys\nsys.exit(0)\n'
        for name in STUBS:
            with open(os.path.join(self.work, 'scripts', name), 'w', encoding='utf-8') as fh:
                fh.write(noop)
        # details patch 6 runs build_match_h2h.py inside this step and the step carries
        # match_h2h.json through the reset, so the stub has to write that file for the step to reach the push loop this
        # test is about. The builder's own behaviour is proved in tests/test_build_match_h2h_backfill.py; nothing here
        # loosens a check - the file must still survive the race, which is why it is in BUILT.
        with open(os.path.join(self.work, 'scripts', 'build_match_h2h.py'), 'w', encoding='utf-8') as fh:
            fh.write('import json, os\n'
                     'p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "match_h2h.json")\n'
                     'json.dump({"rows": []}, open(p, "w"))\n')
        with open(os.path.join(self.work, 'scripts', 'build_team_results_365.py'), 'w', encoding='utf-8') as fh:
            fh.write('import json, os\n'
                     'p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "team_results_365.json")\n'
                     'json.dump({"rows": []}, open(p, "w"))\n')
        # assert_nothing_written_is_left_unstaged.py is carried as itself, not stubbed: it is the step's own answer to
        # "did this run leave a file it wrote out of the commit", and a stub would let the fixture publish with a file
        # left behind - the exact defect that step exists to catch.
        shutil.copy(os.path.join(ROOT, 'scripts', 'assert_nothing_written_is_left_unstaged.py'),
                    os.path.join(self.work, 'scripts'))
        with open(os.path.join(self.work, 'scripts', 'make_state.py'), 'w', encoding='utf-8') as fh:
            fh.write('import json, os, sys, time\n'
                     'p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state.json")\n'
                     'if "--check" in sys.argv:\n'
                     '    sys.exit(0 if os.path.exists(p) else 1)\n'
                     'time.sleep(0.3)\n'
                     'json.dump({"generated_at": "x"}, open(p, "w"))\n')
        with open(os.path.join(self.work, 'scripts', 'push_verify.py'), 'w', encoding='utf-8') as fh:
            fh.write(noop)
        # the step pushes through scripts/push.sh. The guard itself (suite, gate, receipt) is proved in
        # tests/test_push_script.py; this harness is about the retry loop, and the real guard would run the whole
        # suite inside a fixture repo that has no tests. So the fixture carries a guard that does the one thing the
        # loop depends on: run the command it was given, and fail when that fails.
        with open(os.path.join(self.work, 'scripts', 'push.sh'), 'w', encoding='utf-8') as fh:
            fh.write('#!/usr/bin/env bash\n'
                     'bash -c "$PUSH_CMD"\n')
        with open(os.path.join(self.work, 'data', 'filgoal_match_pages.json'), 'w', encoding='utf-8') as fh:
            fh.write('{"pages": []}\n')
        # the step now carries these two id files through the reset (KEEP) and stamps
        # fixture_365_ids.json before and after the build. They are stubs here like every other file this harness
        # does not want to run; the freshness guard's own behaviour is proved in tests/test_assert_fresh.py.
        # the id resolver now writes data/fotmob_id_fixes.json and the step carries it
        # through the reset, so the fixture carries it too - a stub like the rest, since this harness is about the
        # push loop and the resolver's own behaviour is proved in tests/test_resolve_fotmob_ids_attempts.py.
        for name in ('fotmob_match_ids.json', 'fixture_365_ids.json', 'fotmob_id_fixes.json', 'resolver_last_run.json'):
            with open(os.path.join(self.work, 'data', name), 'w', encoding='utf-8') as fh:
                fh.write('{"generated_at": "2026-12-08T00:00:00Z"}\n')
        with open(os.path.join(self.work, 'match_details', 'm1.json'), 'w', encoding='utf-8') as fh:
            fh.write('{"built": "match_details"}\n')
        with open(os.path.join(self.work, 'lineups_index.json'), 'w', encoding='utf-8') as fh:
            fh.write('{"built": "lineups_index"}\n')
        with open(os.path.join(self.work, 'unrelated.json'), 'w', encoding='utf-8') as fh:
            fh.write('{}\n')
        git(self.work, 'add', '-A')
        git(self.work, 'commit', '-qm', 'base')
        git(self.work, 'push', '-q', 'origin', 'HEAD:main')
        git(self.racer, 'pull', '-q', 'origin', 'main')

    def tearDown(self):
        subprocess.run(['pkill', '-f', os.path.join(self.tmp, 'racer')], capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def racer_commits(self, count, gap=0.2):
        cmd = ('i=0; while [ "$i" -lt %d ]; do i=$((i+1)); '
               'git pull -q --rebase origin main >/dev/null 2>&1 || true; '
               'echo "{\\"race\\": $i}" > race-$i.json && git add -A && git commit -qm "race $i" && '
               'git push -q origin HEAD:main || true; sleep %s; done' % (count, gap))
        return subprocess.Popen(['bash', '-c', cmd], cwd=self.racer,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_the_step_publishes_through_a_remote_that_keeps_moving(self):
        racer = self.racer_commits(12)
        try:
            run = subprocess.run(['bash', '-c', step_script()], cwd=self.work, capture_output=True, text=True,
                                 timeout=180)
        finally:
            racer.wait(timeout=30)
        self.assertEqual(run.returncode, 0, 'the step gave up instead of publishing:\n%s\n%s'
                         % (run.stdout[-3000:], run.stderr[-3000:]))
        check = os.path.join(self.tmp, 'check')
        subprocess.run(['git', 'clone', '-q', '-b', 'main', self.origin, check], check=True, capture_output=True)
        for name in BUILT:
            path = os.path.join(check, name)
            self.assertTrue(os.path.exists(path), '%s did not survive the race' % name)
        self.assertTrue([f for f in os.listdir(check) if f.startswith('race-')],
                        'the test proved nothing: the racer never landed a commit')

    def test_the_loop_does_not_read_the_sources_again(self):
        body = step_script()
        loop = body[body.index('for i in'):]
        # the loop must not go back to the sources - that read is the slow part, and
        # rebuilding it inside the loop is the whole cycle this fix exists to save. It must rebuild the index and
        # the day shards: 9ebb6930 put those inside the loop on purpose, because lineups_index.json must not be
        # restored from an older base, which would replace the publisher's entries, its aggregate fields and its
        # checked_at values. This test asserted the opposite until the loop changed under it.
        for name in READS:
            self.assertNotIn(name, loop, 'the loop re-reads the sources: %s is the slow part, and rebuilding it '
                                         'inside the loop is the whole cycle this fix exists to save' % name)
        for name in REBUILDS:
            self.assertIn(name, loop, 'the loop must rebuild %s on the new base: it is cheap, and restoring a copy '
                                      'built from an older base would replace the publisher entries' % name)
        self.assertIn('git reset', loop, 'the loop must move onto the new base, not merge into it')
        self.assertIn('cp -r /tmp/keep', loop, 'the loop must put the built files back on the new base')


if __name__ == '__main__':
    unittest.main()


class TheLaneCanFinishAStateJsonConflict(unittest.TestCase):
    """The lane's push runs on the branch of push.sh that resolves a state.json-only conflict.

    2026-12-14 (parent 14:08 Cairo): run 344 (11:43Z) rebuilt the deep dataset and then went red on
    'CONFLICT (content): Merge conflict in state.json' / 'refusing to push: rebasing this commit onto origin/main
    failed'. push.sh finishes exactly that conflict on the copy this build wrote, but only when PUSH_NO_REBASE=1 is
    set - without it the script takes the abort-and-refuse branch. The behaviour of both branches is proved against a
    real remote in tests/test_push_script.py; this test pins the one thing that decides which branch this lane gets.
    """

    def test_the_push_sets_push_no_rebase(self):
        body = open(WORKFLOW, encoding='utf-8').read()
        line = [ln for ln in body.splitlines() if 'PUSH_CMD=' in ln and 'push.sh' in ln]
        self.assertTrue(line, 'the push line was not found in the workflow')
        self.assertIn('PUSH_NO_REBASE=1', line[0],
                      'without PUSH_NO_REBASE the state.json-only conflict is refused instead of resolved')
