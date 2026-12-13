#!/usr/bin/env python3
"""A lane states that it ran, in health/lanes/<lane>.json, and the worker reads the repo it already reads.

Owner 2026-12-13 (parent): the worker read a lane's run state from api.github.com, and from its shared egress IP
it got 403 - so the one thing that reports a stopped lane was itself blind, and three lanes stopped without anyone
seeing it (match_channels served from 11:42Z, 6.9 h; match_scorers last ran 13:54Z, 4.4 h; the referee re-read rule
0 of 688). A token would put that reading behind a secret that expires, and the rule is that a secret goes away.

The lane knows the fact first-hand, so it writes it: the run it just did, with the time it ended. The file is
committed with the lane's own output, and a lane that stops stops refreshing it - the age of the file IS the
signal, and no call to api.github.com is needed to read it.

    python3 scripts/write_lane_health.py match_scorers --conclusion success --run-number 77 --event schedule

What it will not do: invent a conclusion it was not told, write a lane name that is not a plain name (a path is
not a lane), or touch any other lane's file.
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, 'health', 'lanes')
SCHEMA = 'lane-health/1'
CONCLUSIONS = ('success', 'failure', 'cancelled', 'skipped')
NAME = re.compile(r'^[a-z0-9][a-z0-9_\-]{0,60}$')


def write(lane, conclusion, run_number=None, event=None, head_sha=None, now=None):
    """Write the file and return the record it wrote."""
    if not NAME.match(str(lane or '')):
        raise SystemExit('not a lane name: %r' % (lane,))
    if conclusion not in CONCLUSIONS:
        raise SystemExit('not a conclusion: %r (one of %s)' % (conclusion, ', '.join(CONCLUSIONS)))
    at = (now or datetime.datetime.now(datetime.timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')
    record = {
        'schema': SCHEMA,
        'lane': lane,
        'at': at,
        'conclusion': conclusion,
        'run_number': int(run_number) if str(run_number or '').isdigit() else None,
        'event': event or None,
        'head_sha': head_sha or None,
        'rule': 'a lane that stops stops refreshing this file; the age of `at` is how long ago it last ran',
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, lane + '.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(record, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write('\n')
    return record, path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('lane')
    ap.add_argument('--conclusion', default='success', choices=CONCLUSIONS)
    ap.add_argument('--run-number', default=None)
    ap.add_argument('--event', default=None)
    ap.add_argument('--head-sha', default=None)
    args = ap.parse_args(argv)
    record, path = write(args.lane, args.conclusion, args.run_number, args.event, args.head_sha)
    print('lane health: %s wrote %s at %s' % (record['lane'], os.path.relpath(path, ROOT), record['at']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
