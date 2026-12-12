"""match_live publishes the matches the app shows, and nothing else.

Owner 2026-12-12 (parent): match_live carried 98 rows for 2026-12-12 and only 35 of them are in match_center, the
file the app actually reads. Measured before this landed: the app never reads match_live (MatchRepository.kt calls
it "deprecated; not touched"), the worker never reads it, and the only reader is the pin, which exists to put a
score on a row that is on screen. A row outside the centre therefore spent a read and reached nobody, and four of
them - matches finished on 365 hours earlier - still said not_started, which is what anyone opening the file saw.
The scope filter belongs on the writer: a row outside the scope is not written at all, and the count is published.
"""


def drop_out_of_scope(live, centre_rows):
    """Keep only rows whose match_key is in the centre. Returns (kept, dropped), or None when the scope is unknown.

    An empty or unreadable centre returns None and the caller leaves the file exactly as it was: a filter that
    cannot tell what is in scope must not empty the file.
    """
    keys = {m.get('match_key') for m in (centre_rows or []) if m.get('match_key')}
    if not keys:
        return None
    rows = live.get('rows') or []
    kept = [r for r in rows if r.get('match_key') in keys]
    live['rows'] = kept
    return len(kept), len(rows) - len(kept)
