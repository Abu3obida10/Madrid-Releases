#!/usr/bin/env python3
"""The goals of every match the centre knows, in one small file the app can read beside it.

Owner 2026-12-15 (parent 00:45 Cairo): the centre published 1230 goals inside a 10 MB file nobody reads, and the served
document - slim and full alike - carried `with_goals = 0`. The app reads what is served, so the work was not connected.
This writes `match_goals.json` on its own, small and cacheable:

    {"schema": 1, "generated_utc": "<ISO>", "goals": {"<match_key>": [{"minute", "team", "player", "type", "source"}]}}

Rules, all of them the parent's:
  * `team` is "home" or "away" and is required - it is what puts a goal under the right team;
  * `player` is the Arabic name or null. A name is never invented: a goal whose page named nobody keeps null;
  * `type` is goal / pen / own / disallowed, so a disallowed goal is published and still not counted in the score;
  * `source` says where the name came from, or null;
  * every centre row that has goals, not only the followed ones.

    python3 scripts/build_match_goals.py            # report only
    python3 scripts/build_match_goals.py --write
"""
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DETAILS = os.path.join(ROOT, 'match_details')
OUT = os.path.join(ROOT, 'match_goals.json')

TYPE_MAP = {'goal': 'goal', 'penalty': 'pen', 'pen': 'pen', 'own_goal': 'own', 'own': 'own',
            'goal_disallowed': 'disallowed', 'disallowed': 'disallowed', 'cancelled': 'disallowed'}


def goals_of(detail):
    """The goals one detail document states, in the published shape. Nothing is invented here."""
    out = []
    for g in (detail.get('goals') or []):
        if not isinstance(g, dict):
            continue
        team = str(g.get('team') or '').strip().lower()
        if team not in ('home', 'away'):
            continue                      # a goal with no side cannot be put under a team, so it is not published
        minute = g.get('minute')
        if isinstance(minute, bool) or not isinstance(minute, int):
            minute = None
        name = str(g.get('player_ar') or '').strip() or None
        out.append({'minute': minute, 'team': team, 'player': name,
                    'type': TYPE_MAP.get(str(g.get('type') or 'goal').strip().lower(), 'goal'),
                    'source': ('match_details' if name else None)})
    out.sort(key=lambda x: (x['minute'] is None, x['minute'] or 0))
    return out


def build(now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    goals = {}
    try:
        names = sorted(os.listdir(DETAILS))
    except OSError:
        names = []
    for fn in names:
        if not fn.endswith('.json') or fn == 'index.json':
            continue
        try:
            with open(os.path.join(DETAILS, fn), encoding='utf-8') as fh:
                one = json.load(fh)
        except (ValueError, OSError):
            continue
        if not isinstance(one, dict):
            continue
        key = str(one.get('match_key') or '').strip()
        if not key:
            continue
        gs = goals_of(one)
        if gs:
            goals[key] = gs
    return {'schema': 1, 'generated_utc': now.isoformat().replace('+00:00', 'Z'), 'goals': goals}


def main(argv):
    doc = build()
    body = json.dumps(doc, ensure_ascii=False, separators=(',', ':'))
    named = sum(1 for gs in doc['goals'].values() for g in gs if g['player'])
    total = sum(len(gs) for gs in doc['goals'].values())
    print('match_goals: %d match(es) · %d goal(s) · %d named · %d bytes'
          % (len(doc['goals']), total, named, len(body.encode('utf-8'))))
    if '--write' in argv:
        with open(OUT, 'w', encoding='utf-8') as fh:
            fh.write(body)
            fh.write('\n')
        print('wrote %s' % os.path.relpath(OUT, ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
