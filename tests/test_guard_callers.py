"""A guard with no line in the guards lane fails, and an exception without a reason fails too.

Owner 2026-12-08 (parent): nine guards sat in scripts/ that nothing called. The lane runs them; this file is the
check that no tenth one can join them quietly, and that every exception is written where a reader can see it.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_callers as G  # noqa: E402


def tree(tmp, guard_files, run, skip):
    os.makedirs(os.path.join(tmp, 'scripts'))
    os.makedirs(os.path.join(tmp, '.github', 'workflows'))
    for name in guard_files:
        with open(os.path.join(tmp, 'scripts', name), 'w', encoding='utf-8') as fh:
            fh.write('# a guard\n')
    lane = ['name: guards', 'jobs:', '  guards:', '    env:', '      GUARDS: |']
    lane += ['        ' + s for s in run]
    lane += ['      SKIP: |']
    lane += ['        ' + s for s in skip]
    with open(os.path.join(tmp, '.github', 'workflows', 'guards.yml'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lane) + '\n')
    return tmp


class TheGuardOfTheLane(unittest.TestCase):

    def test_a_guard_with_no_line_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ['a_guard.py'], [], [])
            rows, findings = G.scan(tmp)
            self.assertEqual([r[1] for r in rows], ['NOTHING'])
            self.assertTrue(any('scripts/a_guard.py' in f for f in findings), findings)

    def test_a_written_exception_passes_and_keeps_its_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ['a_guard.py'], [], ['scripts/a_guard.py  # needs a file argument'])
            rows, findings = G.scan(tmp)
            self.assertEqual(findings, [])
            self.assertEqual(rows[0][1], 'SKIPPED')
            self.assertEqual(rows[0][2], 'needs a file argument')

    def test_an_exception_with_no_reason_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ['a_guard.py'], [], ['scripts/a_guard.py'])
            _, findings = G.scan(tmp)
            self.assertTrue(any('no reason' in f for f in findings), findings)

    def test_a_line_for_a_script_that_is_not_there_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, [], ['scripts/gone_guard.py'], ['scripts/also_gone.py  # reason'])
            _, findings = G.scan(tmp)
            self.assertTrue(any('gone_guard.py' in f and 'does not exist' in f for f in findings), findings)
            self.assertTrue(any('also_gone.py' in f and 'does not exist' in f for f in findings), findings)

    def test_a_guard_that_is_both_run_and_skipped_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ['a_guard.py'], ['scripts/a_guard.py'], ['scripts/a_guard.py  # both'])
            _, findings = G.scan(tmp)
            self.assertTrue(any('both run and skipped' in f for f in findings), findings)

    def test_an_argument_does_not_count_as_part_of_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree(tmp, ['publish_integrity.py'], ['scripts/publish_integrity.py --no-write'], [])
            rows, findings = G.scan(tmp)
            self.assertEqual(findings, [])
            self.assertEqual(rows[0][1], 'RUNS')

    def test_a_missing_lane_fails_instead_of_passing_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'scripts'))
            _, findings = G.scan(tmp)
            self.assertTrue(any('is missing' in f for f in findings), findings)

    def test_every_guard_in_this_repo_has_a_line_in_the_lane(self):
        _, findings = G.scan(ROOT)
        self.assertEqual(findings, [], 'a guard in scripts/ has no line in .github/workflows/guards.yml')


if __name__ == '__main__':
    unittest.main()
