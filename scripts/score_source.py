"""A row that carries a score must be able to say where the number came from.

Owner 2026-12-12 (parent): `state` was written once by preseed_upcoming and never removed, so 36 rows still said
`preseeded_from_channels` while carrying a finished status and a score from live-lane/365scores, and `score_source`
was read by mark_disputed_score and written by nobody - 365 of 366 scored rows had it null. A field written once
and never cleared describes the past, not the row: it is an archive, and nothing tells the two apart until someone
reads it as state.
"""

SEEDED = 'preseeded_from_channels'
LIVE_LANE = 'live-lane/'


def take_preseed_marker(row):
    """Clear the pre-seed marker once the row has been fed. Returns True when it cleared one."""
    if row.get('state') != SEEDED:
        return False
    fed = (row.get('score_home') is not None or row.get('score_away') is not None
           or str(row.get('status') or '') in ('live', 'finished', 'HT'))
    if not fed:
        return False
    row.pop('state', None)
    return True


def sweep_preseed(live):
    """Clear the marker on every fed row in the file, not only the ones this run carried.

    The rows already published when this landed are days old and will never see another tick; leaving them seeded
    would mean the marker outlives every chance of it being cleared.
    """
    return sum(1 for r in (live.get('rows') or []) if take_preseed_marker(r))


def backfill_score_source(live):
    """Name the source on every scored row, from the source its own score block already carries.

    (filled, unexplained): `filled` rows had a score block that named a source and a null field beside it;
    `unexplained` rows carry a score whose block names no source at all - a gap this cannot close by copying.
    """
    filled = unexplained = 0
    for r in live.get('rows') or []:
        block = r.get('score') if isinstance(r.get('score'), dict) else {}
        scored = block.get('home') is not None or block.get('away') is not None
        if not scored:
            continue
        src = str(block.get('source') or '')
        if not r.get('score_source') and src:
            r['score_source'] = src
            filled += 1
        if not r.get('score_source'):
            unexplained += 1
    return filled, unexplained


def score_source_guard(live):
    """(rows this lane scored without naming a source, rows another lane scored without one).

    The first list is the lane's own work and fails the run. The second is another lane's, and this one counts it
    rather than failing on a source it never read.
    """
    missing, unowned = [], 0
    for r in live.get('rows') or []:
        block = r.get('score') if isinstance(r.get('score'), dict) else {}
        scored = block.get('home') is not None or block.get('away') is not None
        src = str(block.get('source') or '')
        if scored and not r.get('score_source'):
            if src.startswith(LIVE_LANE):
                missing.append(r.get('match_key'))
            else:
                unowned += 1
        if str(r.get('state') or '').startswith('preseeded') and src.startswith(LIVE_LANE):
            missing.append(r.get('match_key'))
    return missing, unowned
