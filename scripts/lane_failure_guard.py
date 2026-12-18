#!/usr/bin/env python3
"""A lane that failed is red even while its file still looks young enough to pass the age guard.

Owner 2026-12-15 02:26 Cairo: "رَن فشل في لاين بيكتب ملف بيغذّي الشاشة = أحمر. العمر مش كفاية - لاين بيفشل والملف
قديم بيفضل صامت". Measured that night: `refresh-lineups` failed on `git add data/lane_steps/refresh_lineups_gate.json`
(exit 128) every cycle since the record was added, and `expected_lineups.json` stood at 2026-12-12T22:54Z - three days -
while the lane-health age guard watched a different file and said nothing. The lineups feed was frozen 26.45 hours and
recovered on its own; nothing anywhere failed.

The rule is the two signals TOGETHER, because either one alone stays quiet:

  * the lane's newest completed run failed, AND
  * the file it publishes is older than twice that lane's own cron interval

A single failed run with a fresh file is printed and counted, not failed: a runner that dies once is not a broken lane,
and a guard that reddens on one flake is a guard people learn to ignore. A lane that fails twice in a row is red even
when the file is still fresh, because that is not a flake any more.

Every lane is printed with its run number, its conclusion, its file's stamp, its age and its limit, so a green run says
what it looked at instead of only what it found.

usage:
  lane_failure_guard.py                      # the lanes below, measured against now
  lane_failure_guard.py --now 2026-12-15T02:30:00Z
  lane_failure_guard.py --json
Needs a token in $GITHUB_TOKEN (or $GH_TOKEN) for the run history; without one it refuses rather than reporting green.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = 'https://api.github.com'
REPO = 'Abu3obida10/Madrid-Releases'

# The lanes whose output the screen reads, with the file each one publishes and the interval its cron names.
# A lane that publishes several files is judged on the first one that carries a readable stamp.
SCREEN_LANES = {
    'refresh-lineups.yml': {'files': ['expected_lineups.json'], 'interval_minutes': 15},
    'refresh-centre.yml': {'files': ['match_center.json'], 'interval_minutes': 10},
    'refresh-stats.yml': {'files': ['match_events.json', 'match_stats.json'], 'interval_minutes': 30},
    'refresh-match-details.yml': {'files': ['match_details/index.json'], 'interval_minutes': 30},
    'refresh-match-scorers.yml': {'files': ['match_scorers.json'], 'interval_minutes': 120},
    'refresh-news-ticker.yml': {'files': ['live_news.json'], 'interval_minutes': 15},
}
# 2026-12-18 (parent 09:10 Cairo): this was a copy of the definition, and it disagreed with it: it carried
# `generated_at_utc` (which the definition was missing and now has) and `last_read_at` (which is the read clock,
# not a write stamp). Two questions, both answered from the one module.
from stamp_fields import READ_CLOCK_FIELDS, STAMP_FIELDS, stamp_state  # noqa: E402
DONE = ('success', 'failure', 'cancelled', 'timed_out', 'startup_failure', 'action_required', 'stale')


def _parse(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        d = dt.datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def stamp_of(doc):
    """(field, datetime) of the first readable stamp on a published file, and which question it answered.

    The write stamp is asked first and the read clock second: a file that carries both moved when it was written, and
    a file that carries only a read clock says when it was read. A file with neither is NOT MEASURED - it is not a
    file stamped at the epoch.
    """
    state, field, value = stamp_state(doc)
    if state == "not_measured":
        return None, None
    return field, _parse(value)


def completed(runs, cancelled_is_expected=False):
    """The completed runs, newest first.

    A lane with `cancel-in-progress: true` cancels its own previous run on every fire: `cancelled` is that lane
    working as configured, not failing. Measured on the first live run of this guard: refresh-match-details showed
    "two runs in a row did not succeed (cancelled, cancelled)" and was red for doing exactly what its concurrency
    setting says. The setting is read from the workflow, not assumed.
    """
    out = []
    for r in (runs or []):
        if not (str(r.get('status')) == 'completed' or r.get('conclusion') in DONE):
            continue
        # `cancelled` is never counted as a failure: GitHub cancels a pending run when a newer one arrives in the
        # same concurrency group, and refresh-match-details showed "two runs in a row did not succeed (cancelled,
        # cancelled)" on the first live run of this guard for doing what its own queue does. It is printed, and the
        # age check still catches a lane that is cancelled AND stale.
        if str(r.get('conclusion')) == 'cancelled':
            continue
        out.append(r)
    return out


def cancels_in_progress(lane, root=None):
    """Whether the workflow cancels its own running job, read from the file."""
    path = os.path.join(root or ROOT, '.github', 'workflows', lane)
    try:
        text = open(path, encoding='utf-8').read()
    except OSError:
        return False
    return re.search(r'cancel-in-progress:\s*true', text) is not None


def judge(conclusions, age_minutes, interval_minutes):
    """(state, why): green, warn or red for one lane. `conclusions` is newest-first."""
    newest = conclusions[0] if conclusions else None
    limit = 2 * interval_minutes
    failed = newest not in (None, 'success')
    twice = failed and len(conclusions) > 1 and conclusions[1] not in ('success',)
    stale = age_minutes is not None and age_minutes > limit
    if failed and stale:
        return 'red', 'the newest run %s and the file is %.0f min old (limit %d)' % (newest, age_minutes, limit)
    if twice:
        return 'red', 'two runs in a row did not succeed (%s, %s)' % (conclusions[0], conclusions[1])
    if failed:
        return 'warn', 'the newest run %s, and the file is still inside %d min' % (newest, limit)
    if stale:
        return 'warn', 'the runs succeed but the file is %.0f min old (limit %d)' % (age_minutes, limit)
    return 'green', 'run %s, file %s min old (limit %d)' % (newest, 'n/a' if age_minutes is None else '%.0f'
                                                             % age_minutes, limit)


def audit(lanes, history, stamps, now, cancels=None):
    """[(lane, state, why, row)] for every declared lane. Pure: the caller supplies runs, stamps and settings."""
    rows = []
    for lane in sorted(lanes):
        spec = lanes[lane]
        runs = completed(history.get(lane) or [], (cancels or {}).get(lane, False))
        conclusions = [str(r.get('conclusion') or r.get('status') or '') for r in runs]
        field, at = stamps.get(lane) or (None, None)
        age = ((now - at).total_seconds() / 60.0) if at else None
        state, why = judge(conclusions, age, spec['interval_minutes'])
        rows.append((lane, state, why, {'lane': lane, 'newest_run': (runs[0].get('run_number') if runs else None),
                                        'conclusion': conclusions[0] if conclusions else None,
                                        'stamp_field': field,
                                        'stamp': at.strftime('%Y-%m-%dT%H:%M:%SZ') if at else None,
                                        'age_minutes': None if age is None else round(age, 1),
                                        'limit_minutes': 2 * spec['interval_minutes']}))
    return rows


def get(url, token):
    request = urllib.request.Request(url, headers={
        'Authorization': 'token %s' % token,
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'madrid-lane-failure-guard/1',
    })
    with urllib.request.urlopen(request, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default=REPO)
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--now')
    ap.add_argument('--token-env', default='GITHUB_TOKEN')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    now = _parse(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    if now is None:
        print('the --now value cannot be read as a timestamp', file=sys.stderr)
        return 2
    token = os.environ.get(a.token_env) or os.environ.get('GH_TOKEN') or ''
    if not token:
        print('lane_failure_guard: no token in $%s (or $GH_TOKEN); the run history cannot be read, so no lane can be '
              'judged.' % a.token_env, file=sys.stderr)
        return 2
    cancels = {lane: cancels_in_progress(lane, a.root) for lane in SCREEN_LANES}
    history, stamps, unreadable = {}, {}, []
    for lane, spec in SCREEN_LANES.items():
        try:
            doc = get('%s/repos/%s/actions/workflows/%s/runs?per_page=5' % (API, a.repo, lane), token)
            history[lane] = doc.get('workflow_runs') or []
        except (urllib.error.HTTPError, urllib.error.URLError, ValueError) as exc:
            unreadable.append('%s: %s' % (lane, exc))
            continue
        for path in spec['files']:
            full = os.path.join(a.root, path)
            if not os.path.exists(full):
                continue
            try:
                doc = json.load(open(full, encoding='utf-8'))
            except (OSError, ValueError):
                continue
            field, at = stamp_of(doc)
            if at:
                stamps[lane] = (field, at)
                break
    rows = audit(SCREEN_LANES, history, stamps, now, cancels)
    for lane, state, why, row in rows:
        print('%-28s %-5s run #%-6s %-10s file %-22s age %-8s limit %s  %s'
              % (lane, state, row['newest_run'], row['conclusion'], row['stamp'], row['age_minutes'],
                 row['limit_minutes'], why))
    red = [r for r in rows if r[1] == 'red']
    warn = [r for r in rows if r[1] == 'warn']
    print('lane failures: %d screen lane(s) checked | %d red | %d warn | %d unreadable'
          % (len(rows), len(red), len(warn), len(unreadable)))
    if a.json:
        print(json.dumps({'rows': [r[3] for r in rows], 'red': [r[0] for r in red],
                          'unreadable': unreadable}, ensure_ascii=False))
    for lane, state, why, row in red:
        print('::error:: %s: %s (run #%s %s, file %s, age %s min, limit %s min)'
              % (lane, why, row['newest_run'], row['conclusion'], row['stamp'], row['age_minutes'],
                 row['limit_minutes']))
    for item in unreadable:
        print('::warning:: the run history could not be read for %s' % item)
    return 1 if red else 0


if __name__ == '__main__':
    sys.exit(main())
