"""Every test file is where the suite reads it, and there is only one such place.

2026-12-15 (parent): ten test files sat in `scripts/tests/` and nothing ran them. `scripts/tests_for_paths.py` builds
its module list from `tests/`, and `scripts/run_tests.py` imports modules by dotted name, so a nested `scripts/tests/`
is not a package it can import at all - the files were green in nobody's run. One of them
(`test_a_seeded_row_publishes_no_score`) had been red since 2026-12-12, when the guard it tests stopped reading
`score_source_state`; nobody knew, because nothing ran it. A test that exists and never runs is worse than no test:
it hands out protection it does not provide.

The fix chosen here, and why it is this one: the ten moved into `tests/`, and this guard holds the one-home rule.
Expanding `tests_for_paths.py` to read both directories was the other option and it is not simpler - it needs a
package under `scripts/` before a dotted module name exists for those files, and it leaves two homes for one suite.
One home cannot drift.

`tools/tests/test_null_guards.py` is the one file that is deliberately not a suite test: its own header says it is a
durable record and that the runnable copy sits beside the pipeline scripts. It is named here with that reason rather
than excluded by a pattern, so a second archive has to be declared instead of discovered.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The one file that is not a suite test, and the reason. A path that is not here and sits in a second tests/ directory
# fails this test by name.
NOT_A_SUITE_TEST = {
    'tools/tests/test_null_guards.py':
        'durable record: the runnable copy is pipeline/test_null_guards.py, beside the scripts and inputs it needs',
}

SKIP_DIRS = {'.git', 'node_modules', '__pycache__', 'attic'}


def files_outside_the_suite():
    """Every test_*.py in a `tests/` directory that is not the repo's own tests/, as repo-relative paths."""
    found = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        if os.path.basename(base) != 'tests':
            continue
        rel_dir = os.path.relpath(base, ROOT).replace(os.sep, '/')
        if rel_dir == 'tests':
            continue
        for name in sorted(files):
            if name.startswith('test_') and name.endswith('.py'):
                found.append(rel_dir + '/' + name)
    return found


class OneHomeForTheSuite(unittest.TestCase):
    def test_no_test_file_sits_in_a_second_tests_directory(self):
        orphans = [p for p in files_outside_the_suite() if p not in NOT_A_SUITE_TEST]
        self.assertEqual(orphans, [],
                         'these test files are in a tests/ directory the suite never reads, so they run in nobody\'s '
                         'run: %s' % orphans)

    def test_a_declared_exemption_still_exists_and_says_why(self):
        # a declaration that outlives its file is a hole nobody is watching
        for path, why in NOT_A_SUITE_TEST.items():
            self.assertTrue(os.path.exists(os.path.join(ROOT, path)),
                            '%s is declared as an exemption and does not exist' % path)
            self.assertTrue(why.strip(), '%s is exempted with no reason written down' % path)

    def test_the_suite_reads_the_top_of_its_own_directory(self):
        # run_tests.py imports `tests.<module>`, so a file in a subdirectory of tests/ is as unrun as one in
        # scripts/tests/ - the same defect one level down
        nested = []
        for base, dirs, files in os.walk(os.path.join(ROOT, 'tests')):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            if base == os.path.join(ROOT, 'tests'):
                continue
            for name in sorted(files):
                if name.startswith('test_') and name.endswith('.py'):
                    nested.append(os.path.relpath(os.path.join(base, name), ROOT).replace(os.sep, '/'))
        self.assertEqual(nested, [], 'test files under a subdirectory of tests/ are not imported by the suite: %s'
                         % nested)


if __name__ == '__main__':
    unittest.main()
