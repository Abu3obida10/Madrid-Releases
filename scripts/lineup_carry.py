"""A fixture that has already been resolved to a game keeps that game id for good.

Owner 2026-12-09 00:57 Cairo (parent): the 365 day listing drops a game once the match is over, so a builder that
re-resolves every cycle loses the fixture - and its XI - the moment the listing moves on. The rule is now: a match
that was resolved once is never resolved again. The id that produced a lineup is carried, and the reason is
written on the row so a reader can tell a carried id from a fresh one.

Only a row that actually carried a lineup is carried: an id from a row with no XI has not been proved by anything,
and re-reading it costs one resolve.
"""
REASON = 'carried_from_previous_build'


def carry_index(prev_doc):
    """{match_key: row} for every previous row that has a game id and at least one side with starters."""
    out = {}
    for r in (prev_doc or {}).get('fixtures') or []:
        if not isinstance(r, dict):
            continue
        if not r.get('game_365_id'):
            continue
        if not any((r.get(s) or {}).get('starters') for s in ('home', 'away')):
            continue
        out[r.get('match_key')] = r
    return out


def carried(row):
    """(game_id, match_score, competition_match) from a carried row, or None.

    A row with no game id is not carried, and a caller that hands one in gets None rather than an exception: the
    previous document is written by an older build and a row without an id is a state, not a crash.
    """
    if not row or not row.get('game_365_id'):
        return None
    return (row['game_365_id'], row.get('match_score') or 1.0, row.get('competition_match') or 1.0)
