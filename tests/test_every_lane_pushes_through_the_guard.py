"""Every lane that publishes main calls the guard, and a lane that does not is named here.

Owner 2026-12-10 (parent): push.sh existed and zero workflows called it, so every lane walked around the only
place the suite runs before code reaches main. That is how a red test reached main twice in one day. The guard
having no caller is the defect; this test is the caller check, and it fails with the file and the line so the
next lane that adds a bare `git push` is visible instead of silent.
"""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')

# Branches that are not main: a push to one of these publishes nothing the guard protects.
NOT_MAIN = ('screens', 'satellite-refresh')


class EveryLanePushesThroughTheGuard(unittest.TestCase):
    def test_no_workflow_runs_git_push_without_push_sh(self):
        offenders = []
        for path in sorted(glob.glob(os.path.join(WORKFLOWS, '*.yml'))):
            with open(path, encoding='utf-8') as f:
                for n, line in enumerate(f, 1):
                    if not re.search(r'git push(\s|$)', line):
                        continue
                    if 'push.sh' in line:
                        continue
                    if any(branch in line for branch in NOT_MAIN):
                        continue
                    offenders.append('%s:%d: %s' % (os.path.basename(path), n, line.strip()))
        self.assertEqual(offenders, [], 'these lines push without the guard:\n' + '\n'.join(offenders))

    def test_the_guard_is_actually_reachable_from_a_workflow(self):
        """A test that only forbids bare pushes would pass if every lane stopped pushing at all."""
        calls = 0
        for path in sorted(glob.glob(os.path.join(WORKFLOWS, '*.yml'))):
            with open(path, encoding='utf-8') as f:
                calls += sum(1 for line in f if 'bash scripts/push.sh' in line)
        self.assertGreaterEqual(calls, 30, 'only %d workflow lines call the guard' % calls)


if __name__ == '__main__':
    unittest.main()
