"""Every repo file the lane calls has to still be there.

Owner 2026-12-09 (parent): the publisher deleted `scripts/build_lineups_day.py` and swept its callers inside the repo,
but this lane's caller lived outside it and nobody saw it. The repo's own "no callers left" test cannot see a lane
that is not in the tree. So the lane checks its own references: if a file it names disappears, this fails here instead
of at the end of a cycle that already looked clean.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LANE = os.path.join(ROOT, 'scripts', 'lineups_lane')

# `scripts/foo.py` or os.path.join(REPO, 'scripts', 'foo.py')
REF = re.compile(r"scripts/[\w./-]+\.py|'scripts',\s*'([\w.-]+\.py)'")

LANE_FILES = tuple(f for f in sorted(os.listdir(LANE)) if f.endswith('.py'))


def references():
    for name in LANE_FILES:
        with open(os.path.join(LANE, name), encoding='utf-8') as f:
            body = f.read()
        for m in REF.finditer(body):
            if m.group(0).startswith("'scripts'"):
                yield name, os.path.join('scripts', m.group(1))
            else:
                yield name, m.group(0)


class EveryRepoFileTheLaneCallsExists(unittest.TestCase):

    def test_the_lane_names_at_least_one_repo_file(self):
        # a guard that finds nothing to check is not a guard
        self.assertTrue(list(references()))

    def test_each_named_file_is_in_the_tree(self):
        missing = [(who, path) for who, path in references()
                   if not os.path.exists(os.path.join(ROOT, path))]
        self.assertEqual(missing, [], 'the lane calls files the repo no longer has: %r' % (missing,))

    def test_the_export_the_cycle_runs_is_the_repo_producer(self):
        with open(os.path.join(LANE, 'run_cycle.py'), encoding='utf-8') as f:
            body = f.read()
        self.assertIn("'export_lineups.py'", body)
        self.assertTrue(os.path.exists(os.path.join(ROOT, 'scripts', 'export_lineups.py')))


if __name__ == '__main__':
    unittest.main()
