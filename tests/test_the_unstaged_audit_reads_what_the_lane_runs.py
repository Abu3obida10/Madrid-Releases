"""`published_file_ledger --audit-add` asks what the lane runs, not what its file mentions.

Owner 2026-12-12 (parent): the audit reported 13 lanes that "write a tracked file and never stage it", and three of
them - feed-gate, identity-rule, guards - write none of the files they were accused of. feed-gate "ran"
channel_merge.py because a comment quoted the commit that once wrote match_channels.json outside it, and identity-rule
"ran" fill_channels_from_centre.py because that name is a `paths:` trigger. A finding that fires on a comment is not a
finding, and a lane that puts the file back with `git checkout -- <file>` has decided not to publish it, in writing.

Both directions are asserted here, because a filter that only removes false positives turns the audit green for ever:
a lane that really does run the writer, commit, and leave the file unstaged must still be reported.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import published_file_ledger as ledger  # noqa: E402

# A file that exists in the tree, so the audit's "is this a tracked file" check is exercised rather than skipped.
FILE = 'match_center.json'
WRITER = 'scripts/build_match_center.py'
SCANNED = {FILE: {'writers': [WRITER]}}


def flow(run_block, extra=''):
    return ('name: lane\non:\n  push: {}\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n'
            + extra
            + '      - name: do it\n        run: |\n' + run_block)


class WhatTheLaneRuns(unittest.TestCase):

    def test_a_script_named_in_a_comment_is_not_run(self):
        text = flow('          # 2026-12-10: 330850df3 rewrote the file outside %s\n'
                    '          python3 scripts/something_else.py\n'
                    '          git add README.md\n'
                    '          git commit -qm x\n' % WRITER)
        bad, put_back, rows = ledger.audit_add({'lane.yml': text}, SCANNED)
        self.assertEqual(bad, [])
        self.assertEqual(put_back, [])
        self.assertEqual(rows, 0, 'a comment is not a call site')

    def test_a_trigger_path_is_not_run(self):
        text = ('name: lane\non:\n  push:\n    paths:\n      - %s\njobs:\n  build:\n    runs-on: ubuntu-latest\n'
                '    steps:\n      - name: do it\n        run: |\n          python3 scripts/other.py\n'
                '          git commit -qm x\n' % WRITER)
        bad, _, rows = ledger.audit_add({'lane.yml': text}, SCANNED)
        self.assertEqual(bad, [])
        self.assertEqual(rows, 0, 'a paths: filter names a file the lane watches, not a command it runs')

    def test_a_lane_that_really_leaves_it_unstaged_is_still_reported(self):
        text = flow('          python3 %s\n          git add README.md\n          git commit -qm x\n' % WRITER)
        bad, put_back, rows = ledger.audit_add({'lane.yml': text}, SCANNED)
        self.assertEqual(rows, 1, 'the audit has to look at this pair to report it')
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0]['workflow'], 'lane.yml')
        self.assertEqual(bad[0]['file'], FILE)
        self.assertEqual(bad[0]['writer'], WRITER)
        self.assertEqual(put_back, [])

    def test_staging_the_file_is_the_other_way_to_pass(self):
        text = flow('          python3 %s\n          git add %s\n          git commit -qm x\n' % (WRITER, FILE))
        bad, _, rows = ledger.audit_add({'lane.yml': text}, SCANNED)
        self.assertEqual(rows, 1)
        self.assertEqual(bad, [])

    def test_putting_the_file_back_is_a_decision_and_is_named(self):
        text = flow('          python3 %s\n          git checkout -- %s\n          git add README.md\n'
                    '          git commit -qm x\n' % (WRITER, FILE))
        bad, put_back, rows = ledger.audit_add({'lane.yml': text}, SCANNED)
        self.assertEqual(bad, [], 'a lane that restores the file is not a lane that forgot to stage it')
        self.assertEqual(rows, 1)
        self.assertEqual(len(put_back), 1)
        self.assertEqual(put_back[0]['file'], FILE)
        self.assertEqual(put_back[0]['writer'], WRITER)

    def test_a_lane_that_commits_nothing_cannot_leave_a_write_out(self):
        text = flow('          python3 %s\n          echo done\n' % WRITER)
        bad, put_back, rows = ledger.audit_add({'lane.yml': text}, SCANNED)
        self.assertEqual(bad, [])
        self.assertEqual(rows, 0, 'guards.yml runs guards and pushes nothing: there is no commit to leave it out of')


class TheRealTree(unittest.TestCase):

    def test_the_audit_looks_at_something(self):
        """A green audit on zero rows is the failure this file exists to catch."""
        flows = ledger.workflow_text()
        self.assertGreater(len(flows), 10, 'the workflows were not read')
        bad, put_back, rows = ledger.audit_add(flows, SCANNED)
        self.assertGreater(rows, 0, 'no lane was found running %s, so the audit judged nothing' % WRITER)
        self.assertIsInstance(bad, list)
        self.assertIsInstance(put_back, list)


if __name__ == '__main__':
    unittest.main()
