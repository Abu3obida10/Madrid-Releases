#!/usr/bin/env python3
"""Build ys_365_crosswalk.json once a day, from a lane that actually runs.

Owner 2026-12-16 16:26 (parent): "any new lane must be added to a lane that actually runs, not to a file with a
`schedule` in it - `schedule` in the YAML is not proof the lane runs; the proof is a run."

Measured before the move: refresh-crosswalk.yml is `state: active`, its path is .github/workflows/refresh-crosswalk.yml,
it was registered 2026-12-16T14:14:03+02:00 (12:14:03Z), its cron is '17 * * * *', and two opportunities passed
(13:17Z, 14:17Z) with zero scheduled runs. The repository schedules other workflows fine (event=schedule total_count
2500, served-vs-committed-full at 13:54:14Z), and live-lane-mirror runs by workflow_dispatch from the worker, not by
its own cron. 71 workflows in the repo; the scheduler drops runs under load, and the answer is not to wait for it.

The gate is the file's own generated_at: built today (UTC) means this is a no-op, so the cron that stays in place can
only be a bonus, never a second build. The build itself is the lane's own command - --write --days 1 --merge-existing,
two fetches instead of fifty-three, and main() never reads its own output so a cheap cadence would otherwise replace
393 pairs with what one day proves.

Usage: refresh_crosswalk_once_a_day.py [--root DIR] [--force] [--now ISO]
Exit: 0 when it built, when it found the file already built today, or when the build failed (the freshness guard is
what goes red); 2 when the file cannot be read and --force was not given, because a gate that cannot read its own
clock must not silently rebuild or silently skip.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = 'ys_365_crosswalk.json'


def built_on(path):
    """The UTC day the file says it was built, or None when it does not say."""
    try:
        doc = json.load(open(path, encoding='utf8'))
    except (OSError, ValueError):
        return None
    raw = str(doc.get('generated_at') or '')
    try:
        return dt.datetime.strptime(raw[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None


def four_numbers(path):
    try:
        stats = json.load(open(path, encoding='utf8')).get('stats') or {}
    except (OSError, ValueError):
        return {}
    return {k: stats.get(k, 'absent') for k in ('pairs', 'carried', 'carried_dropped', 'rejected')}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--force', action='store_true', help='build even when the file says it was built today')
    ap.add_argument('--now', default=None, help='ISO UTC instant, for a test that must not read the real clock')
    a = ap.parse_args(argv)
    now = dt.datetime.strptime(a.now, '%Y-%m-%dT%H:%M:%SZ') if a.now else dt.datetime.utcnow()
    path = os.path.join(a.root, FILE)

    was = built_on(path)
    if was is None and not a.force:
        print('crosswalk: %s is missing or carries no readable generated_at, so the gate cannot say it was built '
              'today - not building blind, and the freshness guard is what reports it' % FILE)
        return 2
    if was is not None and was.date() == now.date() and not a.force:
        print('crosswalk: already built today, generated_at %s - nothing to do'
              % was.strftime('%Y-%m-%dT%H:%M:%SZ'))
        return 0

    cmd = [sys.executable, os.path.join(a.root, 'scripts', 'build_ys_365_crosswalk.py'),
           '--write', '--days', '1', '--merge-existing']
    print('crosswalk: building (%s)' % ' '.join(cmd[1:]))
    rc = subprocess.call(cmd, cwd=a.root)
    nums = four_numbers(path)
    print('crosswalk: pairs %s | carried %s | carried_dropped %s | rejected %s'
          % (nums.get('pairs'), nums.get('carried'), nums.get('carried_dropped'), nums.get('rejected')))
    if rc != 0:
        print('crosswalk: the builder exited %d; the file was not carried forward and the freshness guard will say so'
              % rc)
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
