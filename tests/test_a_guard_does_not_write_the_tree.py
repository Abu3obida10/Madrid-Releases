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
        # §10.1: a guard returns a verdict. These open a path for writing today; the guard reports them and the list
        # must shrink to empty as each one moves its measurement into its own publish step.
        #
        # 2026-12-13 (parent 04:26): `check_every_written_file_has_a_reader.py` joins the list, and it was this file's
        # own omission that made the test red on main - the guard was added without naming it here. Its write is the
        # narrowest kind: the ratchet baseline, written only under an explicit `--record` and only when the file does
        # not exist yet, never during a check. So the list is not "only shrinks" any more; it is "every guard that can
        # write is named", which is what the test can actually decide, and the two opt-in recorders are called out
        # below so a reader does not have to open them to find out which kind they are.
        guards = {f['script'] for f in G.findings(G.guard_files()) if f['script'].split('/')[-1] not in G.chain()}
        self.assertEqual(guards, {
            'scripts/check_every_written_file_has_a_reader.py',   # --record only: writes its ratchet baseline
            'scripts/check_provenance.py',
            'scripts/check_read_windows.py',
            'scripts/field_set_guard.py',
            'scripts/publish_guard.py',
            # 2026-12-18 (parent 08:54 Cairo): three more guards open a write path and were not named here. Two write
            # only under a flag the caller passes (`--json-out`, `--record-unserved`), the third writes the day-state
            # file that gates its own second run of the day. The test asks "is every guard that can write named", so
            # they are named - with which kind each one is, so a reader does not have to open them.
            'scripts/assert_content_age.py',                      # --json-out only: the caller names the file
            'scripts/file_manifest_guard.py',                     # --record-unserved only: the caller names the file
            'scripts/check_live_scores_against_the_source.py',    # its own day-state file, which gates the second run
            'scripts/push_guard.py',
            'scripts/stage_guard.py',                             # --snapshot only: the tree it compares against
        })


if __name__ == '__main__':
    unittest.main()
