import json
import os
# the baseline is the dataset this lane copied out at the end of the previous cycle. The old
# /tmp/prev_expected.json was written by one flow and never refreshed by the other, so it went
# stale and reported finished matches as "gained XI" on every run.
_base = '/downloads/lineups/expected_lineups.prev.json' if os.path.exists('/downloads/lineups/expected_lineups.prev.json') else '/downloads/lineups/expected_lineups.json'
prev = json.load(open(_base if os.path.exists(_base) else '/tmp/prev_expected.json'))
new = json.load(open('/tmp/expected_lineups.json'))

def idx(d):
    out = {}
    for r in d['fixtures']:
        for s in ('home', 'away'):
            out[(r['match_key'], s)] = (r[s].get('status'), tuple(p['player_id'] for p in r[s].get('starters') or []))
    return out

a, b = idx(prev), idx(new)
gained, flipped, lost, changed_xi, reordered = [], [], [], [], []
for k, v in b.items():
    if k not in a:
        continue
    pa, pb = a[k], v
    if not pa[1] and pb[1]:
        gained.append((k, pb[0]))
    elif pa[1] and not pb[1]:
        lost.append(k)
    elif pa[1] and pb[1]:
        if pa[0] != pb[0]:
            flipped.append((k, pa[0], pb[0]))
        elif pa[1] != pb[1]:
            # the same eleven in a different order is a reordered sheet, not a changed one: 365 reorders the
            # rows to the on-pitch arrangement after kickoff (2026-12-08, Tala'ea El Gaish x Wadi Degla)
            if set(pa[1]) == set(pb[1]):
                reordered.append(k)
            else:
                changed_xi.append(k)
print("fixtures prev/new:", len(prev['fixtures']), len(new['fixtures']))
print("gained XI:", gained)
print("flipped status:", flipped)
print("lost XI:", lost)
# Owner 2026-12-09 00:52 Cairo (parent): a fixture that leaves the dataset altogether is a lost XI too, and it
# was invisible here - a build that lost five fixtures with an XI still printed "lost XI: []". Split them: a
# fixture whose kickoff is older than the new window rolled out on purpose, anything else is a real loss.
_nk = {r.get('match_key') for r in new['fixtures']}
_win = min((str(r.get('kickoff_utc') or '') for r in new['fixtures']), default='')
def _xi(r):
    return any((r.get(s) or {}).get('starters') for s in ('home', 'away'))
rolled = [r.get('match_key') for r in prev['fixtures']
          if r.get('match_key') not in _nk and _xi(r) and str(r.get('kickoff_utc') or '') < _win]
dropped = [r.get('match_key') for r in prev['fixtures']
           if r.get('match_key') not in _nk and _xi(r) and str(r.get('kickoff_utc') or '') >= _win]
print("rolled out of the window with an XI:", rolled)
print("DROPPED with an XI (not the window):", dropped)
print("XI players changed:", changed_xi)
print("rows reordered (same eleven, new order/position):", reordered)
def names(d):
    out = {}
    for r in d['fixtures']:
        for s in ('home', 'away'):
            out[(r['match_key'], s)] = {p['player_id']: (p.get('name_ar') or p.get('name_latin')) for p in r[s].get('starters') or []}
    return out
na, nb = names(prev), names(new)
for k in changed_xi:
    o, n = na.get(k, {}), nb.get(k, {})
    out = [v for i, v in o.items() if i not in n]
    inn = [v for i, v in n.items() if i not in o]
    print("  %s %s: OUT %s | IN %s" % (k[0], k[1], out, inn))
print("counts new:", new['counts'])
