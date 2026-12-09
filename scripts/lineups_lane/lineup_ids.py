"""The club id a lineup side publishes - the dataset-side twin of scripts/lineup_team_ids.py.

Owner 2026-12-08 (parent): `team_id` in a lineup side must be the CENTRE's club id for that club, and the
reading source's own id must be kept beside it as `source_team_id`. A source id that two different centre
clubs are attached to is never written as a club id: the side gets team_id null and
team_id_absent_reason "ambiguous_source_id", and keeps its name and its eleven.
"""

SIDES = ('home', 'away')
AMBIGUOUS = 'ambiguous_source_id'
NO_CENTRE_MATCH = 'no_centre_match'
NO_CENTRE_ID = 'no_centre_team_id'


def centre_by_key(centre_rows):
    return {r.get('match_key'): r for r in (centre_rows or []) if r.get('match_key')}


def source_id(side):
    if 'source_team_id' in side:
        return side.get('source_team_id')
    return side.get('team_id')


def resolve_dataset(ds, centre):
    """Rewrite every side's team_id in place. Returns (sides_resolved, sides_withheld)."""
    fixtures = ds.get('fixtures') or []
    index = {}
    for f in fixtures:
        row = centre.get(f.get('match_key'))
        if not row:
            continue
        for s in SIDES:
            side = f.get(s) or {}
            sid, cid = source_id(side), row.get(s + '_team_id')
            if sid in (None, '') or cid in (None, ''):
                continue
            index.setdefault((side.get('source') or 'unknown', str(sid)), set()).add(str(cid))
    ok = withheld = 0
    for f in fixtures:
        row = centre.get(f.get('match_key'))
        if not row:
            continue
        for s in SIDES:
            side = f.get(s)
            if not isinstance(side, dict) or not side:
                continue
            sid = source_id(side)
            cid = row.get(s + '_team_id')
            reason = None
            if cid in (None, ''):
                tid, reason = None, NO_CENTRE_ID
            elif sid not in (None, '') and len(index.get((side.get('source') or 'unknown', str(sid)), ())) > 1:
                tid, reason = None, AMBIGUOUS
            else:
                tid = cid
            if sid not in (None, ''):
                side['source_team_id'] = sid
            side['team_id'] = tid
            if reason:
                side['team_id_absent_reason'] = reason
                withheld += 1
            else:
                side.pop('team_id_absent_reason', None)
                ok += 1
    return ok, withheld
