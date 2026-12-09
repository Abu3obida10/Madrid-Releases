"""The lane runs the repo's own files, and every module the driver imports is beside it.

Owner 2026-12-09 14:38 Cairo (parent): the lane ran `cd /tmp && python3 build_dataset.py`, and that copy was five
patches behind main (25,566 B against 27,475 B), so a day of numbers came from code that is not the code that ships.
Setting LINEUPS_REPO was not enough on its own: `run_cycle` still launched `build_dataset.py` by bare name with the
work directory as cwd, which is the stale copy.

Two things are pinned here. First, every step command names a file inside the repo, and the cycle runs in the lane
directory. Second, the lane directory holds every module `build_dataset` imports: without `lineup_names`, `listing_ttl`
and `lineup_carry` the repo driver dies on the first import, and with the repo's `scripts/lineup_names.py` winning
instead it dies later, on `sync_rows` - a different module that happens to share the name.
"""
import ast
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LANE = os.path.join(ROOT, 'scripts', 'lineups_lane')
sys.path.insert(0, LANE)

import run_cycle  # noqa: E402


class EveryStepIsARepoFile(unittest.TestCase):

    def test_no_step_runs_a_bare_filename(self):
        for name, cmd, _ in run_cycle.steps(repo=ROOT):
            self.assertTrue(os.path.isabs(cmd[-1]), '%s runs a bare %r' % (name, cmd[-1]))
            self.assertTrue(cmd[-1].startswith(ROOT + os.sep), '%s runs outside the repo: %s' % (name, cmd[-1]))
            self.assertTrue(os.path.exists(cmd[-1]), '%s names a file that is not there: %s' % (name, cmd[-1]))

    def test_the_cycle_runs_in_the_lane_directory(self):
        # running a script puts its own directory first on sys.path; from the work directory a shared module name
        # (lineup_names) resolves to the stale copy, which is how the lane drifted in the first place
        #
        # Owner 2026-12-09 (parent): the default is no longer a bare `cwd or LANE`. A missing lane directory used to
        # make every step `failed` with `exit: None`, which reads as the step's own failure; the directory is now
        # checked first and the cycle stops with one error that names both paths. This pins both halves.
        import inspect
        src = inspect.getsource(run_cycle.run)
        self.assertIn('lane_dir()', src)
        self.assertIn('os.path.isdir', src)
        self.assertIn('LaneMissing', src)


class TheDriverHasItsModules(unittest.TestCase):

    def _driver_imports(self):
        tree = ast.parse(open(os.path.join(LANE, 'build_dataset.py'), encoding='utf-8').read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    names.add(a.name.split('.')[0])
        return names

    def test_every_module_the_driver_imports_is_in_the_lane(self):
        stdlib = set(sys.stdlib_module_names) if hasattr(sys, 'stdlib_module_names') else set()
        for mod in self._driver_imports():
            if mod in stdlib:
                continue
            here = os.path.join(LANE, mod + '.py')
            there = os.path.join(ROOT, 'scripts', mod + '.py')
            self.assertTrue(os.path.exists(here) or os.path.exists(there), 'no %s anywhere' % mod)
            if os.path.exists(there) and not os.path.exists(here):
                # a module only the repo's scripts directory has is fine; one the lane needs and the repo shadows
                # by name is not, and lineup_names is exactly that
                self.assertNotIn(mod, ('lineup_names', 'name_script', 'lineup_ids', 'listing_ttl', 'lineup_carry'),
                                 '%s resolves to the repo copy, not the lane\'s' % mod)

    def test_the_lane_lineup_names_is_the_one_with_sync_rows(self):
        src = open(os.path.join(LANE, 'lineup_names.py'), encoding='utf-8').read()
        self.assertIn('def sync_rows', src)

    def test_the_lane_modules_import_from_their_own_directory(self):
        env = dict(os.environ, PYTHONPATH='')
        for mod in ('lineup_names', 'name_script', 'lineup_ids', 'listing_ttl', 'lineup_carry', 'ss_overlay'):
            p = subprocess.run([sys.executable, '-c', 'import %s as m; print(m.__file__)' % mod],
                               cwd=LANE, capture_output=True, text=True, env=env)
            self.assertEqual(p.returncode, 0, '%s: %s' % (mod, p.stderr.strip()[-300:]))
            self.assertEqual(os.path.dirname(os.path.realpath(p.stdout.strip())), os.path.realpath(LANE),
                             '%s came from %s' % (mod, p.stdout.strip()))


if __name__ == '__main__':
    unittest.main()
