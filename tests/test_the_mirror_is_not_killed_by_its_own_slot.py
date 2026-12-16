"""The mirror cannot be killed by its own slot.

Measured on the Actions API 2026-12-15: run 49563426818 lived 315 s and was `cancelled`, run 49562805835 finished
`failure` after 389 s, and the longest successful run was 739 s - inside a workflow whose job ceiling was
`timeout-minutes: 5`, i.e. 300 s, and whose own cron fired it every 300 s. A job killed at its own limit reports
`cancelled`, which is what 34 of the last 40 runs said, and the dispatcher was never the thing to blame.

Two rules, both from those numbers: one trigger (the dispatcher reads DSP_PLAN), and a ceiling above the longest run.
"""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'live-lane-mirror.yml')

LONGEST_SUCCESSFUL_RUN_S = 739


def source() -> str:
    return open(WORKFLOW, encoding='utf-8').read()


def test_the_lane_has_one_trigger_and_it_is_the_dispatcher():
    text = source()
    on_block = text.split('\non:', 1)[1].split('\nconcurrency:', 1)[0]
    assert 'workflow_dispatch' in on_block, 'the dispatcher still needs workflow_dispatch'
    assert 'cron:' not in on_block, 'the lane carries its own cron again: two triggers for one lane that needs 739 s'
    assert 'schedule:' not in on_block, 'a schedule trigger would fire the lane beside the dispatcher'


def test_the_job_ceiling_is_above_the_longest_run():
    text = source()
    m = re.search(r'^\s+timeout-minutes:\s*(\d+)\s*$', text, re.M)
    assert m, 'the job still declares a ceiling'
    ceiling_s = int(m.group(1)) * 60
    assert ceiling_s >= LONGEST_SUCCESSFUL_RUN_S, (
        'the job is killed at %d s, below the %d s run that finished successfully' % (ceiling_s, LONGEST_SUCCESSFUL_RUN_S)
    )


def test_a_superseded_mirror_run_is_cut_and_the_newest_one_runs():
    """Owner 2026-12-16 17:00 (parent), reversing the 2026-12-10 rule this file used to assert.

    Measured before the change: 23 runs queued across the repo, 5 of them live-lane-mirror, the oldest queued since
    2026-12-07T19:27:55Z - nine days - while the worker's own dispatch_quiet said "no successful dispatch for 3632s"
    and the lane produced no run at all for 20 minutes. A queued run holds its group, and `false` makes every later
    run wait behind it, so one run that never starts stops the lane for as long as it sits.

    The old reason was "a lane cut mid-write leaves a half-written match_live.json". This lane writes its files at the
    end of the run and pushes them in one commit, so a cut run has published nothing; the run that replaces it builds
    the same state from a fresher read. A queue that never drains publishes nothing at all.
    """
    text = source()
    block = text.split('\nconcurrency:', 1)[1].split('\npermissions:', 1)[0]
    assert 'cancel-in-progress: true' in block, (
        'a superseded run is queued instead of cut, and a queued run holds the group for every later one')
    assert 'group: live-mirror' in block, 'the group must stay bound to the lane, not to the ref'
