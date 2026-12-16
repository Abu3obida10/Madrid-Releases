"""The recorded-writer gate runs in the lane that publishes match_channels.json, after the push.

Parent 2026-12-16 14:01 (Cairo). scripts/merge_log_identity.py --check-recorded was called from exactly one
workflow, refresh-channels-live.yml:128, whose last five runs are cancelled/failure and which has not run since
2026-12-09T03:16Z. For seven days the gate measured nothing while match-channels-file.yml - whose own header says
it is the only lane that publishes match_channels.json, and which tests/test_one_lane_publishes_match_channels.py
holds to that - published the file every cycle without it.

Measured on origin/main bec1cf324 before the move: channel_merge_log.json carried no file_moved key at all, and
its describes_sha256 (32e0465d...) was not the sha256 of match_channels.json in the same commit (42ad57d6...).
A log that talks and describes other bytes is worse than a silent one.

A gate in a dead lane is a number in a file. This test keeps the gate in the publishing lane and out of the rest.
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, '.github', 'workflows')
PUBLISHER = 'match-channels-file.yml'


def wf_files():
    for name in sorted(os.listdir(WF)):
        if name.endswith(('.yml', '.yaml')):
            yield name, io.open(os.path.join(WF, name), encoding='utf-8').read()


def test_exactly_one_workflow_runs_the_recorded_writer_gate():
    callers = [n for n, s in wf_files() if 'merge_log_identity.py --check-recorded' in s]
    assert callers == [PUBLISHER], (
        'the recorded-writer gate runs in %r. It belongs in %r and nowhere else: a second caller is a lane that '
        'does not publish the file measuring a document another lane wrote.' % (callers, PUBLISHER))


def test_the_gate_runs_after_the_push_in_that_lane():
    s = io.open(os.path.join(WF, PUBLISHER), encoding='utf-8').read()
    push = s.index('git push origin HEAD:main')
    gate = s.index('merge_log_identity.py --check-recorded')
    assert push < gate, (
        'the gate runs before the push. The publish must not be undone by a gate: it runs after, the file is on '
        'main, and the run goes red - which is what a gate is for.')


def test_the_dead_lane_no_longer_carries_it():
    s = io.open(os.path.join(WF, 'refresh-channels-live.yml'), encoding='utf-8').read()
    live_lines = [ln for ln in s.splitlines()
                  if 'merge_log_identity.py --check-recorded' in ln and not ln.strip().startswith('#')]
    assert live_lines == [], 'refresh-channels-live.yml still calls the gate: %r' % live_lines


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
