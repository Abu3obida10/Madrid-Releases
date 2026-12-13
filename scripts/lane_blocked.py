"""The gate, and which in-play rows are past it.

Owner 2026-12-13 (parent): the served file said `age_s: 4` while the worker's read path was challenged every five
minutes and four of twelve in-play rows were 6 to 27 minutes old. The number that decides "is this row fresh" is the
app's own (LiveMatch.kt MINUTE_MAX_AGE_SECONDS = 120), and it is named here once for the Python side; the worker
names the same number once for the side that writes the document, and tests/test_the_gate_is_one_number.py fails if
the two ever disagree.

What lives here is only what the repo side needs: the gate, and the count of in-play rows past it. The fields the app
reads are written by the worker that serves the document - one writer, not a second copy here that drifts from it.
"""
import datetime as dt

GATE_S = 120

# The statuses that mean a fixture is being played now. A row in one of these is the only kind that needs re-reading
# minute by minute; a finished row needs one read after the whistle, not a cycle.
IN_PLAY = ('LIVE', 'HT', '1H', '2H', 'ET', 'P')


def parse_utc(s):
    try:
        v = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def rows_past_the_gate(rows, now=None, gate=GATE_S):
    """In-play rows whose own data is older than the gate, or whose age is not stated at all.

    A row with no read clock is counted here on purpose: `null` is not "just read", and it is not "fine".
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    past, in_play = [], 0
    for key, row in (rows or {}).items():
        if not isinstance(row, dict):
            continue
        if str(row.get('status') or '').upper() not in IN_PLAY:
            continue
        in_play += 1
        age = row.get('score_read_age_s')
        if age is None:
            read = parse_utc(row.get('read_at_utc') or row.get('score_read_at_utc'))
            if read is not None:
                age = max(0, int((now - read).total_seconds()))
        if age is None or age > gate:
            past.append({'key': key, 'age_s': age, 'status': row.get('status')})
    return {'gate_s': gate, 'in_play': in_play, 'past_gate': len(past),
            'rows': sorted(past, key=lambda r: -(r['age_s'] if r['age_s'] is not None else 10 ** 9))[:25]}
