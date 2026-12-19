#!/usr/bin/env python3
"""Dispatch a lane that has stopped running itself, once per window, and say why.

Owner 2026-12-19 (parent 19:48 EET): "لينة بتشتغل بس لما حد يفتكر يعمل dispatch = لينة مش موجودة." Measured that
evening on the repo's own run history: 2500 `event: schedule` runs in the repo's whole history and 7 in a 90-minute
window, while `refresh-channels-30` had 100 of 100 sampled runs on `workflow_dispatch` back to 2026-12-16 - its cron
is written, its state is active, and it never once ran on it. The repo has more crons than GitHub keeps, so the
schedule is a wish and something has to hold the clock.

`refresh-lane-watch` is the one lane measured running on its cron (17:45:03Z, two minutes before the question), so it
is the dispatcher. The rule is in one pure function so a test can hold it:
  * dispatch a lane whose last run is older than its window,
  * never dispatch a lane that has a run queued or in progress - the repo sets cancel-in-progress, so a second
    dispatch does not add a run, it kills the one already working,
  * never dispatch more than once per window, counted from the last run's start, not from our own memory.

Usage: dispatch_the_lanes_that_never_run.py [--apply] [--now ISO] [--dry-run]
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

REPO = os.environ.get('GITHUB_REPOSITORY') or 'Abu3obida10/Madrid-Releases'

# The lanes that stopped running themselves and whose stopping holds a published file still. Each window is the
# interval the lane's own work needs, not a number chosen for this file: 45 minutes is the parent's rule for the
# channels lane, and the rest are the intervals their own crons ask for.
LANES = (
    ('refresh-channels-30.yml', 45),
    ('refresh-channels-frequencies.yml', 45),
    ('refresh-centre.yml', 30),
    ('refresh-stats.yml', 20),
    ('live-lane-mirror.yml', 15),
    ('refresh-match-details.yml', 30),
    ('refresh-livefeed-card.yml', 15),
    ('kickoff-map.yml', 30),
)

ACTIVE_STATES = ('queued', 'in_progress', 'waiting', 'requested', 'pending')


def now_utc():
    return datetime.datetime.utcnow().replace(microsecond=0)


def parse_iso(text):
    if not text:
        return None
    try:
        return datetime.datetime.strptime(str(text)[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None


def decide(runs, now, window_minutes):
    """(dispatch, why) for one lane from its recent runs, newest first.

    `runs` is what the API returned: each one has `created_at` and `status`. The decision never looks at our own
    bookkeeping - a lane that already ran inside the window is skipped because its run says so.
    """
    if not runs:
        return True, 'no run on record: the lane has never started'
    for r in runs:
        if str(r.get('status') or '') in ACTIVE_STATES:
            return False, 'a run is already %s since %s' % (r.get('status'), r.get('created_at'))
    last = parse_iso(runs[0].get('created_at'))
    if last is None:
        return True, 'the last run carries no readable start time: %s' % runs[0].get('created_at')
    age = (now - last).total_seconds() / 60.0
    if age < window_minutes:
        return False, 'last run %s is %.0f min old, inside its %d min window' % (runs[0].get('created_at'), age,
                                                                                window_minutes)
    return True, 'last run %s is %.0f min old, past its %d min window' % (runs[0].get('created_at'), age,
                                                                         window_minutes)


def recent_runs(workflow, token, per_page=5):
    url = 'https://api.github.com/repos/%s/actions/workflows/%s/runs?per_page=%d' % (REPO, workflow, per_page)
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token,
                                               'Accept': 'application/vnd.github+json'})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return (json.load(resp).get('workflow_runs') or []), None
    except urllib.error.HTTPError as e:
        return [], 'http %s' % e.code
    except Exception as e:
        return [], repr(e)[:80]


def dispatch(workflow, token):
    url = 'https://api.github.com/repos/%s/actions/workflows/%s/dispatches' % (REPO, workflow)
    body = json.dumps({'ref': 'main'}).encode('utf-8')
    req = urllib.request.Request(url, data=body, method='POST',
                                 headers={'Authorization': 'Bearer ' + token,
                                          'Accept': 'application/vnd.github+json',
                                          'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.status in (200, 204), 'http %s' % resp.status
    except urllib.error.HTTPError as e:
        return False, 'http %s' % e.code
    except Exception as e:
        return False, repr(e)[:80]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='actually dispatch; without it nothing is sent')
    ap.add_argument('--now')
    ap.add_argument('--token', default=os.environ.get('GH_TOKEN') or '')
    args = ap.parse_args(argv)
    now = parse_iso(args.now) if args.now else now_utc()
    token = args.token
    if not token:
        print('no GH_TOKEN: nothing can be read or dispatched')
        return 1
    sent = skipped = failed = 0
    for workflow, window in LANES:
        runs, err = recent_runs(workflow, token)
        if err:
            print('%s: could not read its runs (%s) - not dispatched, and this is not a pass' % (workflow, err))
            failed += 1
            continue
        go, why = decide(runs, now, window)
        if not go:
            print('%s: skip - %s' % (workflow, why))
            skipped += 1
            continue
        if not args.apply:
            print('%s: WOULD dispatch - %s' % (workflow, why))
            sent += 1
            continue
        ok, detail = dispatch(workflow, token)
        print('%s: %s - %s (%s)' % (workflow, 'dispatched' if ok else 'DISPATCH FAILED', why, detail))
        sent += ok
        failed += 0 if ok else 1
    print('dispatch the lanes: %d dispatched, %d skipped, %d failed (now %s)'
          % (sent, skipped, failed, now.strftime('%Y-%m-%dT%H:%M:%SZ')))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
