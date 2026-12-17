#!/usr/bin/env python3
"""Does a row's Arabic name belong to the club its `match_key` names?

2026-12-10. `kickoff_map.json` published Atalanta - Mjallby in the Conference League with the key of
Real Avila - Real Madrid: the names and the competition were one fixture's and the key was another's, 1
row of 282. Measured over the 17 published files that carry a key and Arabic names (about 4290 rows,
8580 sides), two rows name a club the key does not name - that one, and a `match_stats.json` /
`combined_match_table.json` row that says «ميجا سبورت» where the key's club is registered «دلتا يونايتد».
The other 230 sides that disagree with the registry are spellings the registry lacks («برمنجام سيتي» /
«برمنغهام»), and 441 sides cannot be checked at all because the id is not in the registry.

So this returns three answers, not two: True (the names fit the key), False (they contradict it, and the
row must not publish that key), and None (nothing to check against - an unknown id, or a key in another
id space). A guard that refused on None would drop rows for being unknown, which is the defect class this
repo keeps paying for.

The comparison is the shared name form, and a name fits when it is the registered name or carries it: the
registry keeps the short form («الأهلي») and the published row the long one («الأهلي المصري»).
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

SOURCES = ('team_crests.json', 'team_canon.json')
MIN_SHARED = 3   # a two-letter prefix would let «الاتحاد» answer for «الاتحاد السكندري» and every «الأهلي»


def _fold(name):
    return ar.name_key(name or '')


def fits(name, club_names):
    """Is `name` one of this club's names? Equal, or one folded name contains the other."""
    kn = _fold(name)
    if not kn:
        return False
    for n in club_names:
        if kn == n:
            return True
        short, long_ = (kn, n) if len(kn) <= len(n) else (n, kn)
        if len(short) >= MIN_SHARED and short in long_:
            return True
    return False


def load_registry(root='.'):
    """ys id (as a string) -> the set of folded names the published registry carries for that club."""
    reg = {}
    for rel in SOURCES:
        path = os.path.join(root, rel)
        try:
            with open(path, encoding='utf-8') as f:
                doc = json.load(f)
        except Exception:
            if path not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(path)
                print("WARN team_key_check: an input could not be read; nothing measured here, and the run continues")
            continue
        if rel == 'team_crests.json':
            for t in doc.get('teams') or []:
                _add(reg, t.get('ys_team_id'), t.get('name_ar'))
        else:
            for t in doc.get('teams') or []:
                cid = str(t.get('cid') or '')
                if not cid.startswith('ys:'):
                    continue
                for n in t.get('names_ar') or []:
                    _add(reg, cid[3:], n)
    return reg


def _add(reg, team_id, name):
    if team_id in (None, '') or not name:
        return
    reg.setdefault(str(team_id), set()).add(_fold(name))


def key_sides(key):
    """The two (id space, id) pairs a match_key names, or None when it does not name two."""
    parts = (key or '').split('|')
    if len(parts) != 4:
        return None
    sides = []
    for p in parts[2:]:
        if ':' in p:
            pre, val = p.split(':', 1)
        else:
            # a key in another id space names its side with no separator at all: `h3aa82c0e`
            m = re.match(r'([A-Za-z_]+)(.*)$', p or '')
            if not m:
                return None
            pre, val = m.group(1), m.group(2)
        sides.append((pre, val))
    return sides


def name_owners(reg):
    """folded name -> the clubs the registry carries it for. A name on this map belongs to a known club."""
    owners = {}
    for tid, names in reg.items():
        for n in names:
            owners.setdefault(n, set()).add(tid)
    return owners


