"""The one rule for filling match_table ys_team_id from what the repo already holds.

A row may be filled only when every id->name catalogue in the repo agrees on one id for that club name.
A name two ids claim (الاهلي, الهلال, الاتحاد, النصر, الشباب) is left empty: a name is not an identity.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import club_name_key as cnk  # noqa: E402

CATALOGUES = (
    ('crests_by_id.json', ('teams',), 'ys_team_id', 'name_ar'),
    ('team_crests.json', ('teams',), 'ys_team_id', 'name_ar'),
    ('data/fotmob_team_ids.json', ('teams',), 'fotmob_team_id', 'name_ar'),
    ('team_name_map.json', ('resolved',), 'team_id', None),
    ('data/team_names.json', ('teams',), 'id', 'name'),
)

def _strip(tid):
    return str(tid).replace('ys:', '').replace('fm:', '')


def _canon_claims(root):
    """team_canon holds a club once with every spelling it is known by; both its cid and its
    fotmob_ids carry the same numeric id the rest of the repo joins on."""
    p = os.path.join(root, 'team_canon.json')
    if not os.path.exists(p):
        return {}
    with open(p, encoding='utf-8') as fh:
        teams = (json.load(fh) or {}).get('teams') or []
    out = {}
    for t in teams:
        ids = set()
        if t.get('cid'):
            ids.add(_strip(t['cid']))
        for f in (t.get('fotmob_ids') or []):
            ids.add(_strip(f))
        ids = {i for i in ids if i}
        if not ids:
            continue
        for nm in (t.get('names_ar') or []):
            out.setdefault(nm, {}).setdefault(sorted(ids)[0] if len(ids) == 1 else '|'.join(sorted(ids)),
                                             set()).add('team_canon')
    return out


def _rows(doc, path):
    cur = doc
    for k in path:
        cur = cur.get(k) if isinstance(cur, dict) else None
        if cur is None:
            return []
    if isinstance(cur, dict):
        return [v for v in cur.values() if isinstance(v, dict)]
    return [r for r in (cur or []) if isinstance(r, dict)]


def load_fill_map(root):
    """name -> the single ys_team_id the repo binds it to, plus the file that bound it."""
    claims = {}
    for rel, path, id_key, name_key in CATALOGUES:
        p = os.path.join(root, rel)
        if not os.path.exists(p):
            continue
        with open(p, encoding='utf-8') as fh:
            doc = json.load(fh)
        for r in _rows(doc, path):
            tid = r.get(id_key)
            if isinstance(tid, dict):
                tid = tid.get('team_id')
            nm = r.get(name_key) if name_key else r.get('name')
            if tid in (None, '') or not nm:
                continue
            if str(r.get('status') or 'bound') == 'not_found':
                continue
            claims.setdefault(nm, {}).setdefault(str(tid), set()).add(rel)
            # 2026-12-12 (parent): a table prints a club by a shorter name than the catalogue binds, and `صباح` on a
            # Champions League row is `صباح باكو` (951893), not `الصباح` (1868635) - a different club whose name
            # differs by the article alone. The catalogue states the short name it answers to; nothing is inferred.
            #
            # A PREFIX IS NOT A BINDING IN ARABIC CLUB NAMES. Measured 2026-12-12: `صباح` is a prefix of `صباح باكو`
            # and `غوا` is a prefix of `غوادالاخارا` (a Mexican club, 7807) - the first is right and the second is a
            # different club in a different country. Any rule that binds a name by prefix will be right often enough
            # to look correct and wrong often enough to put a club's id on another club's row. Bind by a recorded
            # name, never by a shared beginning.
            for _short in (r.get('short_names') or []):
                if isinstance(_short, str) and _short.strip():
                    claims.setdefault(_short.strip(), {}).setdefault(str(tid), set()).add(rel)
    for nm, ids in _canon_claims(root).items():
        for tid, srcs in ids.items():
            if '|' in tid:  # a canon entry that carries two ids is a conflict, not a fill
                for i in tid.split('|'):
                    claims.setdefault(nm, {}).setdefault(i, set()).add('team_canon')
            else:
                claims.setdefault(nm, {}).setdefault(tid, set()).update(srcs)
    # fold names that are the same club under the shared comparison
    folded = {}
    for nm, ids in claims.items():
        key = None
        for other in folded:
            if cnk.compare(nm, other) == cnk.SAME:
                key = other
                break
        target = folded.setdefault(key or nm, {})
        for tid, srcs in ids.items():
            target.setdefault(tid, set()).update(srcs)
    out, ambiguous = {}, {}
    for nm, ids in folded.items():
        if len(ids) == 1:
            tid, srcs = next(iter(ids.items()))
            out[nm] = {'team_id': tid, 'bound_by': sorted(srcs)}
        else:
            ambiguous[nm] = sorted(ids)
    return out, ambiguous


def lookup(fill_map, name):
    """The one id the repo binds this name to, or None when the repo binds it to none or to several."""
    for other, v in fill_map.items():
        if cnk.compare(name, other) == cnk.SAME:
            return v
    return None


def fill_rows(rows, fill_map):
    """rows: match_table rows. Returns (filled, reasons)."""
    filled, empty = [], {}
    for r in rows:
        if r.get('ys_team_id'):
            continue
        nm = r.get('name_ar')
        hit = lookup(fill_map, nm)
        if hit:
            filled.append((nm, hit['team_id'], hit['bound_by']))
        else:
            empty[nm] = empty.get(nm, 0) + 1
    return filled, empty
