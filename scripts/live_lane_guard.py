#!/usr/bin/env python3
"""Decide whether the live lane is standing still while a match is in play.

Owner 2026-12-08 (parent): the mirror's guard read `last_poll_utc` and `age_s` out of live_ticks.json itself. On
2026-12-08 the served file had not been rewritten since 23:13Z and still carried `paused: false`, `age_s: 1` and
`last_poll_utc: 23:13:45Z`, so the guard read the file's own opinion of itself and went green for five hours. A file
grading its own freshness is worse than no check.

The rule here, in one line: **the age is measured from when the file was last written, never from a field inside it.**
The write time is the file's mtime, and on a checkout the commit time of the file in git, whichever is later - both
are facts about the write, and neither can be set by the document.

Exit 0 when the lane is fine or when nothing is in play, 1 when a match is in play and the file has stopped moving.
"""
import datetime as dt
import json
import os
import subprocess
import sys

TOLERANCE_S = 300
# fields inside live_ticks.json that describe the lane. They are reported for a human, and they are never the age:
# the file cannot be its own clock.
REPORTED_ONLY = ('age_s', 'stale_ms', 'last_poll_utc', 'generated_utc')


def age_seconds(path, now=None):
    """Seconds since the file was last written, from its mtime and its last commit, whichever is later."""
    now = now or dt.datetime.now(dt.timezone.utc)
    ages = []
    try:
        ages.append((now - dt.datetime.fromtimestamp(os.path.getmtime(path), dt.timezone.utc)).total_seconds())
    except OSError:
        return None
    try:
        out = subprocess.run(['git', 'log', '-1', '--format=%cI', '--', os.path.basename(path)],
                             cwd=os.path.dirname(os.path.abspath(path)),
                             capture_output=True, text=True, timeout=20)
        if out.returncode == 0 and out.stdout.strip():
            at = dt.datetime.fromisoformat(out.stdout.strip())
            ages.append((now - at).total_seconds())
    except Exception:
        pass
    return min(ages)


def verdict(age_s, in_play, tolerance=TOLERANCE_S):
    """(ok, message). A stale file is only a failure while a match is in play; a quiet lane is doing its job."""
    if age_s is None:
        return False, 'live_ticks.json has no readable write time, so this run cannot say whether it is moving'
    if not in_play:
        return True, ('no match is in play, so live_ticks.json standing still is correct (%.0f s since its last '
                      'write)' % age_s)
    if age_s > tolerance:
        return False, ('a match is in play and live_ticks.json has not been written for %.0f s (tolerance %d s)'
                       % (age_s, tolerance))
    return True, 'a match is in play and live_ticks.json was written %.0f s ago' % age_s


LIVE_STATUSES = ('LIVE', 'HT', 'live', 'ht', 'live_et', 'live_pens')
OVER_STATUSES = ('finished', 'FT', 'ft', 'postponed', 'cancelled', 'canceled', 'abandoned')
# A row is in play if its kickoff is inside this window around now and the row is not over: 150 minutes back for a
# match being played, and 120 minutes ahead because a lane that has stopped writing that close to a kickoff is a lane
# that will miss the match (owner 2026-12-08 12:35Z, case A: a four-hour-old file with a kickoff 30 minutes away is red).
PLAY_WINDOW_MIN = 150
KICKOFF_SOON_MIN = 120


def _started_and_not_over(m, now):
    """True for a row whose kickoff is inside the play window (behind) or the kickoff window (ahead), not over.

    Owner 2026-12-08 (parent 12:35Z): in_play() asked only the row's status. A preseeded row has no status and the
    centre carries no LIVE row until the lane ticks, so with the lane standing still the guard saw nothing in play
    and passed four hours of silence. A kickoff is a fact about the fixture, not the file's opinion of itself.
    """
    st = str(m.get('status') or '')
    if st in OVER_STATUSES:
        return False
    try:
        k = dt.datetime.fromisoformat(str(m.get('kickoff_utc') or '').replace('Z', '+00:00'))
    except ValueError:
        return False
    if k.tzinfo is None:
        return False
    delta = (now - k).total_seconds()
    return -KICKOFF_SOON_MIN * 60 <= delta < PLAY_WINDOW_MIN * 60


def in_play(root, now=None):
    """The match keys whose own status says a match is being played right now.

    Owner 2026-12-08 (parent): the first version of this guard asked the file's `paused` flag whether a match was in
    play, which is the same mistake one level up - `paused: false` is a field the document writes about itself, and a
    five-hour-old snapshot carries it forever. A quiet Tuesday morning then reads as "a match is in play" and the
    guard cries wolf. In play is decided by a row's status, or by a kickoff that has passed with the match not over, never by the document's own flags.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    keys = []
    for name in ('match_center.json', 'live_ticks.json', 'match_live.json'):
        try:
            with open(os.path.join(root, name), encoding='utf8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        rows = doc.get('matches') or doc.get('rows') or {}
        items = [(r.get('match_key'), r) for r in rows] if isinstance(rows, list) else list(rows.items())
        for k, m in items:
            if not isinstance(m, dict):
                continue
            key = k or m.get('match_key')
            if (str(m.get('status') or '') in LIVE_STATUSES or _started_and_not_over(m, now)) and key not in keys:
                keys.append(key)
    return keys


def main(argv=None):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, 'live_ticks.json')
    doc = {}
    try:
        with open(path, encoding='utf8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        print('::error::live_lane_guard cannot read live_ticks.json (%s)' % e)
        return 1
    playing = in_play(root)
    ok, msg = verdict(age_seconds(path), bool(playing))
    if playing:
        print('  in play by status: %s' % ', '.join(str(k) for k in playing[:6]))
    print('%s: %s' % ('live-lane' if ok else '::error::live-lane', msg))
    print('  reported, not used: %s' % ', '.join('%s=%s' % (k, doc.get(k)) for k in REPORTED_ONLY if k in doc))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
