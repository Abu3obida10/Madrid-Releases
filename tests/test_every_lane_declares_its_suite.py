"""Every lane that publishes through push.sh declares its own narrow suite, or is named here as not yet done.

Owner 2026-12-10 (parent): "الافتراضي في اللينات = تستات اللينة نفسها + الـgate ... المجموعة الضيقة تتكتب في ملف
اللينة صراحةً، مش تتخمّن من المسار." push.sh cannot infer a lane's tests from the files it touched, so a lane that
declares nothing runs only the gate - the suite that would have caught its own breakage never runs at push time.

Two things this test will not do, both deliberate:

  * It does not read the suite out of the workflow's test step and compare the strings. A lane may legitimately run
    a different set at push time than in its Unit tests step, and a test that pins the exact text is the test that
    froze the news lane on 2026-12-10 (`if git push origin HEAD:main; then`, replaced under it). It checks that the
    declaration EXISTS, and that the lane that made it said something.
  * It does not fail on a diagnostics push. A step whose `if:` carries `failure()` exists to publish the reason the
    lane failed; putting the suite on it would block the status that explains the red behind the red.

The allowlist below is the ratchet. Every lane still to do is named with nothing else, the count is printed so a
number nobody prints cannot hide a shrinking list, and a lane that declares its suite must be removed from it -
leaving a declared lane in the list fails here.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')

# Lanes that still publish through push.sh without declaring a suite. Remove a name when the lane declares one;
# the test fails if a name here has started declaring.
NOT_YET_DECLARED = {
    'backfill-channel-layer.yml', 'cycle-stamp.yml', 'feed-gate.yml', 'kickoff-map.yml', 'kickoff-reread.yml',
    'live-lane-mirror.yml', 'match-channels-file.yml', 'mirror-alerts.yml', 'publish-integrity.yml',
    'read-ys-match-pages.yml', 'refresh-centre.yml', 'refresh-channels-30.yml', 'refresh-channels-frequencies.yml',
    'refresh-channels-live.yml', 'refresh-channels.yml', 'refresh-club-profile.yml', 'refresh-commentators.yml',
    'refresh-competition-tables.yml', 'refresh-league-scorers-ar.yml', 'refresh-league-scorers-eg.yml',
    'refresh-lineups.yml', 'refresh-live-news.yml', 'refresh-match-details.yml', 'refresh-match-scorers.yml',
    'refresh-match-table.yml', 'refresh-player-stats.yml', 'refresh-satellite.yml', 'refresh-stats.yml',
    'refresh-table-maps.yml', 'refresh-team-crests.yml', 'refresh-team-numbers.yml', 'stamp-full-audit.yml',
    'telegram-ocr.yml', 'ys-backfill.yml',
}

# (workflow file, the step name it is in) -> why this push carries no suite.
NO_SUITE_OK_IF = 'failure()'   # a diagnostics push: the suite is what failed, and this carries the status saying so


def push_calls():
    """[(workflow file, the command, whether the step runs on failure)] for every push.sh invocation.

    A hand-written scan, and it has to see three things a line-by-line reader misses:
      * a declaration written across a backslash continuation - `if PUSH_CMD=... \\` / `SUITE_CMD=... \\` /
        `bash scripts/push.sh; then`. The first version of this test read line by line, found the push on its own
        line with no SUITE_CMD beside it, and reported zero lanes declaring while one did;
      * the `if:` of the step the command sits in, because a step whose condition carries `failure()` is publishing
        the reason the lane failed and must not be blocked by the suite that failed;
      * a `run: |` block's extent, so the `if:` of the next step is not read as this command's.
    """
    found = []
    for f in sorted(os.listdir(WORKFLOWS)):
        if not f.endswith('.yml'):
            continue
        # a backslash continuation is one command: join before scanning, or a declaration written across three
        # lines reads as three commands with the push on the last one and no SUITE_CMD beside it
        with open(os.path.join(WORKFLOWS, f), encoding='utf-8') as fh:
            text = fh.read().replace('\\\n', ' ')
        lines = text.split('\n')
        step_if = ''
        in_run = False
        run_indent = 0
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            indent = len(line) - len(line.lstrip())
            if re.match(r'\s*-?\s*name:', line):
                step_if = ''
            if re.match(r'\s*-?\s*if:', line) or re.match(r'\s*if:', line):
                step_if = stripped
            if re.match(r'\s*run:\s*\|', line):
                in_run = True
                run_indent = indent
                continue
            if in_run and indent <= run_indent:
                in_run = False
            if 'scripts/push.sh' in stripped and not stripped.startswith('#'):
                found.append((f, stripped, 'failure()' in step_if))
    return found


class EveryLaneDeclaresItsSuite(unittest.TestCase):
    def test_every_push_call_declares_a_suite_or_is_named(self):
        calls = push_calls()
        self.assertTrue(calls, 'no workflow calls scripts/push.sh at all - the scan found nothing to check')
        undeclared, declared = [], []
        exempt = 0
        for f, line, on_failure in calls:
            if 'SUITE_CMD=' in line:
                declared.append((f, line))
                continue
            if on_failure:
                exempt += 1
                continue
            if f in NOT_YET_DECLARED:
                undeclared.append(f)
                continue
            self.fail('%s pushes through push.sh without declaring SUITE_CMD: %s' % (f, line))
        self.assertGreaterEqual(len(declared), 1,
                                'no lane declares a suite yet, so this test would pass on an empty scan')
        # the coverage line: how much of the tree this actually decided, and what is left
        print('lane suites: %d push call(s) scanned, %d declared, %d exempt as diagnostics, '
              '%d call(s) in %d lane(s) still to declare'
              % (len(calls), len(declared), exempt, len(undeclared), len(set(undeclared))))

    def test_a_lane_that_declared_is_taken_off_the_list(self):
        done = set()
        for f, line, _on_failure in push_calls():
            if 'SUITE_CMD=' in line:
                done.add(f)
        stale = sorted(done & NOT_YET_DECLARED)
        self.assertEqual(stale, [], 'these lanes declare a suite now, so the allowlist has to shrink: %s' % stale)

    def test_a_declared_suite_is_not_empty(self):
        for f, line, _on_failure in push_calls():
            if 'SUITE_CMD=' not in line:
                continue
            m = re.search(r"SUITE_CMD='([^']*)'", line) or re.search(r'SUITE_CMD="([^"]*)"', line)
            self.assertIsNotNone(m, 'SUITE_CMD on %s is not a quoted value: %s' % (f, line))
            self.assertTrue(m.group(1).strip(), 'SUITE_CMD on %s is empty, which declares nothing' % f)


if __name__ == '__main__':
    unittest.main()
