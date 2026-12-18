#!/usr/bin/env python3
"""Add one proven ys team id -> 365scores competitor id pair to ys_365_crosswalk.json.

Why this exists (parent 2026-12-18 15:32 Cairo): the builder pairs teams by an exact Arabic name vote at a
kickoff. When the two feeds spell a club differently the vote never fires, the team stays out of the crosswalk,
and every fixture with it on one side is refused by the worker's pin with `one_team_id` - the score of a live
match then publishes unverified for ever. Measured on the served live_ticks.json: ys:101623 was the only side of
a live fixture with no pair, and the 365 payload names the same club `مقاومت فجر سباسي` where our centre says
`فجر سيباسي`.

This is the narrow door for a pair read off the source by hand. It refuses to overwrite an existing different
mapping - a contradiction is a question, not an edit - and it recomputes the counts from the pairs it writes,
because a number that describes the file is derived from the file (parent 2026-12-18).

usage: add_a_crosswalk_pair.py --ys ys:101623 --c365 10196 --game 4891611 --read-at 2026-12-18T14:34Z \
           --why "..." [--write]
"""
import argparse
import datetime
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'ys_365_crosswalk.json')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def add(doc, ys, c365, game, read_at, why):
    """Return (doc, state) where state is added | already_present | conflict."""
    ys = ys if ys.startswith('ys:') else 'ys:' + ys
    c365 = str(c365)
    pairs = doc.setdefault('pairs', [])
    for p in pairs:
        if str(p.get('ys_id')) == ys:
            if str(p.get('c365')) == c365:
                return doc, 'already_present'
            return doc, 'conflict'
    pairs.append({
        'ys_id': ys,
        'c365': c365,
        'evidence': {
            'source': '365scores payload',
            'game_id': str(game) if game is not None else None,
            'read_at_utc': read_at,
            'because': why,
        },
        'votes': 0,
        'names': [],
    })
    st = doc.setdefault('stats', {})
    st['pairs'] = len(pairs)
    st['ys_ids'] = len({str(p.get('ys_id')) for p in pairs})
    st['c365_ids'] = len({str(p.get('c365')) for p in pairs})
    doc['generated_at'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return doc, 'added'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ys', required=True)
    ap.add_argument('--c365', required=True)
    ap.add_argument('--game')
    ap.add_argument('--read-at', required=True)
    ap.add_argument('--why', required=True)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--file', default=OUT)
    a = ap.parse_args()
    doc = load(a.file)
    doc, state = add(doc, a.ys, a.c365, a.game, a.read_at, a.why)
    print('%s %s -> %s' % (state, a.ys, a.c365))
    if state == 'conflict':
        print('refused: %s already maps to another competitor' % a.ys, file=sys.stderr)
        return 2
    if a.write and state == 'added':
        with open(a.file, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print('wrote %s (pairs %s)' % (a.file, doc['stats']['pairs']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
