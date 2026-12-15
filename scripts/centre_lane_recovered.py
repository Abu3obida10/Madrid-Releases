"""The lane was late when the run started: did this run publish a newer centre, or not.

Owner 2026-12-15 (parent 18:47 Cairo). `centre_lane_is_not_late.py` used to fail before the rebuild step, so a late
lane refused to build and stayed late - late, refuse, later. It now records its verdict (`--record`) and this script
makes the decision at the end of the run, on the file the run publishes:

  * nothing to recover when the verdict says the lane was not late - the guard's own failure is kept for a caller that
    does not record;
  * when it WAS late, the run passes only if `origin/main`'s copy of the file is newer than the stamp the guard saw.

The reference is the published file, not `/debug`: the worker reads the file and lags it, so a guard measuring
`/debug` would fail a run that published correctly.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys


def stamp_of(path='match_center.json'):
    """`updated_at` of the file as this checkout carries it (the rebuild step resets to origin/main)."""
    with open(path, encoding='utf-8') as fh:
        return (json.load(fh) or {}).get('updated_at')


def parse(ts):
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    except ValueError:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--verdict', default='data/centre_lane_verdict.json')
    ap.add_argument('--file', default='match_center.json')
    a = ap.parse_args(argv)
    if not os.path.exists(a.verdict):
        print('CENTRE LANE: no verdict recorded by the late guard - nothing to recover')
        return 0
    with open(a.verdict, encoding='utf-8') as fh:
        v = json.load(fh)
    if not v.get('late'):
        print('CENTRE LANE: the lane was not late when this run started (%s)' % v.get('state'))
        return 0
    now_stamp = stamp_of(a.file)
    was, is_now = parse(v.get('stamp')), parse(now_stamp)
    if is_now is None:
        print('::error::CENTRE LANE: %s carries no updated_at - the run cannot show it published' % a.file)
        return 1
    if was is not None and is_now <= was:
        print('::error::CENTRE LANE: the lane was late at %s and this run published nothing newer (%s) - the file the '
              'app reads is still late' % (v.get('stamp'), now_stamp))
        return 1
    print('CENTRE LANE: the lane was late at %s and this run published %s' % (v.get('stamp'), now_stamp))
    return 0


if __name__ == '__main__':
    sys.exit(main())
