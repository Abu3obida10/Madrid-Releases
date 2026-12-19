#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""One-time: name the unnamed published goals from match_center, through the lane's own function.

2026-12-12 (parent): 62 of the 803 goals on the served match_live.json were published as
"هدف <team>" because the 365 payload carried no name for them. The lane now asks match_center
next (goal_name_sources.fill_from_match_centre), but that runs on a live tick, and the served
file is only rebuilt on one - the lane is paused until the next kickoff. So the same function
is run once, here, over the rows that are already published.

This module is a shape adapter and nothing else. `fill_from_match_centre` reads a tick
document (`lane['matches'][key]['events']`) and writes `player_name` / `name_source` onto the
event; the served file carries `rows[].goals[]` with `player_ar`. So this builds the tick
shape out of the published rows, calls that function unchanged - the same side test, the same
CENTRE_MINUTE_TOLERANCE, the same refusal of two candidates in the window - and writes back
only `player_ar` and `name_source`.

Rules this holds to, all of them the parent's:
  * a goal that already carries a name is handed to the function as named, so the function's own
    rule skips it, and its fields are never written back;
  * no name and no reason is invented: a goal the function cannot name keeps "هدف <team>";
  * the file is written through save_feed with the lane's own body filter, so updated_at moves
    for a content change and the read clock keeps its meaning;
  * a goal named from the centre carries no missing-name reason: name_missing_reason goes to null
    on those goals, because the shape contract says a named goal has no reason to give;
  * the full document is compared before and after, and the run refuses to write when any field
    other than player_ar / name_source / name_missing_reason moved.

Measured on the served file at 2026-12-12T09:00Z: 803 goals, 62 unnamed, strict matching fills
15, 47 remain. The lane's own measurement was 17 on the tick shape: the published row's minute
is not always the tick's minute, and a minute that lands two candidates inside the window is
refused rather than guessed. 15 is the number this file supports.

    python3 scripts/backfill_goal_names_from_centre.py            # report only
    python3 scripts/backfill_goal_names_from_centre.py --write
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import goal_name_sources as G  # noqa: E402
import lane_guard  # noqa: E402
import player_names_rule as names_rule  # noqa: E402
from feed_stamp import save_feed  # noqa: E402

ROOT = os.path.dirname(HERE)
LIVE = os.path.join(ROOT, 'match_live.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
FALLBACK = 'هدف '
WRITABLE = ('player_ar', 'name_source', 'name_missing_reason')


def is_unnamed(goal):
    """A goal the lane could not name carries the team fallback in the name field, not a null."""
    name = goal.get('player_ar')
    return isinstance(name, str) and name.startswith(FALLBACK)


def changed_fields(before, after):
    """{field: count} for every field that differs between two goal documents, at the goal level."""
    out = {}
    rows_a = before.get('rows') or []
    rows_b = after.get('rows') or []
    if len(rows_a) != len(rows_b):
        out['__rows__'] = abs(len(rows_a) - len(rows_b))
        return out
    for ra, rb in zip(rows_a, rows_b):
        ga, gb = ra.get('goals') or [], rb.get('goals') or []
        if len(ga) != len(gb):
            out['__goals__'] = abs(len(ga) - len(gb))
            continue
        for a, b in zip(ga, gb):
            for k in set(a) | set(b):
                if a.get(k) != b.get(k):
                    out[k] = out.get(k, 0) + 1
    return out


def build_tick_shape(live):
    """(tick document, {(key, i): published goal}) from the served rows.

    A named goal is handed to the function already carrying its name, so the function's own
    'has a name' rule is what protects it - not a second copy of that rule here.
    """
    tick, index = {'matches': {}}, {}
    for row in live.get('rows') or []:
        key = row.get('match_key') or row.get('key')
        if not key:
            continue
        events = []
        for i, goal in enumerate(row.get('goals') or []):
            ev = {'type': 'goal', 'team': goal.get('team'), 'minute': goal.get('minute')}
            if not is_unnamed(goal):
                ev['player_name'] = goal.get('player_ar')
            events.append(ev)
            index[(key, i)] = goal
        tick['matches'][key] = {'events': events}
    return tick, index


def main(argv=None):
    write = '--write' in (argv if argv is not None else sys.argv[1:])
    with open(LIVE, encoding='utf-8') as fh:
        live = json.load(fh)
    with open(CENTRE, encoding='utf-8') as fh:
        centre = json.load(fh)

    goals = [g for r in (live.get('rows') or []) for g in (r.get('goals') or [])]
    unnamed = [g for g in goals if is_unnamed(g)]
    before = json.loads(json.dumps(live))

    tick, index = build_tick_shape(live)
    filled = G.fill_from_match_centre(tick, centre, arabic=names_rule.arabic_from_map)

    rows_changed, fields = set(), {}
    for (key, i), goal in index.items():
        ev = tick['matches'][key]['events'][i]
        if ev.get('name_source') != 'match_center':
            continue
        new = {'player_ar': ev.get('player_name'), 'name_source': 'match_center'}
        for field, value in new.items():
            if goal.get(field) != value:
                goal[field] = value
                fields[field] = fields.get(field, 0) + 1
                rows_changed.add(key)

    # 2026-12-12 (parent): a goal that carries a name carries no missing-name reason. The shape contract says
    # name_missing_reason is null when the name is there, and a row that says "the name is missing and nothing
    # recorded why" while it shows a name is a row lying about itself. Same contract as the pass above, not a
    # second rule: this only clears the reason on the goals named from the centre.
    reason_cleared = 0
    for row in live.get('rows') or []:
        for goal in row.get('goals') or []:
            if goal.get('name_source') == 'match_center' and goal.get('name_missing_reason') is not None:
                goal['name_missing_reason'] = None
                reason_cleared += 1

    after = json.loads(json.dumps(live))
    moved = changed_fields(before, after)
    outside = {k: v for k, v in moved.items() if k not in WRITABLE}
    print('goals %d | unnamed %d | filled by the centre %d | rows changed %d'
          % (len(goals), len(unnamed), filled, len(rows_changed)))
    print('fields changed: %s' % json.dumps(moved, ensure_ascii=False, sort_keys=True))
    print('name_missing_reason cleared on %d goal(s) named from the centre' % reason_cleared)
    if outside:
        print('REFUSED: fields outside %s moved: %s - nothing written'
              % (list(WRITABLE), json.dumps(outside, ensure_ascii=False)))
        return 3
    if not moved:
        print('nothing to write: no goal was renamed')
        return 0
    if not write:
        print('report only (pass --write to publish)')
        return 0
    changed, marker = save_feed(LIVE, live, content=lane_guard.strip_reads)
    print('written %s | changed %s | marker %s' % (os.path.relpath(LIVE, ROOT), changed, marker))
    return 0


if __name__ == '__main__':
    sys.exit(main())
