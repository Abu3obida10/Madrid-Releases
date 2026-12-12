#!/usr/bin/env python3
"""Which fixtures are close enough to kickoff that their XI can change within the next quarter of an hour.

Owner 2026-12-07 (parent): the details lane fires about every 75 minutes in practice, not every 30, and an XI
lands 44-49 minutes before kickoff - باختاكور v تراكتور got both sides confirmed 49 minutes before, and the Saudi
fixture at 15:40 flipped from predicted to confirmed 44 minutes before. A 75-minute cycle therefore rebuilds the
day shard after the match has started, or not at all. This is the gate a light 15-minute lane asks before it does
any work at all: the fixtures whose kickoff is inside the window around now, read from the served fixture list.

No fixture inside the window is a quiet exit, not a failure and not an empty rebuild: the lane prints one line and
stops before it reads anything.

usage: lineups_near_kickoff.py [--hours 3] [--now 2026-12-07T12:00:00Z] [--keys PATH] [--github-output PATH]
                               [--max 12] [--center PATH]
prints: count=N and one line per fixture with its minutes to kickoff
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTER = os.path.join(ROOT, 'match_center.json')
CLOSED = {'postponed', 'cancelled', 'canceled', 'abandoned'}


def parse_now(argv):
    if '--now' in argv:
        raw = argv[argv.index('--now') + 1].replace('Z', '')
        return dt.datetime.fromisoformat(raw)
    return dt.datetime.utcnow()


def arg(argv, name, default=None):
    if name in argv:
        return argv[argv.index(name) + 1]
    return default


def near_kickoff(rows, now, hours):
    """Fixtures whose kickoff is inside the window around now, soonest first."""
    edge = dt.timedelta(hours=hours)
    out = []
    for r in rows:
        if str(r.get('status') or '').strip().lower() in CLOSED:
            continue
        ko = r.get('kickoff_utc')
        if not ko:
            continue
        try:
            when = dt.datetime.fromisoformat(str(ko).replace('Z', ''))
        except ValueError:
            continue
        delta = when - now
        if abs(delta) <= edge:
            out.append((when, r.get('match_key'), delta))
    out.sort()
    return out


def main(argv):
    hours = float(arg(argv, '--hours', 3))
    cap = int(arg(argv, '--max', 12))
    center = arg(argv, '--center', CENTER)
    now = parse_now(argv)
    gh = arg(argv, '--github-output')
    if gh:
        # Owner 2026-12-08 (parent): the lineup lane opens on `steps.gate.outputs.count != '0'`, and an output this
        # script never wrote is the empty string, which is not '0'. Zero goes in first and the real count overwrites
        # it at the end, so every path that does not finish counting leaves the gate closed instead of open.
        with open(gh, 'a', encoding='utf-8') as f:
            f.write('count=0\n')
    rows = json.load(open(center, encoding='utf-8')).get('matches') or []
    # 2026-12-12 (parent): the cap was applied before anything was counted, so the log said
    # "fixtures inside 12 hours: 40" whether 40 were inside or 400, and the number the cap threw away was the one
    # number that explains a fixture near kickoff nobody read. Measured on this lane: expected_lineups.json went
    # 13:52:13 -> 14:18:18 with a fixture kicking off at 15:00, and no log line said whether that fixture was
    # inside the window and cut, or never inside it at all. Three numbers now, every fire: inside the window,
    # into the queue, cut by the cap. The cut ones are the farthest from now, because the window is sorted by
    # distance to kickoff.
    inside = near_kickoff(rows, now, hours)
    near = inside[:cap]
    cut = len(inside) - len(near)
    keys = [k for _w, k, _d in near if k]
    path = arg(argv, '--keys')
    if path:
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(keys) + ('\n' if keys else ''))
    if gh:
        with open(gh, 'a', encoding='utf-8') as f:
            f.write('count=%d\n' % len(keys))
    print('fixtures inside %g hours of kickoff at %s: %d inside, %d in the queue (cap %d), %d cut by the cap'
          % (hours, now.strftime('%Y-%m-%dT%H:%M:%SZ'), len(inside), len(near), cap, cut))
    for when, key, delta in near:
        mins = int(delta.total_seconds() // 60)
        print('  %-40s kickoff %s  %+d min' % (key, when.strftime('%Y-%m-%dT%H:%M:%SZ'), mins))
    print('count=%d' % len(keys))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
