#!/usr/bin/env python3
"""Key match_stats.json the way the app computes the key.

Owner 2026-12-07 (the verifier's read of the 0.1.24 bytecode, relayed 03:50Z): the app never reads a key out of a
file. StatsBook.key builds it - kickoff_utc in UTC as "yyyy-MM-dd|HH:mm", then "|ys:" plus match_center's
home_team_id, then "|ys:" plus its away_team_id - and StatsBook.parse compares that string to
matches[].match_key with exact string equality, linear scan, no key_map, no fallback. A row keyed any other way
is a fixture card that says "no stats for this match yet".

build_match_stats.py now writes that key on every cycle. This script applies the same key to the rows already
published, through the same helper, so the file does not have to wait for the 18-fixtures-per-cycle refresh to
converge. Idempotent: a second run changes nothing.

A row whose match_center row has no kickoff_utc or is missing a team id cannot be keyed - the app cannot form the
string either - so the row keeps its key and is counted. That gap is in match_center, not here.

usage: rekey_match_stats.py [--root DIR] [--write]
"""
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from match_identity import app_stats_key, key_parts  # noqa: E402


def _now_stamp():
    """The stamp this write puts on the file. REKEY_NOW pins it for a test; otherwise it is now in UTC."""
    return os.environ.get('REKEY_NOW') or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def main(argv):
    root = os.environ.get('REPO_ROOT') or os.path.dirname(HERE)
    if '--root' in argv:
        root = argv[argv.index('--root') + 1]
    write = '--write' in argv
    stats = json.load(open(os.path.join(root, 'match_stats.json'), encoding='utf-8'))
    centre = json.load(open(os.path.join(root, 'match_center.json'), encoding='utf-8'))
    rows = stats.get('matches') or []
    centre_rows = centre.get('matches') or []

    by_fixture, ambiguous = {}, set()
    for r in centre_rows:
        nk = (r.get('kickoff_utc'), str(r.get('home_ar') or '').strip(), str(r.get('away_ar') or '').strip())
        if not all(nk):
            continue
        if nk in by_fixture:
            ambiguous.add(nk)
        by_fixture[nk] = r
    for nk in ambiguous:
        by_fixture.pop(nk, None)
    by_centre_key = {r['match_key']: r for r in centre_rows if r.get('match_key')}
    by_app_key = {}
    for r in centre_rows:
        k = app_stats_key(r)
        if k:
            by_app_key[k] = r
    # Owner 2026-12-09 (parent 09:42): this tool looked the centre row up by the key it was about to change. When
    # the key is the thing that moved, the lookup can never find it: it reported "no match_center row" for the one
    # row it existed to fix and left it alone, because it assumed the row it came to repair was still intact.
    # The ids never disagree, so the pair is the join - the same rule build_match_stats.rekey_to_centre_by_ids uses.
    by_pair = {}
    for r in centre_rows:
        kp = key_parts(r.get('match_key'))
        if kp:
            by_pair.setdefault((kp[2], kp[3]), r)

    def centre_of(m):
        kp = key_parts(m.get('match_key'))
        hit = by_pair.get((kp[2], kp[3])) if kp else None
        if hit is None:
            hit = by_fixture.get((m.get('kickoff_utc'), str(m.get('home_name_ar') or '').strip(),
                                  str(m.get('away_name_ar') or '').strip()))
        if hit is None:
            hit = by_centre_key.get(m.get('match_key')) or by_app_key.get(m.get('match_key'))
        return hit

    changed, already, unkeyable, unresolved = [], [], [], []
    for m in rows:
        c = centre_of(m)
        if c is None:
            unresolved.append(m.get('match_key'))
            continue
        app = app_stats_key(c)
        if app is None:
            missing = [f for f in ('kickoff_utc', 'home_team_id', 'away_team_id') if c.get(f) in (None, '')]
            unkeyable.append((m.get('match_key'), missing))
            continue
        if app == m.get('match_key'):
            already.append(app)
            continue
        changed.append((m, app))

    targets = {}
    for m, app in changed:
        targets.setdefault(app, []).append(m.get('match_key'))
    moving = {id(m) for m, _ in changed}
    held = {m.get('match_key'): m for m in rows if id(m) not in moving}
    clashes = {k: v for k, v in targets.items() if len(v) > 1}
    for k in list(targets):
        if k in held:
            clashes.setdefault(k, []).append(held[k].get('match_key'))
    print('rekey: rows %d | already on the app key %d | to rekey %d | unkeyable %d | no match_center row %d'
          % (len(rows), len(already), len(changed), len(unkeyable), len(unresolved)))
    if unkeyable:
        reasons = {}
        for k, missing in unkeyable:
            reasons[tuple(missing)] = reasons.get(tuple(missing), 0) + 1
        for missing, n in sorted(reasons.items()):
            print('  unkeyable %d row(s): match_center row has no %s' % (n, ', '.join(missing)))
    if unresolved:
        print('  no match_center row %d: %s' % (len(unresolved), ', '.join(sorted(unresolved)[:5])))
    if clashes:
        print('  REFUSED %d target key(s) would be carried by more than one row: %s'
              % (len(clashes), ', '.join(sorted(clashes)[:5])))
        return 3
    if not write:
        print('  dry run: nothing written (pass --write)')
        return 0

    for m, app in changed:
        olds = m.get('rekeyed_from')
        olds = [olds] if isinstance(olds, str) else list(olds or [])
        if m.get('match_key') and m['match_key'] not in olds:
            olds.append(m['match_key'])
        m['rekeyed_from'] = olds
        m['match_key'] = app
    stats['matches'] = sorted(rows, key=lambda m: (m.get('match_key') or ''))

    km = dict(stats.get('key_map') or {})
    for m, app in changed:
        for old in ([m['rekeyed_from']] if isinstance(m['rekeyed_from'], str) else (m.get('rekeyed_from') or [])):
            if old:
                km[str(old)] = app
    live = {m.get('match_key') for m in rows if m.get('match_key')}
    for k in list(km):
        seen, cur = {k}, km[k]
        while cur in km and cur not in seen:
            seen.add(cur)
            cur = km[cur]
        km[k] = cur
    stats['key_map'] = {k: v for k, v in km.items() if k != v and v in live}

    # Owner 2026-12-09 (parent 10:13): any writer that touches match_stats.json moves its stamp. This one rewrote
    # rows and left updated_at at 05:06:09Z while the content changed at 09:43 - the stamp said the file had not
    # been touched for four and a half hours when it had, so a reader who trusts the stamp reads stale data.
    stats['updated_at'] = _now_stamp()
    with open(os.path.join(root, 'match_stats.json'), 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    print('  wrote match_stats.json: %d row(s) rekeyed, key_map targets %d, all live'
          % (len(changed), len(stats['key_map'])))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
