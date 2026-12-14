"""A step that could not start still failed, with the number a shell would have given it.

Owner 2026-12-09 14:52 Cairo (parent): with a wrong LINEUPS_REPO every step was recorded `failed` with `exit: None`.
None reads like "no answer yet" rather than "this never ran", so a cycle could look soft while nothing in it had
executed. These pin the replacement: 127 for a step whose file is not there, 124 for a timeout, 126 for anything
else that stopped the launch, and `exit_none` as a list that has to stay empty.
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


class AFailureCarriesANumber(unittest.TestCase):
    """The default cwd is the lane's directory in the repo, so the tests make one and point REPO at it.

    Owner 2026-12-09 (parent): a missing lane directory is its own error (`LaneMissing`), and a missing step file is
    127. The temp tree here is a lane directory that exists, which is what keeps the two cases apart.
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

    def test_a_step_that_is_not_there_is_127_and_names_the_path(self):
        results = run_cycle.run([('gone', [PY, '/nonexistent/step.py'])])
        self.assertEqual(results[0]['status'], 'failed')
        self.assertEqual(results[0]['exit'], 127)
        self.assertIn('/nonexistent/step.py', ' '.join(results[0]['tail']))

    def test_a_working_directory_that_is_not_there_still_fails_with_a_number(self):
        results = run_cycle.run([('a', [PY, '-c', 'print(1)'])], cwd='/nonexistent/dir')
        self.assertEqual(results[0]['status'], 'failed')
        self.assertIsInstance(results[0]['exit'], int)

    def test_a_timeout_is_124(self):
        results = run_cycle.run([('slow', [PY, '-c', 'import time; time.sleep(5)'])], timeout=0.5)
        self.assertEqual(results[0]['status'], 'failed')
        self.assertEqual(results[0]['exit'], 124)

    def test_no_step_that_ran_ends_without_an_exit_code(self):
        results = run_cycle.run([('gone', [PY, '/nonexistent/step.py']),
                                 ('slow', [PY, '-c', 'import time; time.sleep(5)'])], timeout=0.5)
        self.assertEqual(run_cycle.summary(results)['exit_none'], [])
        for r in results:
            self.assertIsInstance(r['exit'], int, r)

    def test_a_repo_without_a_lane_directory_stops_the_cycle_before_any_step(self):
        # the shape of the real mistake: LINEUPS_REPO pointing somewhere with no lane in it. That is one error that
        # names both paths, before the first step - not four steps that each failed for their own reason.
        marker_dir, bad_dir = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, marker_dir, True)
        self.addCleanup(shutil.rmtree, bad_dir, True)
        marker = os.path.join(marker_dir, 'ran')
        saved, bad = run_cycle.REPO, os.path.join(bad_dir, 'no-repo-here')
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

    def test_a_lane_directory_that_is_there_but_a_step_file_that_is_not_is_127(self):
        # the two cases the owner separated: the directory is the cycle's own, the file is the step's
        results = run_cycle.run([('gone', [PY, os.path.join(run_cycle.REPO, 'scripts', 'lineups_lane', 'gone.py')])])
        self.assertEqual(results[0]['status'], 'failed')
        self.assertEqual(results[0]['exit'], 127)
        self.assertIn('gone.py', ' '.join(results[0]['tail']))


if __name__ == '__main__':
    unittest.main()
