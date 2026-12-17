"""The score audit runs after the centre is built and before it is committed, and its failure is not swallowed."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')


class AuditGatesThePush(unittest.TestCase):
    def setUp(self):
        self.text = open(PATH, encoding='utf-8').read()

    def test_it_runs_between_the_build_and_the_commit(self):
        """The audit sits after the build and before the commit that publishes.

        2026-12-17 (parent 16:41 EET): this searched the file for the first `git commit -qm "centre:` anywhere, and
        the first one is the re-commit inside the rebase recovery, hundreds of lines above the build. So the test
        compared the audit against a commit that runs before the build exists and failed on a lane whose order is
        right. The commit that matters is the first one AFTER the audit, so that is the one it reads."""
        t = self.text
        build = t.index('python3 scripts/build_match_center.py')
        audit = t.index('scripts/audit/score_vs_ys.py', build)
        commit = t.index('git commit -qm "centre:', audit)
        self.assertLess(build, audit, 'the audit reads the centre the build just wrote')
        self.assertLess(audit, commit, 'and it runs before the commit that publishes it')

    def test_its_exit_code_is_not_swallowed(self):
        lines = [ln for ln in self.text.splitlines() if 'scripts/audit/score_vs_ys.py' in ln and not ln.strip().startswith('#')]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].strip(), 'python3 scripts/audit/score_vs_ys.py')
        self.assertNotIn('||', lines[0])


if __name__ == '__main__':
    unittest.main()
