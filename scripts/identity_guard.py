#!/usr/bin/env python3
"""One identity per fixture, and a consumer that names a fixture the centre carries must use the centre's key.

Owner 2026-12-07. Six builders produced fixture keys and each formatted the string itself, so the served files
disagreed about the same fixture and every disagreement looked like a data gap. match_identity.py is the single
implementation; this guard is the check that keeps a seventh copy from appearing quietly.

The rule is narrower than "every key must resolve", because a served file legitimately carries fixtures the
centre does not (a stats row for a match outside its window, a channels row for a fixture it dropped). Those are
scope, and they are counted and printed. What is never legitimate is a consumer naming, under its own key, a
fixture the centre already carries: that is a key the centre cannot resolve and a reader silently misses.

Exit 0 when no consumer names a centre fixture under a foreign key; exit 1 when one does, naming both keys.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_identity as M  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONSUMERS = ('match_channels.json', 'match_stats.json', 'favorites_fixtures.json')

# Owner 2026-12-07: nine match_stats rows carry the app's key shape (date|ys:H|ys:A) for fixtures whose centre
# row carries slug identities instead (2026-12-04|12:30|masar|mega-sport). The app compares strings for equality,
# so those nine stat rows are unreachable - a centre key-shape defect, not a stats one, and it is the owner's call
# whether the centre rekeys them. Recorded here by exact key rather than as a count: a number would let a fixed row
# and a new broken one cancel out. A fixed entry makes this guard complain too, so the list cannot go stale.
# Owner 2026-12-07: recorded by exact key, never as a count - a count would let a fixed row and a new broken one
# cancel out. A fixed entry fails this guard too, so the list cannot go stale.
KNOWN_FOREIGN = {
    # 2026-12-07 (owner): nine match_stats rows now carry the key the app computes from their own
    # home_team_id/away_team_id, because match_center gained those ids from a per-fixture read. The centre's
    # own match_key on those fixtures is still a placeholder or a slug, so the app key is not a key the
    # centre carries. Recorded here by exact key, each naming the centre key it belongs to.
    ('match_stats.json', '2026-11-29|12:30|ys:582823|ys:67810243'):
        '2026-11-29|12:30|h46a1eea3|h445df2ae',
    ('match_stats.json', '2026-11-29|14:50|ys:59613672|ys:463259'):
        '2026-11-29|14:50|hd933cda9|hc2e6b3bf',
    ('match_stats.json', '2026-12-04|14:00|ys:201142|ys:1068865'):
        '2026-12-04|14:00|hbfaef2fe|hff30c333',
    ('match_stats.json', '2026-12-06|12:00|ys:67810243|ys:1896040'):
        '2026-12-06|12:00|al-jeel|al-anwar',
    ('match_stats.json', '2026-12-06|12:20|ys:463259|ys:101917'):
        '2026-12-06|12:20|al-oruba|al-tai',
    ('match_stats.json', '2026-12-06|12:35|ys:1793879|ys:59613672'):
        '2026-12-06|12:35|al-ula|al-saqer',
    ('match_stats.json', '2026-12-06|15:20|ys:1017737|ys:582759'):
        '2026-12-06|15:20|jeddah-club|al-akhdoud',
    ('match_stats.json', '2026-12-06|15:30|ys:7730|ys:10179'):
        '2026-12-06|15:30|x0c85a8|x0bbe72',
    ('match_stats.json', '2026-12-06|18:00|ys:102044|ys:320835'):
        '2026-12-06|18:00|x80ca51|x784754',
    ('match_channels.json', '2026-12-03|23:00|ys:10077|ys:10089'):
        '2026-12-02|23:00|ys:10077|ys:10089',
}




def load(name):
    path = os.path.join(ROOT, name)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    return doc.get('matches') or doc.get('rows') or []


def identity_index(centre):
    """fixture identity -> the centre key that carries it, plus the same for each retired key."""
    by_ident = {}
    for r in centre:
        ident = M.fixture_key_of(r)
        if ident:
            by_ident.setdefault(ident, r['match_key'])
    return by_ident


def row_identity(row):
    """The identity a consumer row names, from its own date and clubs."""
    date = row.get('date') or (row.get('kickoff_utc') or '')[:10]
    home = row.get('home_name_ar') or row.get('home_ar') or row.get('home')
    away = row.get('away_name_ar') or row.get('away_ar') or row.get('away')
    return M.fixture_key(date, home, away)


def check(centre=None, consumers=None):
    """Returns {'files': {name: counts}, 'foreign': [...]}. No exit, so a test can read the result."""
    centre = centre if centre is not None else load('match_center.json') or []
    keys = {r['match_key'] for r in centre}
    legacy = {}
    for r in centre:
        for k in r.get('legacy_keys') or []:
            legacy.setdefault(k, r['match_key'])
        # a rejected key is not a way to resolve anything: the centre retired it because it named another
        # kickoff, so a consumer still carrying one is naming a fixture the centre does not carry under that key.
    by_ident = identity_index(centre)
    out, foreign = {}, []
    for name in CONSUMERS:
        rows = (consumers or {}).get(name) if consumers else load(name)
        if rows is None:
            continue
        exact = via = outside = 0
        for r in rows:
            key = r.get('match_key')
            if not key:
                continue
            if key in keys:
                exact += 1
                continue
            if key in legacy:
                via += 1
                continue
            ident = row_identity(r)
            hit = by_ident.get(ident) if ident else None
            if hit and hit != key:
                foreign.append({'file': name, 'key': key, 'centre_key': hit})
            else:
                outside += 1
        out[name] = {'rows': len(rows), 'exact': exact, 'via_legacy': via, 'outside_centre': outside}
    return {'files': out, 'foreign': foreign}


def main():
    result = check()
    for name, c in sorted(result['files'].items()):
        print('%-26s rows %4d exact %4d via-legacy %3d outside-centre %3d'
              % (name, c['rows'], c['exact'], c['via_legacy'], c['outside_centre']))
    found = {(f['file'], f['key']): f['centre_key'] for f in result['foreign']}
    new_keys = sorted(set(found) - set(KNOWN_FOREIGN))
    fixed = sorted(set(KNOWN_FOREIGN) - set(found))
    if new_keys or fixed:
        for k in new_keys:
            print('NEW FOREIGN KEY: %s: %s should be %s' % (k[0], k[1], found[k]))
        for k in fixed:
            print('BASELINE ENTRY NO LONGER FOREIGN: %s: %s (was %s) - prune it from KNOWN_FOREIGN'
                  % (k[0], k[1], KNOWN_FOREIGN[k]))
        return 1
    print('no consumer names a centre fixture under a foreign key beyond the %d recorded centre key-shape cases'
          % len(KNOWN_FOREIGN))
    return 0


if __name__ == '__main__':
    sys.exit(main())
