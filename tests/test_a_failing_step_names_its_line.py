"""A lane step that runs under `set -euo pipefail` prints the line that failed.

Owner 2026-12-12: `refresh-match-table` failed six runs in a row and the log carried `Process completed with exit
code 1` and nothing else, so the table sat 35 hours stale while every reader of the log could see no error. A script
that fails silently is worse than one that does not exist, because the reader concludes there was no error.
"""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = sorted(glob.glob(os.path.join(ROOT, '.github', 'workflows', '*.yml')))
TRAP = re.compile(r"trap\s+'[^']*LINENO[^']*'")
# Owner 2026-12-17 (parent): the rule below is about the ERR trap, and this pattern did not read the signal - so a
# step that also keeps an EXIT trap was flagged for not re-exiting inside it. An EXIT trap must not `exit`: it runs
# on every exit path, and re-exiting from it is how a step reports its own success as a failure. Measured on
# refresh-match-scorers.yml:45, which the parent asked to be fixed as a swallowed failure and was neither - the ERR
# trap on line 39 carries `exit $rc`, and line 45 is the EXIT trap that writes the reason when the ERR trap never
# fired. The test was measuring the shape of a line, not what the line does.
TRAP_SIGNAL = re.compile(r"trap\s+'[^']*'\s+(\w+)")


class EveryFailingStepNamesItsLine(unittest.TestCase):
    def test_the_workflow_set_is_not_empty(self):
        self.assertGreater(len(WORKFLOWS), 20, 'the workflows were not found, so this proves nothing')

    def test_every_pipefail_block_carries_the_trap(self):
        missing = []
        for path in WORKFLOWS:
            lines = open(path, encoding='utf-8').read().split('\n')
            for i, ln in enumerate(lines):
                if ln.strip() != 'set -euo pipefail':
                    continue
                # 2026-12-17 (parent): three lines measured the POSITION of the trap, not whether the step has
                # one. refresh-match-scorers.yml:33 carries its trap on line 39, behind the comments that explain
                # it, and the step was flagged as silent while its trap is the most complete in the tree. A step
                # whose trap is twelve lines down still names its line; a step with no trap anywhere is the point.
                window = '\n'.join(lines[i + 1:i + 13])
                if not TRAP.search(window):
                    missing.append('%s:%d' % (os.path.basename(path), i + 1))
        self.assertEqual([], missing,
                         'a step with set -euo pipefail and no ERR trap fails with "exit code 1" and names nothing')

    def test_the_trap_re_exits_so_it_cannot_swallow_the_failure(self):
        # a trap whose last command succeeds turns the failing step into a passing one under `set -e`
        bad = []
        for path in WORKFLOWS:
            for i, ln in enumerate(open(path, encoding='utf-8').read().split('\n')):
                if not TRAP.search(ln):
                    continue
                signal = TRAP_SIGNAL.search(ln)
                if not signal or signal.group(1) != 'ERR':
                    # an EXIT trap is not an ERR trap: it runs on every exit path, it is not the thing that turns a
                    # failing command into a passing step, and making it `exit` would re-enter the same trap.
                    continue
                if 'exit $rc' not in ln:
                    bad.append('%s:%d' % (os.path.basename(path), i + 1))
        self.assertEqual([], bad, 'an ERR trap without `exit $rc` can swallow the failure it reports')


if __name__ == '__main__':
    unittest.main()
