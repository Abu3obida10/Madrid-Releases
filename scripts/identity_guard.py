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
KNOWN_FOREIGN = {
    ('match_stats.json', '2026-12-04|12:30|ys:1786755|ys:2097026'): '2026-12-04|12:30|masar|mega-sport',
    ('match_stats.json', '2026-12-05|16:00|ys:101667|ys:102049'): '2026-12-05|16:00|xce514a|xbff703',
    ('match_stats.json', '2026-12-06|13:00|ys:102104|ys:405958'): '2026-12-06|13:00|xca3c15|x922f62',
    ('match_stats.json', '2026-12-06|13:00|ys:102109|ys:102105'): '2026-12-06|13:00|xe2c2d6|x9a4fd0',
    ('match_stats.json', '2026-12-06|13:00|ys:316413|ys:102107'): '2026-12-06|13:00|x445bde|x28a0d2',
    ('match_stats.json', '2026-12-06|13:00|ys:9931|ys:9777'): '2026-12-06|13:00|x530e34|x0f0753',
    ('match_stats.json', '2026-12-06|16:00|ys:950070|ys:102050'): '2026-12-06|16:00|x98f117|x29e774',
    ('match_stats.json', '2026-12-06|18:00|ys:101630|ys:1531341'): '2026-12-06|18:00|x74dea5|xb61d53',
    ('match_stats.json', '2026-12-06|20:00|ys:102036|ys:316657'): '2026-12-06|20:00|xcf27ad|xb2e0c1',
    # أولمبياكوس x أيك أثينا: the centre carries it at 2026-12-05 18:00 and both lanes keep the 12-23 date they
    # read from the source. A date disagreement, not a key-format one, and it is the owner's call which is right.
    ('match_channels.json', '2026-12-23|18:00|ys:8638|ys:8563'): '2026-12-05|18:00|ys:8638|ys:8563',
    ('match_stats.json', '2026-12-23|18:00|ys:8638|ys:8563'): '2026-12-05|18:00|ys:8638|ys:8563',
    # بوكا جونيورز x بلاتينسي: the channels lane keys it off its own `date` field (12-03) while its kickoff is
    # 2026-12-02T23:00Z, which is the centre's date. The lane's date field and its kickoff disagree.
    ('match_channels.json', '2026-12-03|23:00|ys:10077|ys:10089'):
        '2026-12-02|23:00|ca-boca-juniors|club-atlético-platense',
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
