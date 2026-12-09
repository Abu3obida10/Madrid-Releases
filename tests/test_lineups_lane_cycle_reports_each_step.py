"""A step that fails says so, and only the steps that needed it say they were blocked.

Owner 2026-12-09 (parent): the cycle was `a && b && c`. When `build_shards` died at 09:57 the next two steps never
ran and the log looked like a quiet cycle - the failure that reads as success. These pin the replacement: one record
per step, `failed` named, dependants `blocked_by` it, and an empty `failed` list as the only clean signal.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'lineups_lane'))

import run_cycle  # noqa: E402

PY = sys.executable


def ok(name, needs=()):
    return (name, [PY, '-c', 'print("fine")'], needs)


def bad(name, needs=()):
    return (name, [PY, '-c', 'import sys; sys.stderr.write("boom\\n"); sys.exit(3)'], needs)


class ACycleSaysWhichStepFailed(unittest.TestCase):

    def test_a_clean_cycle_reports_no_failures(self):
        results = run_cycle.run([ok('a'), ok('b', ('a',))])
        self.assertEqual([r['status'] for r in results], ['ok', 'ok'])
        self.assertEqual(run_cycle.summary(results)['failed'], [])

    def test_a_failed_step_is_named_with_its_exit_code_and_error(self):
        results = run_cycle.run([ok('a'), bad('b')])
        self.assertEqual(results[1]['status'], 'failed')
        self.assertEqual(results[1]['exit'], 3)
        self.assertIn('boom', ' '.join(results[1]['tail']))
        self.assertEqual(run_cycle.summary(results)['failed'], ['b'])

    def test_only_the_steps_that_needed_it_are_blocked(self):
        results = run_cycle.run([bad('a'), ok('b', ('a',)), ok('c')])
        self.assertEqual([r['status'] for r in results], ['failed', 'blocked', 'ok'])
        self.assertEqual(results[1]['blocked_by'], 'a')
        s = run_cycle.summary(results)
        self.assertEqual(s['failed'], ['a'])
        self.assertEqual(s['blocked'], ['b'])
        self.assertEqual(s['ok'], ['c'])

    def test_a_step_whose_command_does_not_exist_fails_instead_of_vanishing(self):
        results = run_cycle.run([('missing', [PY, '/nonexistent/step.py'])])
        self.assertEqual(results[0]['status'], 'failed')
        self.assertTrue(results[0]['tail'], 'a failure has to carry what it said')

    def test_the_repo_owns_the_shard_and_export_steps(self):
        # The lane's own /tmp copies of these two went stale and one of them called a deleted builder. The cycle now
        # runs the repo's, so a fix on main reaches the lane without anyone remembering to copy it.
        cmds = {name: cmd for name, cmd, _ in run_cycle.steps(repo='/repo')}
        self.assertEqual(cmds['build_shards'][-1], os.path.join('/repo', 'scripts', 'lineups_lane', 'build_shards.py'))
        self.assertEqual(cmds['export'][-1], os.path.join('/repo', 'scripts', 'export_lineups.py'))
        self.assertIn('build_shards', cmds)

    def test_the_two_repo_steps_exist_in_this_tree(self):
        for name, cmd, _ in run_cycle.steps(repo=ROOT):
            if name in ('build_shards', 'export'):
                self.assertTrue(os.path.exists(cmd[-1]), cmd[-1])


if __name__ == '__main__':
    unittest.main()
