"""A step that fails says so, and only the steps that needed it say they were blocked.

Owner 2026-12-09 (parent): the cycle was `a && b && c`. When `build_shards` died at 09:57 the next two steps never
ran and the log looked like a quiet cycle - the failure that reads as success. These pin the replacement: one record
per step, `failed` named, dependants `blocked_by` it, and an empty `failed` list as the only clean signal.
"""
import os
import shutil
import sys
import tempfile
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
    """The default cwd is the lane's own directory in the repo, so the tests make one and point REPO at it.

    Owner 2026-12-09 (parent): a test that passes some other cwd tests something other than what runs. The temp tree
    here has `scripts/lineups_lane`, which is exactly what the default resolves to.
    """

    def setUp(self):
        self._tree = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self._tree, ignore_errors=True)
        os.makedirs(os.path.join(self._tree, 'scripts', 'lineups_lane'))
        self._repo = run_cycle.REPO
        run_cycle.REPO = self._tree

    def tearDown(self):
        run_cycle.REPO = self._repo
        shutil.rmtree(self._tree, ignore_errors=True)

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

    def test_the_export_step_is_the_repo_producer(self):
        # The lane's own /tmp copy went stale and called a deleted builder. The cycle runs the repo's, so a fix on
        # main reaches the lane without anyone remembering to copy it.
        #
        # Owner 2026-12-09 13:45 Cairo (parent): this test used to pin `build_shards` as a cycle step as well. It
        # writes `lineups_index.json` and the `lineups/` files inside the work tree, which the lane resets every cycle
        # and never publishes, so the step produced no served change - and pinning it kept a step that reaches nobody
        # inside the cycle. What is pinned now is its absence: if it comes back as a step, this fails.
        cmds = {name: cmd for name, cmd, _ in run_cycle.steps(repo='/repo')}
        self.assertEqual(cmds['export'][-1], os.path.join('/repo', 'scripts', 'export_lineups.py'))
        self.assertNotIn('build_shards', cmds)

    def test_the_export_step_exists_in_this_tree(self):
        for name, cmd, _ in run_cycle.steps(repo=ROOT):
            if name == 'export':
                self.assertTrue(os.path.exists(cmd[-1]), cmd[-1])

    def test_the_cycle_is_the_dataset_and_what_reads_it(self):
        self.assertEqual([name for name, _, _ in run_cycle.steps()],
                         ['build_dataset', 'diffrun', 'source_first_seen', 'export'])


class ALaneDirectoryThatIsNotThere(unittest.TestCase):
    """A wrong LINEUPS_REPO is one error that names both paths, before any step runs."""

    def test_a_missing_lane_directory_stops_the_cycle_before_the_first_step(self):
        marker_dir = tempfile.mkdtemp()
        bad_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, marker_dir, True)
        self.addCleanup(shutil.rmtree, bad_dir, True)
        marker = os.path.join(marker_dir, 'ran')
        saved = run_cycle.REPO
        bad = os.path.join(bad_dir, 'not-a-repo')
        run_cycle.REPO = bad
        try:
            with self.assertRaises(run_cycle.LaneMissing) as caught:
                run_cycle.run([('touch', [PY, '-c', 'open(%r, "w").write("ran")' % marker])])
        finally:
            run_cycle.REPO = saved
        self.assertFalse(os.path.exists(marker), 'no step may run when the lane directory is missing')
        said = str(caught.exception)
        self.assertIn(os.path.join(bad, 'scripts', 'lineups_lane'), said)
        self.assertIn(bad, said)


if __name__ == '__main__':
    unittest.main()
