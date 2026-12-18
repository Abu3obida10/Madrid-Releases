#!/usr/bin/env python3
"""A lane that writes a failed run's record stages it, or the next run refuses the file it wrote itself.

Owner 2026-12-18 (parent 05:34 EET). Run 50213198023 (refresh-match-details) failed at "refresh / Read filgoal
pages, rebuild the deep dataset, commit" with six annotations of the shape
`health/failures/<id>.txt was written by this run and is not in the commit (untracked)`. The records were written
by the guard that runs at the top of that same workflow, and the workflow's own `git add` list never named
`health/failures` - so every cycle wrote records the assert then refused, and the details lane has not published
since 02:59Z.

Measured on origin/main at 03:35Z: `health/failures` held 7 records, and all 7 were on main only because the centre
lane stages `health` with `git add -A -- health data`. One lane committing another lane's records is not a staging
list; it is luck with a schedule.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')

# A staging line covers the records if it names the directory, or stages the whole `health` tree.
COVERS = (
    re.compile(r'git add -A -- health\b'),
    re.compile(r'git add .*health/failures'),
    re.compile(r'git add .*\bhealth data\b'),
)


def _workflow_texts():
    for name in sorted(os.listdir(WORKFLOWS)):
        if not name.endswith('.yml'):
            continue
        with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as f:
            yield name, f.read()


class ALaneStagesTheRecordsItWrites(unittest.TestCase):
    def test_every_lane_that_writes_a_failure_record_and_commits_stages_health_failures(self):
        checked = []
        for name, text in _workflow_texts():
            if 'guard_a_failed_run_is_recorded' not in text:
                continue
            if 'git commit' not in text:
                continue  # a guard-only workflow commits nothing, so it leaves nothing behind
            checked.append(name)
            add_lines = [ln for ln in text.splitlines() if 'git add' in ln and not ln.strip().startswith('#')]
            self.assertTrue(
                any(p.search(ln) for ln in add_lines for p in COVERS),
                '%s runs the failure-record guard and commits, but no `git add` line stages health/failures: %r'
                % (name, add_lines))
        self.assertIn('refresh-match-details.yml', checked)
        self.assertIn('refresh-centre.yml', checked)

    def test_the_failure_tail_step_stages_the_records_before_it_pulls(self):
        # The run that writes the tail is the run that just failed, so its records are untracked when the step
        # reaches `git pull --rebase`, and the rebase refuses a tree whose untracked files the incoming commit
        # adds. Run 50213198023 spent its 6 attempts that way and pushed nothing.
        path = os.path.join(WORKFLOWS, 'refresh-match-details.yml')
        with open(path, encoding='utf-8') as f:
            text = f.read()
        step = text.split('OUT=health/last_build_failure_details.txt', 1)[1]
        step = '\n'.join(ln for ln in step.splitlines() if not ln.strip().startswith('#'))
        add_at = step.find('git add -- "$OUT"')
        pull_at = step.find('git pull')
        self.assertGreater(add_at, 0)
        self.assertGreater(pull_at, add_at, 'the tail step must stage the records before it pulls')
        self.assertIn('health/failures', step[:pull_at])


if __name__ == '__main__':
    unittest.main()
