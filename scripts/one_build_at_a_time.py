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

2026-12-13 (parent): a skipped run's workflow conclusion is `success`, so a run that built nothing looks
identical to a run that built from the outside. `--summary PATH` writes the verdict to that file - GitHub
renders it on the run page - so the reason is on the page and not only in the job log. A summary that cannot
be written never changes the verdict.

Only `in_progress` counts. A queued run holds no runner, and waiting on one would stall the lane for ever.
A tie on `created_at` goes to the smaller run id, so exactly one of two simultaneous runs continues.

2026-12-15 (parent 23:31 Cairo): a run that says `in_progress` was trusted for ever, so one hung runner stopped
every run behind it. Run #3517 sat inside one step from 21:19:05Z with no update and the lane published nothing for
the rest of the evening: #3518 was queued behind it and would have been skipped as "an older run is building" when
it finally started. A run whose last update is older than --stale-min (10) is not working - it is stuck - and it
does not get to stop the lane. It is named in the log and on the run page, and scripts/cancel_a_run_that_is_not_working.py
cancels it so the group is free.
"""
import datetime as dt
import json
import sys

STALE_MIN = 10


def _ts(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def age_min(run, now=None):
    """Minutes since this run last said anything, or None when it carries no readable time."""
    now = now or dt.datetime.now(dt.timezone.utc)
    at = _ts((run or {}).get('updated_at') or (run or {}).get('created_at'))
    return None if at is None else (now - at).total_seconds() / 60.0


def _older_than_me(me, others):
    """Every in-progress run that started before this one, oldest first."""
    if not isinstance(me, dict) or not isinstance(others, dict):
        return []
    mine = me.get('id')
    started = me.get('created_at') or ''
    out = []
    for r in others.get('workflow_runs') or []:
        if not isinstance(r, dict):
            continue
        if r.get('id') == mine or r.get('status') != 'in_progress':
            continue
        at = r.get('created_at') or ''
        if at < started or (at == started and (r.get('id') or 0) < (mine or 0)):
            out.append(r)
    return sorted(out, key=lambda r: (r.get('created_at') or '', r.get('id') or 0))


def older_run(me, others, now=None, stale_min=STALE_MIN):
    """The oldest in-progress run that started before this one AND is still working, or None.

    A run whose last update is older than `stale_min` minutes is not working: it is stuck inside a step, and it
    does not get to stop the lane. It is returned by `stuck_older` instead, so the caller can name it.
    """
    for r in _older_than_me(me, others):
        age = age_min(r, now)
        if age is None or age <= stale_min:
            return r
    return None


def stuck_older(me, others, now=None, stale_min=STALE_MIN):
    """The in-progress runs that started before this one and have not said anything for `stale_min` minutes."""
    out = []
    for r in _older_than_me(me, others):
        age = age_min(r, now)
        if age is not None and age > stale_min:
            out.append(dict(r, age_min=round(age, 1)))
    return out


def write_summary(path, text):
    """Append one markdown line to the run's step summary. Never raises: the verdict stands without it."""
    if not path:
        return
    try:
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write(text + '\n')
    except Exception as e:  # noqa: BLE001 - a summary is visibility, not the decision
        print('could not write the step summary (%s) - the verdict stands' % e, file=sys.stderr)


def main(argv=None, now=None):
    """`now` is the clock, and it is a parameter so a test can be a moment rather than today."""
    argv = list(sys.argv[1:] if argv is None else argv)
    summary = None
    if '--summary' in argv:
        i = argv.index('--summary')
        summary = argv[i + 1] if i + 1 < len(argv) else None
        del argv[i:i + 2]
    stale_min = STALE_MIN
    if '--stale-min' in argv:
        i = argv.index('--stale-min')
        try:
            stale_min = int(argv[i + 1])
        except (IndexError, ValueError):
            print('--stale-min needs a number of minutes; using %d' % STALE_MIN, file=sys.stderr)
            stale_min = STALE_MIN
        del argv[i:i + 2]
    if len(argv) != 2:
        print('usage: one_build_at_a_time.py THIS_RUN_JSON IN_PROGRESS_JSON [--summary PATH] '
              '[--stale-min MIN]', file=sys.stderr)
        return 0
    try:
        me = json.load(open(argv[0], encoding='utf-8'))
        others = json.load(open(argv[1], encoding='utf-8'))
    except Exception as e:  # noqa: BLE001 - an unreadable list is not a reason to stop the lane
        print('could not read the run list (%s) - building anyway' % e, file=sys.stderr)
        write_summary(summary, '**gate:** builds - the run list could not be read (`%s`), and a guard that '
                               'stops publishing when the network is down is worse than no guard.' % e)
        return 0
    stuck = stuck_older(me, others, now=now, stale_min=stale_min)
    for r in stuck:
        print('older run %s has not said anything for %.1f min (ceiling %d) - it is stuck, not building'
              % (r.get('id'), r.get('age_min') or 0, stale_min), file=sys.stderr)
    other = older_run(me, others, now=now, stale_min=stale_min)
    if other is None:
        print('no older run is in progress - this one builds')
        write_summary(summary, '**gate:** builds - no older run of this workflow is in progress.'
                     + ((' Older run `%s` has not said anything for %s min and is not counted.'
                         % (stuck[0].get('id'), stuck[0].get('age_min'))) if stuck else ''))
        return 0
    print('older run %s started %s is still building - this run leaves'
          % (other.get('id'), other.get('created_at')), file=sys.stderr)
    write_summary(summary, '**gate:** leaves without building - older run `%s` started %s is still in '
                           'progress. This run is `success` and built nothing; the build is that run\'s.'
                 % (other.get('id'), other.get('created_at')))
    return 1


if __name__ == '__main__':
    sys.exit(main())
