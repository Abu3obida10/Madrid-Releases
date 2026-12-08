"""The score audit runs after the centre is built and before it is committed, and its failure is not swallowed."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')


class AuditGatesThePush(unittest.TestCase):
    def setUp(self):
        self.text = open(PATH, encoding='utf-8').read()

    def test_it_runs_between_the_build_and_the_commit(self):
        t = self.text
        self.assertLess(t.index('python3 scripts/build_match_center.py'), t.index('scripts/audit/score_vs_ys.py'))
        self.assertLess(t.index('scripts/audit/score_vs_ys.py'), t.index('git commit -qm "centre:'))

    def test_its_exit_code_is_not_swallowed(self):
        lines = [ln for ln in self.text.splitlines() if 'scripts/audit/score_vs_ys.py' in ln and not ln.strip().startswith('#')]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].strip(), 'python3 scripts/audit/score_vs_ys.py')
        self.assertNotIn('||', lines[0])


if __name__ == '__main__':
    unittest.main()
