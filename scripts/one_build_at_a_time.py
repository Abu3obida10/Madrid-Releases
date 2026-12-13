#!/usr/bin/env python3
"""Whether an older run of the same workflow is already building, so this one can leave.

2026-12-13 (parent): the dispatcher that feeds refresh-centre fires every five minutes and the build takes
longer, so `cancel-in-progress: true` killed every run with the next one - six runs from 15:05:56Z to
15:25:55Z, five cancelled, and match_center.json stayed at 14:08:36Z for eighty minutes with nothing red.
`cancel-in-progress` is now false and this decides which run keeps the build: the oldest one. The others say
so and leave in seconds, so a five-minute dispatch costs a no-op instead of a cancelled build.

Reads two `gh api` responses: this run, and the workflow's `in_progress` runs.

  exit 0  build: no older run is in progress
  exit 1  leave: an older run is in progress, and its id and start are on stderr
  exit 0  build: either file could not be read - a guard that stops publishing when the network is down is
          worse than no guard

Only `in_progress` counts. A queued run holds no runner, and waiting on one would stall the lane for ever.
A tie on `created_at` goes to the smaller run id, so exactly one of two simultaneous runs continues.
"""
import json
import sys


def older_run(me, others):
    """The oldest in-progress run that started before this one, or None."""
    if not isinstance(me, dict) or not isinstance(others, dict):
        return None
    mine = me.get('id')
    started = me.get('created_at') or ''
    best = None
    for r in others.get('workflow_runs') or []:
        if not isinstance(r, dict):
            continue
        if r.get('id') == mine or r.get('status') != 'in_progress':
            continue
        at = r.get('created_at') or ''
        if at < started or (at == started and (r.get('id') or 0) < (mine or 0)):
            if best is None or (at, r.get('id') or 0) < (best.get('created_at') or '', best.get('id') or 0):
                best = r
    return best


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print('usage: one_build_at_a_time.py THIS_RUN_JSON IN_PROGRESS_JSON', file=sys.stderr)
        return 0
    try:
        me = json.load(open(argv[0], encoding='utf-8'))
        others = json.load(open(argv[1], encoding='utf-8'))
    except Exception as e:  # noqa: BLE001 - an unreadable list is not a reason to stop the lane
        print('could not read the run list (%s) - building anyway' % e, file=sys.stderr)
        return 0
    other = older_run(me, others)
    if other is None:
        print('no older run is in progress - this one builds')
        return 0
    print('older run %s started %s is still building - this run leaves'
          % (other.get('id'), other.get('created_at')), file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
