#!/usr/bin/env python3
"""A run that has stopped saying anything is not working, and it holds the concurrency group.

Owner 2026-12-15 (parent 23:31 Cairo): run #3517 reported `in_progress` from 21:19:05Z with no update while its
"Rebuild, state, commit, push" step did nothing, and the centre lane published nothing after that: #3518 waited in
`pending` behind it and would have been skipped as "an older run is building" when it finally started. A hung
runner is not work, it is a fault, and a fault must not be able to hold the lane for an evening.

The rule is one number: a run whose `updated_at` is older than --stale-min (15) minutes has not changed step, job
or status in that time. The centre build takes six to eight minutes and its step has a thirteen-minute timeout, so
a fifteen-minute silence is past every deadline the run set for itself.

Two callers:

  * stuck-run-reaper.yml, on its own concurrency group, so it still runs when the centre lane is the thing that is
    stuck;
  * the centre lane's own gate, which reaps a stuck sibling the moment it gets a runner.

`gh` does the cancel because it is already on the runner and carries GITHUB_TOKEN. Without --apply nothing is
cancelled and every decision is printed, which is what the tests use.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys

STALE_MIN = 15


def _ts(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def stuck(runs, now=None, stale_min=STALE_MIN):
    """[{id, run_number, age_min, status}, ...] - in-progress runs that have stopped saying anything."""
    now = now or dt.datetime.now(dt.timezone.utc)
    out = []
    for run in (runs or {}).get('workflow_runs') or []:
        if not isinstance(run, dict) or run.get('status') != 'in_progress':
            continue
        at = _ts(run.get('updated_at') or run.get('created_at'))
        if at is None:
            continue
        age = (now - at).total_seconds() / 60.0
        if age > stale_min:
            out.append({'id': run.get('id'), 'run_number': run.get('run_number'),
                        'age_min': round(age, 1), 'status': run.get('status')})
    return sorted(out, key=lambda r: -r['age_min'])


def cancel(run_id, repo):
    """(ok, what gh said). Never raises: a reaper that dies on a network error stops reaping."""
    try:
        done = subprocess.run(['gh', 'api', '-X', 'POST', 'repos/%s/actions/runs/%s/cancel' % (repo, run_id)],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return False, repr(e)
    return done.returncode == 0, (done.stderr or done.stdout or '').strip()[:300]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('runs_json')
    # 2026-12-18 (parent 03:16): the runner always states the repo in GITHUB_REPOSITORY, and a run that expanded
    # `${{ github.repository }}` to an empty string made `--apply` a no-op that printed "nothing cancelled" - the
    # reaper read as protection while cancelling nothing. The env is the fallback, and it is the same value.
    ap.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY') or None,
                    help='OWNER/NAME, required with --apply (defaults to GITHUB_REPOSITORY)')
    ap.add_argument('--stale-min', type=int, default=STALE_MIN)
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args(argv)
    try:
        with open(args.runs_json, encoding='utf-8') as fh:
            runs = json.load(fh)
    except Exception as e:  # noqa: BLE001 - an unreadable list is not a reason to fail a build
        print('could not read the run list (%r) - nothing cancelled' % (e,))
        return 0
    found = stuck(runs, stale_min=args.stale_min)
    if not found:
        print('no run of this workflow has been silent for %d min' % args.stale_min)
        return 0
    if args.apply and not args.repo:
        print('::error:: --apply needs --repo OWNER/NAME; nothing cancelled')
        return 0
    for run in found:
        line = ('run #%s (%s) has not said anything for %s min (ceiling %d) - '
                % (run.get('run_number'), run.get('id'), run.get('age_min'), args.stale_min))
        if not args.apply:
            print(line + 'would be cancelled')
            continue
        ok, said = cancel(run.get('id'), args.repo)
        print(line + ('cancelled' if ok else 'could not be cancelled: %s' % said))
    return 0


if __name__ == '__main__':
    sys.exit(main())
