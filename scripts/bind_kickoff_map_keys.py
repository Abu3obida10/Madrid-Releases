"""Give a kickoff_map row the key the app joins on, or say why it has none.

Owner 2026-12-07: kickoff_map.json could not be joined by key at all. It keyed by slug pair where
match_channels keys by ys id pair, so zero of its keys existed in the channels file, and 75 of its 137 rows
carried neither a key nor a ys_match_id. The map has to be joinable on evidence.

Binding, in order of the evidence it rests on:
  1. the row's own ys_match_id, matched to the match_channels row that carries it - that row's match_key IS the
     app's key, so nothing is derived
  2. the two club names, exactly, against ids already in the tree (match_channels slugs, match_center team ids).
     A name that maps to more than one ys id is NOT resolved: the row is marked unbound with the candidates, so
     the collision is visible instead of silently picking one
  3. otherwise unbound, with the reason. A row is never given a best guess.

A row whose bound time disagrees with the channels row it joined is not silently re-timed: the key names the
row's own kickoff and kickoff_differs is set, so the difference is a correction for apply_match_channels_patch.py
to make, not something this script decides.

usage: bind_kickoff_map_keys.py [--root DIR] [--in FILE] [--write]
"""
import argparse
import json
import os
import sys


def pair_index(feed, centre=None):
    """(home name, away name) -> the keys the tree already carries for that pairing.

    A single club name is not evidence: الأهلي alone is three clubs. Two names on one row of a file the app
    already serves is evidence that this pairing exists, and the key on that row is the one to join on.
    """
    idx = {}
    for m in (feed or {}).get('matches') or []:
        h = str(m.get('home_name_ar') or m.get('home') or '').strip()
        a = str(m.get('away_name_ar') or m.get('away') or '').strip()
        if h and a and m.get('match_key'):
            idx.setdefault((h, a), set()).add(m['match_key'])
    for r in (centre or {}).get('matches') or []:
        h = str(r.get('home_ar') or '').strip()
        a = str(r.get('away_ar') or '').strip()
        if h and a and r.get('match_key'):
            idx.setdefault((h, a), set()).add(r['match_key'])
    return idx


def _one(keys):
    """The single key a pairing resolves to, or (None, candidates) when it is ambiguous or absent."""
    if not keys:
        return None, []
    if len(keys) == 1:
        return sorted(keys)[0], []
    return None, sorted(keys)


def bind(rows, feed, centre=None):
    by_ys = {str(m.get('ys_match_id')): m for m in (feed or {}).get('matches') or [] if m.get('ys_match_id')}
    idx = pair_index(feed, centre)
    bound, unbound = [], []
    for r in rows:
        rec = {'date_cairo': r.get('date_cairo'), 'kickoff_utc': r.get('kickoff_utc'),
               'home': r.get('home'), 'away': r.get('away'), 'comp': r.get('comp'),
               'ys_match_id': r.get('ys_match_id')}
        ys = r.get('ys_match_id')
        ch = by_ys.get(str(ys)) if ys else None
        if ch is not None and ch.get('match_key'):
            rec['match_key'] = ch['match_key']
            rec['key_source'] = 'ys_match_id %s' % ys
            rec['kickoff_differs'] = bool(ch.get('kickoff_utc') and r.get('kickoff_utc')
                                          and str(ch['kickoff_utc']) != str(r['kickoff_utc']))
            bound.append(rec)
            continue
        hname = str(r.get('home') or '').strip()
        aname = str(r.get('away') or '').strip()
        key, cand = _one(idx.get((hname, aname)))
        if key:
            rec['match_key'] = key
            rec['key_source'] = 'club pair, exact'
            rec['kickoff_differs'] = False
            bound.append(rec)
            continue
        why = []
        if not ys:
            why.append('no ys_match_id on the row')
        if not key:
            why.append('pair %r v %r %s' % (hname, aname,
                                            ('matches %d keys in the tree, none chosen: %s'
                                             % (len(cand), ', '.join(cand))) if cand
                                            else 'is on no row in the tree'))
        rec['unbound_reason'] = '; '.join(why)
        if cand:
            rec['key_candidates'] = cand
        unbound.append(rec)
    return bound, unbound


def bind_in_order(rows, feed, centre=None):
    """One record per input row, in input order: a row is either bound or carries its reason."""
    by_ys = {str(m.get('ys_match_id')): m for m in (feed or {}).get('matches') or [] if m.get('ys_match_id')}
    idx = pair_index(feed, centre)
    out = []
    for r in rows:
        ys = r.get('ys_match_id')
        ch = by_ys.get(str(ys)) if ys else None
        if ch is not None and ch.get('match_key'):
            out.append({'match_key': ch['match_key'], 'key_source': 'ys_match_id %s' % ys,
                        'kickoff_differs': bool(ch.get('kickoff_utc') and r.get('kickoff_utc')
                                                and str(ch['kickoff_utc']) != str(r['kickoff_utc']))})
            continue
        hname = str(r.get('home') or '').strip()
        aname = str(r.get('away') or '').strip()
        key, cand = _one(idx.get((hname, aname)))
        if key:
            out.append({'match_key': key, 'key_source': 'club pair, exact', 'kickoff_differs': False})
            continue
        why = []
        if not ys:
            why.append('no ys_match_id on the row')
        why.append('pair %r v %r %s' % (hname, aname,
                                        ('matches %d keys in the tree, none chosen: %s'
                                         % (len(cand), ', '.join(cand))) if cand
                                        else 'is on no row in the tree'))
        rec = {'unbound_reason': '; '.join(why)}
        if cand:
            rec['key_candidates'] = cand
        out.append(rec)
    return out


def apply(doc, feed, centre=None):
    rows = doc.get('matches') or []
    recs = bind_in_order(rows, feed, centre)
    assert len(recs) == len(rows)
    bound = [r for r in recs if r.get('match_key')]
    for r, rec in zip(rows, recs):
        if rec.get('match_key'):
            r['match_key'] = rec['match_key']
            r['key_source'] = rec['key_source']
            r['kickoff_differs'] = rec['kickoff_differs']
            r.pop('unbound_reason', None)
            r.pop('key_candidates', None)
        else:
            r.pop('match_key', None)
            r.pop('key_source', None)
            r.pop('kickoff_differs', None)
            r['unbound_reason'] = rec['unbound_reason']
            if rec.get('key_candidates'):
                r['key_candidates'] = rec['key_candidates']
    return {'rows': len(rows), 'bound': len(bound), 'unbound': len(rows) - len(bound),
            'by_source': {s: sum(1 for b in bound if b['key_source'].startswith(s))
                          for s in ('ys_match_id', 'club pair')},
            'kickoff_differs': sum(1 for b in bound if b['kickoff_differs'])}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--in', dest='inp', default=None)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    p = a.inp or os.path.join(a.root, 'kickoff_map.json')
    doc = json.load(open(p, encoding='utf-8'))
    feed = json.load(open(os.path.join(a.root, 'match_channels.json'), encoding='utf-8'))
    centre = None
    cp = os.path.join(a.root, 'match_center.json')
    if os.path.exists(cp):
        centre = json.load(open(cp, encoding='utf-8'))
    stats = apply(doc, feed, centre)
    doc['key_binding'] = dict(stats, rule='bound by ys_match_id, then by an exact home/away pair the tree already carries; never guessed')
    print(json.dumps(stats, ensure_ascii=False))
    if a.write:
        json.dump(doc, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written:', p)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(None if len(sys.argv) < 2 else sys.argv[1:]))