def check(home_name, away_name, key, reg, owners=None):
    """{'ok': True|False|None, 'reason': str, 'detail': str} for one row against its own key.

    False only on a contradiction the registry can prove: the row's name is a registered name of a club
    the key does not name. None when the registry simply does not carry the spelling - a guard that drops
    a row for being unknown teaches everyone that being unknown is a fault, and this repo has paid for that
    already: 230 sides of the 2026-12-10 files are spellings the registry lacks («برمنجام سيتي» against
    «برمنغهام»), and they are not rows to refuse.
    """
    sides = key_sides(key)
    if sides is None:
        return {'ok': None, 'reason': 'key_names_no_two_sides', 'detail': key or ''}
    (hpre, hid), (apre, aid) = sides
    for pre in (hpre, apre):
        if pre != 'ys':
            return {'ok': None, 'reason': 'id_space_' + (pre or 'none'), 'detail': key}
    home_club, away_club = reg.get(hid), reg.get(aid)
    missing = [s for s, c in (('home', home_club), ('away', away_club)) if c is None]
    if missing:
        return {'ok': None, 'reason': 'id_not_in_registry_' + '_and_'.join(missing),
                'detail': '%s home_id=%s away_id=%s' % (key, hid, aid)}
    owners = name_owners(reg) if owners is None else owners
    wrong, unknown = [], []
    for side, name, cid, club in (('home', home_name, hid, home_club), ('away', away_name, aid, away_club)):
        if fits(name, club):
            continue
        others = sorted(t for t in owners.get(_fold(name), ()) if t != cid)
        if others:
            wrong.append('%s «%s» is a registered name of %s, not ys:%s'
                         % (side, name, ', '.join('ys:' + t for t in others[:3]), cid))
        else:
            unknown.append('%s «%s» is not a name the registry carries for ys:%s' % (side, name, cid))
    if wrong:
        return {'ok': False, 'reason': 'name_belongs_to_another_club',
                'detail': '; '.join(wrong + unknown)}
    if unknown:
        return {'ok': None, 'reason': 'name_not_in_registry', 'detail': '; '.join(unknown)}
    return {'ok': True, 'reason': 'names_fit_the_key', 'detail': key}


def row_key(row):
    """The field a map row is joined on: the fixture it says it is, never its ordinal."""
    return '|'.join(((row.get('date_cairo') or '').strip(), (row.get('home') or '').strip(),
                     (row.get('away') or '').strip()))


def attach(map_rows, recon_matches, reg):
    """Attach each live row's key to the map row it names by field, and refuse a key that is not that row's.

    Returns stats: how many rows joined, how many the guard refused, how many could not be joined at all,
    and the rows it dropped with their reasons. A row it drops is marked `_drop_key`; a row it keeps
    carries `match_key`, `ys_match_id` and `_recon` (the live entry), plus `names_unverified` when the
    registry cannot answer for one of its clubs - unverifiable is not wrong, and it must not drop a row.
    """
    owners = name_owners(reg)
    by_key = {}
    for row in map_rows:
        by_key.setdefault(row_key(row), []).append(row)
    stats = {'joined': 0, 'refused': 0, 'unjoined': 0, 'ambiguous': 0, 'unverified': 0,
             'dropped': [], 'recon_rows_without_field': 0}
    for x in recon_matches:
        k = x.get('map_row_key')
        if not k:
            stats['recon_rows_without_field'] += 1
            continue
        hits = by_key.get(k) or []
        if not hits:
            stats['unjoined'] += 1
            stats['dropped'].append(dict(reason='no_map_row_names_this_fixture', map_row_key=k,
                                         match_key=x.get('match_key')))
            continue
        if len(hits) > 1:
            stats['ambiguous'] += 1
            stats['dropped'].append(dict(reason='map_row_key_names_%d_rows' % len(hits), map_row_key=k,
                                         match_key=x.get('match_key')))
            continue
        row = hits[0]
        verdict = check(row.get('home'), row.get('away'), x.get('match_key'), reg, owners)
        if verdict['ok'] is False:
            stats['refused'] += 1
            row['_drop_key'] = verdict['reason'] + ': ' + verdict['detail']
            stats['dropped'].append(dict(reason=verdict['reason'], detail=verdict['detail'],
                                         map_row_key=k, match_key=x.get('match_key'),
                                         home=row.get('home'), away=row.get('away')))
            continue
        row['match_key'] = x.get('match_key')
        row['ys_match_id'] = x.get('ys_match_id')
        row['_recon'] = x
        if verdict['ok'] is None:
            row['names_unverified'] = verdict['reason']
            stats['unverified'] += 1
        stats['joined'] += 1
    return stats


if __name__ == '__main__':
    root = sys.argv[1] if len(sys.argv) > 1 else '.'
    registry = load_registry(root)
    print('registry clubs: %d' % len(registry))
