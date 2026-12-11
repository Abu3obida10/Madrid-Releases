#!/usr/bin/env python3
"""The suite in groups: it must never report a number it did not measure.

`scripts/run_full_suite.py` exists because the operator that has to gate a push can have a per-command
budget shorter than the suite. That makes it the one script in this repo whose failure mode is silence: a
partial cache that exits 0, or a cache that survives a changed tree, would put a green in front of a push
that never ran the suite - the same defect as a step that cannot fail.

So these tests hold three promises against a real git repository with a stub runner, not against the
functions: a cache that is not complete exits 2, a complete run prints the aggregate and exits 0, and a
changed tree is a different key so nothing carries over.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "run_full_suite.py")

STUB_RUNNER = '''#!/usr/bin/env python3
import sys, time
time.sleep(0.2)
print('tests: %d passed, 0 failed, 0 errors' % (3 * len(sys.argv[1:])))
print('known: 0, new: 0, stale: 0')
'''


class TheWholeSuiteIsMeasuredInGroups(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="full-suite-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        os.makedirs(os.path.join(self.dir, "scripts"))
        os.makedirs(os.path.join(self.dir, "tests"))
        shutil.copy(SCRIPT, os.path.join(self.dir, "scripts", "run_full_suite.py"))
        with open(os.path.join(self.dir, "scripts", "run_tests.py"), "w") as fh:
            fh.write(STUB_RUNNER)
        for name in ("test_alpha.py", "test_beta.py"):
            with open(os.path.join(self.dir, "tests", name), "w") as fh:
                fh.write("import unittest\n")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "base")

    def git(self, *args):
        subprocess.run(["git"] + list(args), cwd=self.dir, check=True, capture_output=True)

    def suite(self, *args):
        return subprocess.run([sys.executable, os.path.join("scripts", "run_full_suite.py")] + list(args),
                              cwd=self.dir, capture_output=True, text=True)

    def test_a_partial_cache_exits_2_and_never_0(self):
        first = self.suite("--budget", "0")
        self.assertEqual(first.returncode, 2, first.stdout + first.stderr)
        self.assertIn("STATE: incomplete", first.stdout)
        self.assertNotIn("tests:", first.stdout, "a partial run printed a total it did not measure")

    def test_a_complete_run_prints_the_aggregate_and_exits_0(self):
        self.suite("--budget", "0")
        second = self.suite("--budget", "60")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("STATE: complete", second.stdout)
        # two groups, three tests each, from the stub runner: the aggregate is the sum, not one group's number
        self.assertIn("tests: 6 passed, 0 skipped, 0 failed, 0 errors", second.stdout)

    def test_a_changed_tree_is_a_different_key(self):
        first = self.suite("--status")
        key_before = first.stdout.split()[1]
        with open(os.path.join(self.dir, "tests", "test_alpha.py"), "a") as fh:
            fh.write("# a change\n")
        second = self.suite("--status")
        self.assertNotIn(key_before, second.stdout, "a changed tree kept the old cache")
        self.assertIn("not run yet", second.stdout)


if __name__ == "__main__":
    unittest.main()
