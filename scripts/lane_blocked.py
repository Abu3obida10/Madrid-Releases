"""Whether the lane could read at all, published beside the age its rows carry.

Owner 2026-12-13 (parent): the served file said `age_s: 4` and `lane_state: live` while the worker's read path was
being challenged every five minutes and completing no reads at all - measured 17:10Z-17:40Z, eight challenges, the
first attempt after every pause challenged again. The app reads the file's age, so a row whose data stood still for
27 minutes was shown as a fresh number. `lane_blocked` is a third fact beside "this row was read" and "this row was
never read": it is not the age of any row, it is the reason no row is getting younger.

Two rules this module exists to keep:

1. An unreadable /debug is `known: false`, never `blocked: false`. A check that could not run is not a pass, and
   the failure this field exists for is exactly a reader being told "fine" when nothing was checked.
2. A row with no read clock at all counts as past the gate. Unknown is not fresh.
"""
import datetime as dt
import json

# The app's own gate (LiveMatch.kt MINUTE_MAX_AGE_SECONDS = 120). Named once here so the worker, the mirror and the
# screen cannot decide freshness by three different numbers.
GATE_S = 120

DEBUG_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/debug'

# The statuses that mean a fixture is being played now. A row in one of these is the only kind that needs re-reading
# minute by minute; a finished row needs one read after the whistle, not a cycle.
IN_PLAY = ('LIVE', 'HT', '1H', '2H', 'ET', 'P')


def parse_utc(s):
    try:
        v = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def iso(ts):
    return ts.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def from_debug(doc, now=None):
    """Read the worker's own account of its read path out of a /debug payload.

    `ys_urls.pause_ms` is the instant the lane may try again; `challenges` is the latch count and
    `det_hour.n` the detections counted in the current hour. A payload without `ys_urls` is not a quiet lane,
    it is a payload this build does not understand: it comes back unknown, with the reason.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    # No check clock on this object: the document's own `served_at_utc` is the instant of the same run, and a field
    # that moves on every publish would make an idle lane commit every five minutes - the property the header's
    # drift rule exists to keep. What is written here changes only when the lane's state changes.
    out = {'known': False, 'blocked': None, 'until_utc': None, 'challenges': None,
           'detections_this_hour': None, 'egress': 'worker'}
    if not isinstance(doc, dict):
        out['why'] = 'debug payload is not an object'
        return out
    ys = doc.get('ys_urls')
    if not isinstance(ys, dict):
        out['why'] = 'debug payload carries no ys_urls'
        return out
    pause = ys.get('pause_ms')
    if pause is None:
        out['why'] = 'ys_urls carries no pause_ms'
        return out
    until = None
    try:
        until = dt.datetime.fromtimestamp(float(pause) / 1000.0, dt.timezone.utc)
    except (TypeError, ValueError):
        out['why'] = 'pause_ms is not a timestamp: %r' % (pause,)
        return out
    out['known'] = True
    out['blocked'] = until > now
    out['until_utc'] = iso(until) if out['blocked'] else None
    out['challenges'] = ys.get('challenges')
    dh = ys.get('det_hour')
    out['detections_this_hour'] = dh.get('n') if isinstance(dh, dict) else None
    return out


def fetch_debug(url=DEBUG_URL, timeout=6):
    """The payload, or a reason. Never raises: a lane that cannot read /debug is still a lane that must publish."""
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={'User-Agent': 'madrid-lane/1.0'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8')), None
    except Exception as e:  # noqa: BLE001 - any failure is "unknown", and the reason travels with it
        return None, '%s: %s' % (type(e).__name__, e)


def read_block_state(url=DEBUG_URL, timeout=6, now=None, fetch=None):
    doc, why = (fetch or fetch_debug)(url, timeout) if fetch is None else fetch(url, timeout)
    if doc is None:
        state = from_debug(None, now)
        state['why'] = why or 'debug unreadable'
        return state
    return from_debug(doc, now)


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
            age = None
            read = parse_utc(row.get('read_at_utc') or row.get('score_read_at_utc'))
            if read is not None:
                age = max(0, int((now - read).total_seconds()))
        if age is None or age > gate:
            past.append({'key': key, 'age_s': age, 'status': row.get('status')})
    return {'gate_s': gate, 'in_play': in_play, 'past_gate': len(past),
            'rows': sorted(past, key=lambda r: -(r['age_s'] if r['age_s'] is not None else 10 ** 9))[:25]}


_LAST = {'at': None, 'state': None}


def cached_state(now=None, ttl=120, fetch=None, url=DEBUG_URL, timeout=6):
    """Check /debug at most once per ttl, so a writer that publishes several times asks once.

    The writers never call this from inside their publish function: a publish must not do network I/O, because the
    unit tests call the publish function directly and a test that reaches the worker is a test that fails when the
    worker is challenged - the very thing it is meant to survive. The run primes this once, and the publish stamps
    whatever was measured.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    if _LAST['state'] is not None and _LAST['at'] is not None and (now - _LAST['at']).total_seconds() <= ttl:
        return _LAST['state']
    state = read_block_state(url=url, timeout=timeout, now=now, fetch=fetch)
    _LAST['at'], _LAST['state'] = now, state
    return state


def not_checked(now=None):
    return {'known': False, 'blocked': None, 'until_utc': None, 'challenges': None,
            'detections_this_hour': None, 'egress': 'worker',
            'why': 'not checked in this process'}


def stamp_into(doc, block=None, now=None, gate=GATE_S):
    """Put both facts on a served lane document. Returns the doc."""
    if not isinstance(doc, dict):
        return doc
    if block is None:
        block = _LAST['state'] if _LAST['state'] is not None else not_checked(now)
    doc['lane_blocked'] = block
    doc['live_rows'] = rows_past_the_gate(doc.get('matches'), now=now, gate=gate)
    return doc
