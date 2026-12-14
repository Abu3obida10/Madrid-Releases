"""The combined-table builder's registry vocabulary is checked on every build, from any directory.

Owner 2026-12-07 (parent): the builder read the registry status `broadcaster_confirmed` as single_source, which took
seven verified frequencies out of its coverage count and made a byte-identical dataset look like it had regressed.
The builder now keeps its render condition in one constant (FREQ_OK), names an unknown status as
`unrecognised_line_status` instead of moving a count, and carries twelve assertions of that in `--self-test`.

This runs those twelve as part of the suite, and it runs them from a temporary directory that holds none of the
build's five inputs: the self-test used to sit after the input loads, so it could only run from the repo root. A
test that needs the repo root would not have caught that.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "combined_table_build.py")


def run_self_test(cwd):
    return subprocess.run([sys.executable, SCRIPT, "--self-test"], cwd=cwd,
                          capture_output=True, text=True)


class SelfTest(unittest.TestCase):

    def test_the_twelve_assertions_pass(self):
        p = run_self_test(tempfile.mkdtemp())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(len([l for l in lines if l.startswith("PASS")]), 12, p.stdout)
        self.assertFalse([l for l in lines if l.startswith("FAIL")], p.stdout)
        self.assertIn("0 failed", p.stdout)

    def test_a_broadcaster_confirmed_line_renders_as_verified(self):
        # the exact regression: a line the broadcaster published itself is stronger evidence, not a demotion
        p = run_self_test(tempfile.mkdtemp())
        self.assertIn("broadcaster_confirmed renders as verified", p.stdout)
        self.assertNotIn("FAIL  broadcaster_confirmed", p.stdout)

    def test_an_unknown_status_is_named_rather_than_folded_into_a_count(self):
        p = run_self_test(tempfile.mkdtemp())
        self.assertIn("an unknown status surfaces by name", p.stdout)
        self.assertIn("unrecognised_line_status", p.stdout)

    def test_the_self_test_runs_without_the_build_inputs_and_writes_nothing(self):
        cwd = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cwd, ignore_errors=True)
        p = run_self_test(cwd)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(os.listdir(cwd), [], "the self-test wrote into the directory it ran in")
