#!/usr/bin/env python3
"""Write the athlete id on every goal row of every match_details document as a field of its own.

Owner 2026-12-13 (parent): the details screen draws the player's photo from `player_photo`, and the id sits inside
that path (`.../Athletes/100959`). Measured on the served documents (1,426 files, 2,071 goal rows): 23 rows carried
`player_id` as a field and 2,048 did not have the key at all, so a reader that wants to join a goal to a player has
to parse a URL, and a document written before 2026-12-12 has no field to read.

Three sources, in this order, and the row says which one answered:
  * the id the row already carries;
  * the events lane's `player_id` for the same fixture, side, minute and folded name (`match_events.json`);
  * the id inside `player_photo`, the same rule `player_identity_of` uses in the details builder.
A row with none of the three is written with `player_id: null` - a missing id is a fact, and an invented one is a
lie. Nothing else on the row is touched: not the name, not the minute, not the page, not the photo.

usage: materialise_goal_player_ids.py [--details-dir match_details] [--events match_events.json] [--write]
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

GOAL_TYPES = ('goal', 'penalty_goal', 'own_goal')
PHOTO_ID = re.compile(r'Athletes/(\d+)')


def events_index(path):
    """{(match_key, side, minute, folded name): player_id} from the events lane."""
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as fh:
        doc = json.load(fh)
    out = {}
    for row in doc.get('matches') or []:
        key = row.get('match_key')
        for e in row.get('events') or []:
            if str(e.get('type')) not in GOAL_TYPES or not e.get('player_id'):
                continue
            out[(key, e.get('team'), e.get('minute'), ar.key(e.get('player_ar') or ''))] = e['player_id']
    return out


def identity(goal, match_key, index):
    if goal.get('player_id'):
        return goal['player_id'], goal.get('player_id_source') or '365sports athleteId'
    hit = index.get((match_key, goal.get('team'), goal.get('minute'), ar.key(goal.get('player_ar') or '')))
    if hit:
        return hit, 'match_events.json player_id'
    m = PHOTO_ID.search(str(goal.get('player_photo') or ''))
    if m:
        return m.group(1), '365sports photo path'
    return None, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--details-dir', default='match_details')
    ap.add_argument('--events', default='match_events.json')
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    index = events_index(a.events)
    counts = {'docs': 0, 'docs_changed': 0, 'goals': 0, 'key_added': 0, 'value_added': 0,
              'with_value': 0, 'without': 0, 'from_events': 0, 'from_photo': 0}
    for name in sorted(os.listdir(a.details_dir)):
        if not name.endswith('.json'):
            continue
        path = os.path.join(a.details_dir, name)
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        counts['docs'] += 1
        goals = doc.get('goals') or []
        if not goals:
            continue
        changed = False
        for g in goals:
            counts['goals'] += 1
            had = 'player_id' in g
            pid, src = identity(g, doc.get('match_key'), index)
            if not had:
                counts['key_added'] += 1
            if pid:
                counts['with_value'] += 1
                if not g.get('player_id'):
                    counts['value_added'] += 1
                    counts['from_events' if src == 'match_events.json player_id' else 'from_photo'] += 1
            else:
                counts['without'] += 1
            if g.get('player_id') != pid or g.get('player_id_source') != src or not had:
                changed = True
            g['player_id'] = pid
            g['player_id_source'] = src
        if changed:
            counts['docs_changed'] += 1
            if a.write:
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
    print(json.dumps(counts, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
