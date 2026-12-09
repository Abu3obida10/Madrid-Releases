"""The lane's engine lives in the repo, and it still uses the repo's matcher.

Until 2026-12-09 the five files under `scripts/lineups_lane/` existed only in `/tmp`, and the sandbox restarted under
them twice in one morning. This pins that they are in the tree, that they parse, and that none of them has grown its
own matcher: the lane may read its own source, it may not decide identity on its own.
"""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
LANE = os.path.join(os.path.dirname(HERE), 'scripts', 'lineups_lane')

# Owner 2026-12-09 14:57 Cairo (parent): build_shards.py is deleted, not just dropped from this tuple. It was out of
# the cycle and nobody called it, and it was the only lane file that would write lineups_index.json and lineups/ if
# LINEUPS_REPO pointed at a real checkout. The rule that replaces it lives in
# tests/test_lineups_lane_writes_nothing_published.py and allows no exception.
FILES = ('build_dataset.py', 'diffrun.py', 'source_first_seen.py', 'ss_overlay.py',
         'run_cycle.py', 'seen_ledger.py', 'read_stamp.py')


def src(name):
    with open(os.path.join(LANE, name), encoding='utf-8') as f:
        return f.read()


class TheDriverIsInTheRepo(unittest.TestCase):

    def test_every_lane_file_is_in_the_tree(self):
        for name in FILES:
            self.assertTrue(os.path.exists(os.path.join(LANE, name)), name)

    def test_every_one_parses(self):
        for name in FILES:
            compile(src(name), name, 'exec')

    def test_the_lane_has_no_matcher_of_its_own(self):
        for name in FILES:
            body = src(name)
            self.assertNotIn('def pick(', body, name)
            self.assertNotIn('def resolve(', body, name)

    def test_the_cycle_reads_the_published_matcher(self):
        body = src('build_dataset.py')
        self.assertIn('build_expected_lineups', body)
        self.assertIn("LINEUPS_REPO", body)

    def test_the_readme_names_the_state_that_is_still_in_tmp(self):
        with open(os.path.join(LANE, 'README.md'), encoding='utf-8') as f:
            readme = f.read()
        self.assertIn('/tmp', readme)
        self.assertIn('Parameterising the work root', readme)


if __name__ == '__main__':
    unittest.main()
