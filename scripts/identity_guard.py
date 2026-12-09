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
    # empty: the last recorded case (a match_channels row naming the 2 Dec fixture on 3 Dec)
    # was fixed by the 7 Dec channel re-key, so the row now joins the centre directly.
}

# Owner 2026-12-09 (parent): the suite carried two tests that read the published files and were red or green by the
# clock rather than by the code - the same class as the ServedSourceHealth test that was removed. A question about
# the published shape belongs in a guard with a number and a date, and this guard is the one that answers it: it runs
# on every push to main over the same files and already prints rows/exact/via-legacy/outside-centre per consumer.
# The two numbers those tests carried and this guard did not are below. Measured 2026-12-09T07:42Z on f2848340e:
# match_channels 1065 rows exact 1063 via-legacy 1, match_stats 443/442/0, favorites_fixtures 10/9/0.
# A legacy key is a key the reader still has to resolve a second way, so a consumer drifting toward it is a
# regression even while every row resolves; a consumer with no exact row at all is not joined to the centre at all.
VIA_LEGACY_CEILING = 60


def ceiling_breaches(result, ceiling=VIA_LEGACY_CEILING):
    """Consumers leaning on a legacy key past the recorded ceiling, as (file, via_legacy, rows)."""
    out = []
    for name, c in sorted((result.get('files') or {}).items()):
        n = c.get('via_legacy') or 0
        if n > ceiling:
            out.append((name, n, c.get('rows') or 0))
    return out


def no_exact_join(result):
    """Consumers carrying rows but not one key the centre carries as it stands."""
    return [name for name, c in sorted((result.get('files') or {}).items())
            if (c.get('rows') or 0) and not (c.get('exact') or 0)]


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
    breaches = ceiling_breaches(result)
    unjoined = no_exact_join(result)
    if new_keys or fixed or breaches or unjoined:
        for k in new_keys:
            print('NEW FOREIGN KEY: %s: %s should be %s' % (k[0], k[1], found[k]))
        for k in fixed:
            print('BASELINE ENTRY NO LONGER FOREIGN: %s: %s (was %s) - prune it from KNOWN_FOREIGN'
                  % (k[0], k[1], KNOWN_FOREIGN[k]))
        for name, n, rows in breaches:
            print('VIA-LEGACY CEILING: %s resolves %d of %d rows through a legacy key (ceiling %d)'
                  % (name, n, rows, VIA_LEGACY_CEILING))
        for name in unjoined:
            print('NO EXACT JOIN: %s carries rows but not one key the centre carries as it stands' % name)
        return 1
    print('no consumer names a centre fixture under a foreign key beyond the %d recorded centre key-shape cases, '
          'and none leans on a legacy key past %d' % (len(KNOWN_FOREIGN), VIA_LEGACY_CEILING))
    return 0


if __name__ == '__main__':
    sys.exit(main())
