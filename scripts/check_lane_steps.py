#!/usr/bin/env python3
"""Fail when any reader step recorded in data/lane_steps/ ended with a code that is not 0 - or when none is.

Runs as the last step of the channels lane, after the push, so what the lane built still publishes and the failure
is still loud.

Exit 0 with nothing recorded was deliberate until 2026-12-11, on the reasoning that this reports a recorded failure
and does not judge a step that has no record. Measured that day: `data/lane_steps/` did not exist on main at all,
`record_lane_step.py` was called for one step of six, and this guard returned 0 for its whole life - a green built
on an empty list, because `glob` over a missing directory is empty and the loop never ran. Nothing recorded is the
defect this file exists to catch, so it now fails loudly and names the directory.
"""
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The steps this lane is supposed to record, named. Without a list the guard can only judge the records it is
# handed, so a step that never records is invisible - which is how it was green on zero for its whole life. A step
# added to the lane belongs here in the same commit, or the guard cannot vouch for it.
EXPECTED_STEPS = ('forward_walk', 'refresh_channels', 'merge_channel_fill', 'build_broadcasts', 'channel_merge',
                  'merge_channel_fill_reconcile', 'channels_side_order', 'apply_kickoff_contract', 'lane_counters')


def failures(directory=None):
    directory = directory or os.path.join(ROOT, 'data', 'lane_steps')
    bad, seen = [], []
    for path in sorted(glob.glob(os.path.join(directory, '*.json'))):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            bad.append((os.path.basename(path), 'unreadable (%s)' % e, []))
            continue
        seen.append(doc.get('step'))
        if doc.get('exit_code') != 0:
            bad.append((doc.get('step') or os.path.basename(path), doc.get('exit_code'), doc.get('log_tail') or []))
    return bad, seen


def main(argv):
    directory = argv[0] if argv else None
    bad, seen = failures(directory)
    where = directory or os.path.join(ROOT, 'data', 'lane_steps')
    if not seen and not bad:
        print('::error::CHANNELS LANE: no step record in %s. A lane whose reader steps recorded nothing is not a '
              'lane that passed - it is a lane nobody can vouch for.' % where)
        return 1
    absent = [step for step in EXPECTED_STEPS if step not in seen]
    if absent:
        print('::error::CHANNELS LANE: %d expected step(s) have no record in %s: %s. Either the step did not run, '
              'or it ran without record_lane_step.py. Both are failures of this lane, and a missing record is not '
              'an exemption.' % (len(absent), where, ', '.join(absent)))
        return 1
    print('lane steps recorded: %s' % ', '.join(str(s) for s in seen))
    for step, code, tail in bad:
        print('::error::CHANNELS LANE: step %s failed (exit %s): %s' % (step, code, ' | '.join(tail)[:500]))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
