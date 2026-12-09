#!/usr/bin/env python3
"""The centre lane is running, or it is not - and if it is not, which step broke.

The served match_center.json cannot answer this. Its updated_at is a content stamp: save_feed moves it only when the
content changes, so a quiet ten minutes looks exactly like a stopped lane. Measured on 2026-12-09: the file sat at
18:17:07Z until 18:22:17Z while the lane rebuilt it every minute and nothing changed. A guard on that stamp fires
every quiet night, and a guard that cries wolf is the reason nobody believed the gate with fifty-three entries.

The lane's own run history answers it directly: did refresh-centre succeed recently, and did it fail twice in a row?
One failed run is transient - a rate limit, a network blip. Two in a row is not. On 2026-12-09 it failed seventeen
times in a row from 17:31Z and nothing said so for forty-six minutes.

The message names the failing step, not just the workflow: "refresh-centre failed" sends a reader to a run with
ninety steps in it, while "refresh-centre failed in stamp_cycle.py" is the sentence that would have found an
eleven-hour outage in one look.

Usage: refresh_lane_watch.py [--repo OWNER/NAME] [--workflow FILE] [--now ISO8601] [--max-age-minutes N]
Exit 0 when the lane is running, 1 when it has stopped or failed twice in a row.
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request

# every fetch goes through the quoting helper. This one builds its urls from a repo name
# and a run id, which are ascii today, so the call changes nothing today - and it is here because the rule is about
# the shape of the call site, not about today's arguments: the day this lane reads a branch name or a step name out
# of an answer and puts it in a path, Request() raises UnicodeEncodeError before any connection is made and the
# failure reads like the API refusing to answer. tests/test_urls_are_percent_encoded.py holds the rule for every
# script that fetches, and this script was the one call site left out of it.
from net_url import quote_url

API = 'https://api.github.com'
REPO = 'Abu3obida10/Madrid-Releases'
WORKFLOW = 'refresh-centre.yml'
MAX_AGE_MIN = 15


def parse_iso(value):
    text = str(value or '').strip()
    if not text:
        return None
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    try:
        stamp = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=dt.timezone.utc)


def summarise(runs):
    """What the run history says, from the newest run backwards.

    consecutive_failures counts completed failures at the head of the list and stops at the first success. A run
    still in progress has not failed yet, and it also means the lane has already started the next attempt, so the
    failures below it are not a streak still running - the retry supersedes them. A skipped fire is a debounce, not
    a break: it neither counts nor resets.
    """
    out = {'last_success_at': None, 'consecutive_failures': 0, 'newest_failed_run': None, 'newest_run_at': None}
    in_flight = False
    for run in runs or []:
        created = parse_iso(run.get('created_at'))
        if out['newest_run_at'] is None and created is not None:
            out['newest_run_at'] = created
        status = str(run.get('status') or '')
        conclusion = str(run.get('conclusion') or '')
        if status != 'completed':
            # a run still in flight has neither succeeded nor failed, so it is skipped rather than ending the scan:
            # the success below it is still the last success the lane had.
            in_flight = True
            continue
        if conclusion == 'success':
            if out['last_success_at'] is None:
                out['last_success_at'] = created
            break
        if conclusion == 'skipped':
            # a debounced fire is neither a success nor a failure; it does not break a streak
            continue
        if not in_flight:
            out['consecutive_failures'] += 1
        if out['newest_failed_run'] is None:
            out['newest_failed_run'] = run.get('id')
    return out


def verdict(summary, now, max_age_min=MAX_AGE_MIN):
    """(ok, message). Stopped means no successful run inside the limit; broken means two failures in a row."""
    failures = summary.get('consecutive_failures') or 0
    last = summary.get('last_success_at')
    age_min = None if last is None else (now - last).total_seconds() / 60.0
    if failures >= 2:
        return False, ('refresh-centre failed %d runs in a row (newest run %s). Last success %s.'
                       % (failures, summary.get('newest_run_at') or 'unknown',
                          summary.get('last_success_at') or 'none in this window'))
    if last is None:
        return False, ('refresh-centre has no successful run in the window read; the newest run is %s.'
                       % (summary.get('newest_run_at') or 'unknown',))
    if age_min > max_age_min:
        return False, ('refresh-centre last succeeded %.0f minutes ago (limit %d); the centre the screen shows is '
                       'that old build.' % (age_min, max_age_min))
    return True, ('refresh-centre succeeded %.0f minutes ago (limit %d), %d failure(s) in a row.'
                  % (age_min, max_age_min, failures))


def get(url, token):
    request = urllib.request.Request(quote_url(url), headers={
        'Authorization': 'token %s' % token,
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'madrid-refresh-lane-watch/1',
    })
    with urllib.request.urlopen(request, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))


def failing_steps(repo, run_id, token):
    """The names of the steps that failed in one run, so the message can say where."""
    try:
        jobs = get('%s/repos/%s/actions/runs/%s/jobs' % (API, repo, run_id), token).get('jobs') or []
    except Exception as exc:
        return ['could not read the jobs of run %s: %s' % (run_id, exc)]
    names = []
    for job in jobs:
        for step in job.get('steps') or []:
            if str(step.get('conclusion') or '') == 'failure':
                names.append(str(step.get('name') or 'unnamed step'))
    return names


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default=REPO)
    ap.add_argument('--workflow', default=WORKFLOW)
    ap.add_argument('--now', help='ISO8601, for tests; defaults to the current time')
    ap.add_argument('--max-age-minutes', type=int, default=MAX_AGE_MIN)
    args = ap.parse_args(argv)
    token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if not token:
        print('refresh-lane-watch: no token in GH_TOKEN or GITHUB_TOKEN, so the run history cannot be read')
        return 1
    now = parse_iso(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    try:
        runs = get('%s/repos/%s/actions/workflows/%s/runs?per_page=12' % (API, args.repo, args.workflow),
                   token).get('workflow_runs') or []
    except Exception as exc:
        print('refresh-lane-watch: could not read the runs of %s: %s' % (args.workflow, exc))
        return 1
    summary = summarise(runs)
    ok, message = verdict(summary, now, args.max_age_minutes)
    print(message)
    if ok:
        return 0
    steps = failing_steps(args.repo, summary['newest_failed_run'], token) if summary['newest_failed_run'] else []
    if steps:
        print('failing step(s): %s' % ', '.join(steps))
    return 1


if __name__ == '__main__':
    sys.exit(main())
