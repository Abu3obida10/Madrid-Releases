#!/usr/bin/env python3
"""The centre's marker must move while the lane is building, or the commits are noise.

Owner 2026-12-18 (parent 10:24 EET). The last 25 commits that touched `match_center.json` showed two frozen stretches:

    03:55 -> 06:36   generated_utc stayed 03:49:13Z   (2 h 46 min)
    00:43 -> 02:11   a gap of 88 minutes, three commits on one stamp

Measured on origin/main, the six commits inside the first stretch (04:23, 05:00, 05:24, 06:01, 06:19, 06:24) are all
`live: commentator_ar refresh` - the commentator lane committing a copy of the centre it never rebuilt, which is the
second-writer defect fixed at `b026cb78`. Since 06:36 every commit that touches the file is the centre lane's own and
the stamp moves every cycle (06:36, 06:51, 07:07, 07:24, 07:38, 07:53, 08:08).

Two facts, two fields, and they are measured apart:

  * `last_read_at` - the lane looked. It is excluded from the body comparison (`feed_stamp` strips
    `READ_CLOCK_FIELDS`), so it moves on every write without moving the marker.
  * `generated_utc` - the rows moved. It is the marker, and it only moves when the content does.

This guard is the second measurement: the lane ran (`health/centre_build_outcome.json` says when) and the marker did
not move in that window, so the screen is showing data nobody refreshed. It names both stamps and the gap, and the
number of rows whose kickoff is within three hours - a frozen marker during a quiet night is a different fact from a
frozen marker while twelve matches are in play, and the reader should see which one this is.

usage: guard_the_centre_marker_is_not_frozen.py [--max-frozen-min 20] [--centre match_center.json]
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

IN_PLAY_HOURS = 3.0


def _t(value):
    try:
        return dt.datetime.strptime(str(value).strip()[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def rows_in_play(doc, now, hours=IN_PLAY_HOURS):
    """How many rows have a kickoff within `hours` of now - the difference between a quiet night and a frozen day."""
    n = 0
    for row in (doc or {}).get('matches') or []:
        ko = _t((row or {}).get('kickoff_utc'))
        if ko is not None and abs((now - ko).total_seconds()) <= hours * 3600:
            n += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--outcome', default=os.path.join(ROOT, 'health', 'centre_build_outcome.json'))
    ap.add_argument('--max-frozen-min', type=float, default=20.0)
    a = ap.parse_args(argv)
    try:
        with open(a.centre, encoding='utf-8') as fh:
            centre = json.load(fh)
    except (OSError, ValueError) as e:
        print('::error::centre marker guard: %s could not be read (%r) - a file that cannot be checked is not a pass'
              % (a.centre, e))
        return 1
    try:
        with open(a.outcome, encoding='utf-8') as fh:
            outcome = json.load(fh)
    except (OSError, ValueError):
        outcome = {}
    now = dt.datetime.now(dt.timezone.utc)
    marker = _t(centre.get('generated_utc'))
    read_at = _t(centre.get('last_read_at'))
    built = _t((outcome or {}).get('at'))
    if marker is None:
        print('::error::centre marker guard: the centre carries no readable generated_utc')
        return 1
    marker_age = (now - marker).total_seconds() / 60.0
    lane_recent = built is not None and (now - built).total_seconds() / 60.0 <= a.max_frozen_min
    if marker_age <= a.max_frozen_min or not lane_recent:
        print('centre marker: generated_utc %s (%.1f min old), last_read_at %s, build at %s - not frozen'
              % (centre.get('generated_utc'), marker_age, centre.get('last_read_at'),
                 (outcome or {}).get('at')))
        return 0
    play = rows_in_play(centre, now)
    gap = (built - marker).total_seconds() / 60.0 if built else None
    print('::error::centre marker guard: the lane built at %s but generated_utc is still %s - %.1f minutes frozen '
          '(%s rows with a kickoff within %.0f h, last_read_at %s). The commits in that window say the file was '
          'published; the marker says nothing in it moved.'
          % ((outcome or {}).get('at'), centre.get('generated_utc'), marker_age, play, IN_PLAY_HOURS,
             centre.get('last_read_at')))
    if gap is not None:
        print('::error::centre marker guard: build stamp - marker = %.1f minutes' % gap)
    return 1


if __name__ == '__main__':
    sys.exit(main())
