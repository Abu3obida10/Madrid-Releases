#!/usr/bin/env python3
"""A lane that stops writing its health file is a lane that stopped, and the age of that file is the only trace.

Owner 2026-12-15 01:45 Cairo: `refresh-match-scorers` has `cron: '23 */2 * * *'` and its workflow state is `active`,
and it did not run once between 2026-12-14T08:09Z and 2026-12-15T01:45Z - about eight missed cycles. Nothing failed,
because nothing ran. The only record was `health/lanes/match_scorers.json`, whose `at` was 15.6 hours old, and no
guard read that field. `match_scorers.json` was served that whole time against a centre that had been rebuilt dozens
of times, which is why its counter read 26 while the rows it publishes measured 35.

The rule the owner set: a lane whose health file is older than twice its own cron interval is red. Twice, because
one missed cycle is a busy runner and two is a lane that is not running.

What it reads, and nothing else:
  * every `.github/workflows/*.yml` that calls `write_lane_health.py <lane>`, and its `cron:` lines;
  * `health/lanes/<lane>.json`, field `at`.

A lane that calls the writer and has no health file has never run: that is a failure, not a skip. A lane with no
readable cron is counted and printed but not judged, because there is no interval to measure it against. Exit 1 on
any failure, and the message names the lane, its `at`, its age, its interval and the limit it broke.

usage:
  guard_a_lane_health_is_not_older_than_twice_its_cron.py
  guard_a_lane_health_is_not_older_than_twice_its_cron.py --now 2026-12-15T01:45:00Z   # freeze the clock
  guard_a_lane_health_is_not_older_than_twice_its_cron.py --root . --json
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import datetime as dt
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WRITER = re.compile(r'write_lane_health\.py\s+([A-Za-z0-9_\-]+)')
# The expression, quoted or bare: `cron: '23 */2 * * *'` is one value with spaces in it, so a pattern that stops at
# the first space reads it as `23` and measures the lane against an interval of a day. That is how a dead lane stays
# green - the first version of this guard did exactly that on `refresh-match-scorers` and reported `limit -`.
CRON = re.compile(r"cron:\s*'([^']+)'|cron:\s*\"([^\"]+)\"|cron:\s*([^\s#]+)")
DAY = 24 * 60


def _field_values(field, period):
    """The values a cron field names inside its period, or None when it is not a field this guard can read."""
    out = set()
    for part in field.split(','):
        part = part.strip()
        if not part:
            continue
        if part == '*':
            out.update(range(period))
            continue
        step = None
        if '/' in part:
            part, step = part.split('/', 1)
            try:
                step = int(step)
            except ValueError:
                return None
            if step <= 0:
                return None
        if part in ('*', ''):
            lo, hi = 0, period - 1
        elif '-' in part:
            a, b = part.split('-', 1)
            try:
                lo, hi = int(a), int(b)
            except ValueError:
                return None
        else:
            try:
                lo = int(part)
            except ValueError:
                return None
            hi = lo
        if lo < 0 or hi >= period or hi < lo:
            return None
        out.update(range(lo, hi + 1, step or 1))
    return out or None


def interval_minutes(expr):
    """Minutes between two consecutive fires of a cron expression, or None when it cannot be read.

    Computed over one day: every (hour, minute) the expression fires, the smallest gap between neighbours, with the
    gap across midnight included. A day/month/weekday field that is not `*` cannot fire more than once a day, so the
    interval is a day - which is the loosest reading, and a looser limit only ever hides a dead lane for a day.
    """
    parts = (expr or '').split()
    if len(parts) < 5:
        return None
    minute, hour, dom, month, dow = parts[:5]
    minutes = _field_values(minute, 60)
    hours = _field_values(hour, 24)
    if minutes is None or hours is None:
        return None
    fires = sorted(h * 60 + m for h in hours for m in minutes)
    if not fires:
        return None
    if any(f.strip() != '*' for f in (dom, month, dow)):
        return DAY
    gaps = [b - a for a, b in zip(fires, fires[1:])]
    gaps.append(fires[0] + DAY - fires[-1])
    return min(gaps) or None


def _parse(ts):
    if not isinstance(ts, str) or not ts.strip():
        return None
    t = ts.strip().replace('Z', '+00:00')
    try:
        d = dt.datetime.fromisoformat(t)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


def lanes(root=None, workflows=None):
    """[(lane, cron expression, interval minutes)] for every workflow that writes a lane health file."""
    root = root or ROOT
    out = []
    for path in sorted(glob.glob(os.path.join(root, '.github', 'workflows', '*.yml'))):
        text = open(path, encoding='utf-8', errors='replace').read()
        names = sorted(set(WRITER.findall(text)))
        if not names:
            continue
        crons = [next(x for x in m if x) for m in CRON.findall(text)]
        best = None
        for c in crons:
            iv = interval_minutes(c)
            if iv and (best is None or iv < best[1]):
                best = (c, iv)
        for name in names:
            out.append((name, best[0] if best else None, best[1] if best else None))
    return out


def audit(now, root=None, workflows=None):
    """(rows, failures). A row is one lane; a failure is a row whose age broke twice its own interval."""
    rows, failures = [], []
    for lane, cron, iv in lanes(root, workflows):
        path = os.path.join(root or ROOT, 'health', 'lanes', '%s.json' % lane)
        row = {'lane': lane, 'cron': cron, 'interval_minutes': iv, 'at': None, 'age_minutes': None,
               'limit_minutes': (2 * iv) if iv else None}
        if not os.path.exists(path):
            row['why'] = 'the workflow calls write_lane_health.py for this lane and no health file exists'
            failures.append(row)
            rows.append(row)
            continue
        try:
            doc = json.load(open(path, encoding='utf-8'))
        except (OSError, ValueError) as e:
            if path not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(path)
                print("WARN lane_health_age_guard: an input could not be read; nothing measured here, and the run continues")
            row['why'] = 'the health file cannot be read: %s' % e
            failures.append(row)
            rows.append(row)
            continue
        at = _parse(doc.get('at'))
        row['at'] = doc.get('at')
        if at is None:
            row['why'] = 'the health file carries no readable `at`'
            failures.append(row)
            rows.append(row)
            continue
        age = (now - at).total_seconds() / 60.0
        row['age_minutes'] = round(age, 1)
        if row['limit_minutes'] and age > row['limit_minutes']:
            row['why'] = 'older than twice its cron interval'
            failures.append(row)
        rows.append(row)
    return rows, failures


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--now', help='freeze the clock, as an ISO timestamp')
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    now = _parse(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    if now is None:
        print('the --now value cannot be read as a timestamp: %r' % (a.now,), file=sys.stderr)
        return 2
    rows, failures = audit(now, a.root)
    if a.json:
        print(json.dumps({'checked': len(rows), 'failed': len(failures), 'rows': rows}, ensure_ascii=False,
                         indent=1))
    else:
        for r in rows:
            if r['age_minutes'] is None:
                print('lane %-24s at %-22s limit %s - %s'
                      % (r['lane'], r['at'], ('%d min' % r['limit_minutes']) if r['limit_minutes'] else '-',
                         r.get('why') or 'no stamp'))
            else:
                print('lane %-24s at %-22s age %8.1f min  limit %s%s'
                      % (r['lane'], r['at'], r['age_minutes'],
                         ('%d min' % r['limit_minutes']) if r['limit_minutes'] else '-',
                         '  <-- FAILED: %s' % r['why'] if r.get('why') else ''))
        print('lane health: %d lane(s) checked, %d over twice their cron interval' % (len(rows), len(failures)))
    for r in failures:
        print('::error:: lane %s: %s (at %s, age %s min, limit %s min, cron %s)'
              % (r['lane'], r['why'], r['at'], r['age_minutes'], r['limit_minutes'], r['cron']))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
