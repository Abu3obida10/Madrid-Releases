"""A guard does not write the tree, and the build chain does not either.

Contract: docs/state-contract.md §10. Measured 2026-12-11: `check_match_satellite.py` wrote
`data/satellite_coverage.json` on every run inside `make_state.py`, so every lane started dirty, `push.sh`
refused, and publishing stopped for 27 minutes. This test is the part that lasts: a write added to a guard, or to
anything `make_state.py` runs, fails here before it can stop a publish.

The string-method cases are here because the first version of the guard reported 34 writes that were
`str.replace` calls, and a guard that cries wolf is a guard nobody reads.
"""
import ast
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import check_a_build_does_not_write_the_tree as G


def found(source):
    return G.writes(source)


class WhatCountsAsAWrite(unittest.TestCase):
    def test_a_string_replace_is_not_a_write(self):
        self.assertEqual(found('x = "a-b".replace("-", " ")\n'), [])

    def test_a_list_copy_is_not_a_write(self):
        self.assertEqual(found('y = items.copy()\n'), [])

    def test_an_open_for_writing_is_a_write(self):
        self.assertEqual(found('open("state.json", "w").write("{}")\n'), [('open(w)', 'state.json')])

    def test_a_path_write_text_is_a_write(self):
        self.assertEqual(found('from pathlib import Path\nPath("a.json").write_text("{}")\n'),
                         [('write_text', 'a.json')])

    def test_os_remove_is_a_write(self):
        self.assertEqual(found('import os\nos.remove("a.json")\n'), [('os.remove', 'a.json')])

    def test_a_write_outside_the_tree_is_ignored(self):
        self.assertTrue(G.outside_tree('/tmp/receipt.json'))
        self.assertTrue(G.outside_tree('os.environ["TMPDIR"]/x.json'))
        self.assertFalse(G.outside_tree('data/satellite_coverage.json'))


class TheBuildChain(unittest.TestCase):
    def test_the_chain_is_what_make_state_runs(self):
        chain = G.chain()
        self.assertIn('make_state.py', chain)
        self.assertIn('check_match_satellite.py', chain)
        # an import is not a run: feed_stamp has a writer and make_state only uses body()
        self.assertNotIn('feed_stamp.py', chain)

    def test_the_only_build_write_left_is_the_derive(self):
        # This set only shrinks. derive_match_satellite.py rewrites match_satellite_verified.json inside
        # make_state.py, which is the cross-lane republish §10.2 says has to move out to the lane that owns it.
        build = [f for f in G.findings(G.chain())]
        names = {f['script'] for f in build}
        self.assertEqual(names, {'scripts/derive_match_satellite.py'}, build)

    def test_the_guards_that_write_are_named(self):
        # §10.1: a guard returns a verdict. These five open a path for writing today; the guard reports them and
        # the list must shrink to empty as each one moves its measurement into its own publish step.
        guards = {f['script'] for f in G.findings(G.guard_files()) if f['script'].split('/')[-1] not in G.chain()}
        self.assertEqual(guards, {
            'scripts/check_provenance.py',
            'scripts/check_read_windows.py',
            'scripts/field_set_guard.py',
            'scripts/publish_guard.py',
            'scripts/push_guard.py',
            'scripts/stage_guard.py',
        })


if __name__ == '__main__':
    unittest.main()
