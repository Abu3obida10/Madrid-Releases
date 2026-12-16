#!/usr/bin/env python3
"""Ask for a lineups run only when a fixture kicks off soon, and write down what was decided.

Owner 2026-12-16 (parent 01:34 Cairo): "أي حاجة بتدسّبتش المركز تدسّبتش `refresh-lineups` كمان... بشرط واحد: فيه
ماتش كيك أوفه خلال 3 ساعات من دلوقتي... ولو مفيش ماتش قريب، متدسّبتشش. مش عايز 48 رن في اليوم على الفاضي."

Why this is not in the worker's DSP_PLAN: the dispatcher lives in `worker/madrid-live.deployed` (`DSP_PLAN` line
3487, `dispatchDue` 2850) and its `__dspDue` fires on an interval alone, so a kickoff window is new logic there plus
a payload deploy. The centre is the lane that just rebuilt the fixtures, so it is the one that can answer the
question with the file it already wrote.

Two things are checked before a dispatch, and both are recorded:
  * a `not_started` row whose `kickoff_utc` lands inside the window. `starts_at` is null on all 436 not_started rows
    measured on 2026-12-15T23:30Z, and `kickoff_utc` is set on 434 of them - the condition reads `kickoff_utc`.
  * no run of this lane already in flight. BOTH `in_progress` and `queued` count: GitHub cancels a PENDING run in
    the same concurrency group the moment a newer one is queued, and that is how `refresh-lineups` lost its
    workflow_run trigger on 2026-12-13 (49137157520 cancelled 21 s after it started, the next one 2 min later).

usage:
    dispatch_lineups_near_kickoff.py --write
    dispatch_lineups_near_kickoff.py --write --window-hours 3 --now 2026-12-15T23:30:00Z
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = os.getcwd() if os.path.exists(os.path.join(os.getcwd(), '.github')) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANE = 'refresh-lineups.yml'
REPO = os.environ.get('GITHUB_REPOSITORY', 'Abu3obida10/Madrid-Releases')
API = 'https://api.github.com'


def _token():
    return os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or ''


def _get(url):
    """The JSON the API returns, or {'_error': '<what went wrong>'}."""
    req = urllib.request.Request(url, headers={'accept': 'application/vnd.github+json',
                                               'authorization': 'Bearer ' + _token(),
                                               'user-agent': 'madrid-lane'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode('utf-8'))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as e:
        return {'_error': '%s: %s' % (type(e).__name__, str(e)[:120])}


def _post(url):
    req = urllib.request.Request(url, data=json.dumps({'ref': 'main'}).encode('utf-8'), method='POST',
                                 headers={'accept': 'application/vnd.github+json',
                                          'authorization': 'Bearer ' + _token(),
                                          'content-type': 'application/json',
                                          'user-agent': 'madrid-lane'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, ''
    except urllib.error.HTTPError as e:
        return e.code, str(e)[:120]
    except (urllib.error.URLError, OSError) as e:
        return 0, '%s: %s' % (type(e).__name__, str(e)[:120])


def kickoff_utc(row):
    """The moment a row kicks off, or None.

    Only `kickoff_utc`. Owner 2026-12-16 (parent 01:34 Cairo): "الشرط على `kickoff_utc` مش `starts_at`". Measured on
    origin/main at 23:30Z: `starts_at` is null on all 436 not_started rows and `kickoff_utc` is set on 434, so a
    fallback to a field that is never filled would be a path no run can test.
    """
    v = (row or {}).get('kickoff_utc')
    if not (isinstance(v, str) and v):
        return None
    try:
        return dt.datetime.strptime(v.replace('Z', '+0000'), '%Y-%m-%dT%H:%M:%S%z')
    except ValueError:
        return None


def near_kickoffs(doc, now, window_hours):
    """[(kickoff, match_key)] of the fixtures that have not started and kick off inside the window, soonest first."""
    out = []
    for row in (doc or {}).get('matches') or []:
        if (row or {}).get('status') != 'not_started':
            continue
        at = kickoff_utc(row)
        if at is None:
            continue
        delta = (at - now).total_seconds() / 3600.0
        if 0 <= delta <= window_hours:
            out.append((at, row.get('match_key')))
    return sorted(out)


def lane_in_flight():
    """(run_number, status) of a run of this lane that is in progress or queued, or (None, None)."""
    for status in ('in_progress', 'queued'):
        doc = _get('%s/repos/%s/actions/workflows/%s/runs?status=%s&per_page=1' % (API, REPO, LANE, status))
        if doc.get('_error'):
            continue
        runs = doc.get('workflow_runs') or []
        if runs:
            return runs[0].get('run_number'), runs[0].get('status') or status
    return None, None


def lane_last_result():
    """What this lane's newest run DID, read back from the API - not what the centre asked for.

    Owner 2026-12-16 (parent 15:32 Cairo): the counters measured the request. Five dispatches went out between
    12:22Z and 13:22Z, every one of them failed at its unit-test step, and `health/lineups_dispatch.json` said
    `decision: dispatched, reason: ""` the whole time while `expected_lineups.json` sat at 09:28:37Z - four hours
    of a near-kickoff window with nothing published, and a green run over it. `dispatched: 5, skipped: 49` is a
    counter in a log, not a guard: it does not move when the thing it asked for fails. The counters stay (they say
    how many asks went out); these fields say what came back.
    """
    doc = _get('%s/repos/%s/actions/workflows/%s/runs?per_page=10' % (API, REPO, LANE))
    empty = {'result': 'unknown', 'run_number': None, 'conclusion': None, 'created_at_utc': None,
             'last_success_at_utc': None, 'error': None}
    if doc.get('_error'):
        empty['error'] = doc['_error']
        return empty
    runs = [r for r in (doc.get('workflow_runs') or []) if isinstance(r, dict)]
    if not runs:
        empty['result'] = 'none'
        return empty
    newest = runs[0]
    status = str(newest.get('status') or '').lower()
    conclusion = str(newest.get('conclusion') or '').lower() or None
    if status in ('queued', 'in_progress', 'requested', 'waiting', 'pending'):
        result = 'in_progress'
    elif conclusion == 'success':
        result = 'success'
    elif conclusion in ('failure', 'timed_out', 'cancelled', 'startup_failure', 'action_required'):
        result = 'failure'
    else:
        result = 'unknown'
    successes = [r for r in runs if str(r.get('conclusion') or '').lower() == 'success']
    last_success = max((str(r.get('updated_at') or r.get('created_at') or '') for r in successes), default='')
    return {'result': result,
            'run_number': newest.get('run_number'),
            'conclusion': conclusion,
            'created_at_utc': newest.get('created_at'),
            'last_success_at_utc': last_success or None,
            'error': None}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--record', default=os.path.join(ROOT, 'health', 'lineups_dispatch.json'))
    ap.add_argument('--window-hours', type=float, default=3.0)
    ap.add_argument('--now', default=None, help='ISO instant; defaults to now')
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)

    now = (dt.datetime.strptime(args.now.replace('Z', '+0000'), '%Y-%m-%dT%H:%M:%S%z') if args.now
           else dt.datetime.now(dt.timezone.utc))
    try:
        with open(args.centre, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        print('::warning::lineups dispatch: no centre to read (%s), nothing dispatched' % e)
        doc = {}

    rows = doc.get('matches') or []
    not_started = [r for r in rows if (r or {}).get('status') == 'not_started']
    near = near_kickoffs(doc, now, args.window_hours)

    rec = {}
    try:
        with open(args.record, encoding='utf-8') as f:
            rec = json.load(f) or {}
    except (OSError, ValueError):
        rec = {}
    counts = rec.get('counts') or {}
    counts.setdefault('dispatched', 0)
    counts.setdefault('skipped', 0)

    last = lane_last_result()
    decision, reason, run_number = 'skipped', '', None
    if not near:
        reason = 'no_kickoff_in_window'
        counts['skipped'] += 1
    else:
        run_number, in_flight = lane_in_flight()
        if run_number:
            reason = 'lane_already_running'
            counts['skipped'] += 1
        else:
            status, why = _post('%s/repos/%s/actions/workflows/%s/dispatches' % (API, REPO, LANE))
            if status in (201, 204):
                decision = 'dispatched'
                counts['dispatched'] += 1
            else:
                # a dispatch that did not go out is recorded as a skip with its reason: the lane is not running
                # because of this, and a green run must not claim otherwise.
                decision = 'skipped'
                reason = 'dispatch_failed_http_%s' % status
                counts['skipped'] += 1
                print('::warning::lineups dispatch: the dispatch was refused (%s %s)' % (status, why))

    out = {
        'checked_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'window_hours': args.window_hours,
        'rows': len(rows),
        'not_started': len(not_started),
        'kickoffs_in_window': len(near),
        'nearest_kickoff_utc': near[0][0].strftime('%Y-%m-%dT%H:%M:%SZ') if near else None,
        'nearest_match_key': near[0][1] if near else None,
        'decision': decision,
        'reason': reason,
        'run_in_flight': run_number,
        # the result, next to the request: `counts` says how many asks went out, these say what came back
        'last_dispatch_result': last.get('result'),
        'last_run_number': last.get('run_number'),
        'last_run_conclusion': last.get('conclusion'),
        'last_run_created_at_utc': last.get('created_at_utc'),
        'last_success_at_utc': last.get('last_success_at_utc'),
        'result_checked_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'result_error': last.get('error'),
        'counts': counts,
        'note': ('a lineups run is asked for only when a not_started fixture kicks off inside the window and no run '
                 'of this lane is in progress or queued; the counters add up across runs'),
    }
    print('lineups dispatch: %s%s - %d not_started row(s), %d kickoff(s) inside %.1f h%s'
          % (decision, (' (' + reason + ')') if reason else '', len(not_started), len(near), args.window_hours,
             (' nearest ' + out['nearest_kickoff_utc']) if near else ''))
    print('lineups dispatch counts: dispatched %(dispatched)d, skipped %(skipped)d' % counts)
    print('lineups dispatch result: %s (run %s, last success %s)'
          % (out['last_dispatch_result'], out['last_run_number'], out['last_success_at_utc']))
    if args.write:
        os.makedirs(os.path.dirname(args.record) or '.', exist_ok=True)
        with open(args.record, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
            f.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
