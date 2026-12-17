"""The one number that says a started fixture is over, read from the source that owns it.

Parent 2026-12-15 21:29 Cairo: read `max_kick_min` from the served /debug, and SAY which one was used. Parent
2026-12-17 22:50 Cairo: when /debug cannot be read the window is the WIDEST that could be real, never a narrower
fallback, and the source is 'unavailable' with the reason kept in LAST_READ. The worker owns the number - `KICKOFF_AGE_UNKNOWN_MIN` in
worker/madrid-live.deployed, documented there as "a live claim may not outlive this many minutes after kickoff ...
the longest a match can run - 90+15+90 with stoppage, or 120 plus a shootout - plus a margin", and published in
/debug as `tickGuard.max_kick_min`. Reading it there means the mirror moves with the worker instead of carrying a
copy that drifts; the fallback is the worker's own documented value, used only when the read fails, and it is
labelled as a fallback wherever it is written - a fallback that does not say it is one is a number from nowhere.

Why this matters for rows: `19:00|ys:101628|ys:101629` was 28 minutes past kickoff when the content guard refused
the mirror's push, and there was no rule anywhere that kept a row which had already started. A started row inside
this window is a match on a screen; a row past it is a match that is over and may leave the file.
"""
import datetime as _dt
import json
import time
import urllib.request

# worker/madrid-live.deployed: KICKOFF_AGE_UNKNOWN_MIN. The worker's own documented value - it is NOT a window a
# guard may use when the route cannot be read (see WIDEST_MAX_KICK_MIN below); it is kept here because the app and
# the worker both speak about it by this name.
FALLBACK_MAX_KICK_MIN = 210
# 2026-12-17 (parent 22:50 Cairo): "ممنوع أي حارس يستخدم رقم بديل بصمت" - no guard may use a fallback number silently.
# A fallback that is NARROWER than the truth is the dangerous one: it says a live row may leave, which is the loss the
# guard exists to stop. So a route that cannot be read now yields the WIDEST window that could be real, and the guard
# refuses more rows instead of fewer. Seven days: wider than any window the worker could publish.
WIDEST_MAX_KICK_MIN = 10080
DEBUG_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/debug'
UA = {'User-Agent': 'MadridTV-personal-app'}

# The last read's source and, when it was not 'debug', why. Read by the guard so the reason reaches the report.
LAST_READ = {'source': None, 'reason': None}


def read_max_kick_min(url=None, timeout=15):
    """(minutes, source). 'debug' when the worker answered, 'unavailable' when it did not.

    On 'unavailable' the window is WIDEST_MAX_KICK_MIN and LAST_READ['reason'] says what went wrong, so the number in
    the report is never a fallback pretending to be the worker's.
    """
    reason = None
    try:
        req = urllib.request.Request('%s?cb=%d' % (url or DEBUG_URL, int(time.time() * 1000)), headers=UA)
        doc = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
        value = (doc.get('tickGuard') or {}).get('max_kick_min')
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            LAST_READ.update(source='debug', reason=None)
            return value, 'debug'
        reason = 'the served /debug carries tickGuard.max_kick_min=%r' % (value,)
    except Exception as exc:
        reason = 'the served /debug could not be read: %s: %s' % (type(exc).__name__, exc)
    LAST_READ.update(source='unavailable', reason=reason)
    return WIDEST_MAX_KICK_MIN, 'unavailable'


def _parse(value):
    try:
        return _dt.datetime.strptime(str(value)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=_dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def kickoff_from_key(match_key):
    """The kickoff a match_key states, or None. `2026-12-16|20:00|ys:..|ys:..` says 2026-12-16T20:00:00Z.

    2026-12-16 (parent 23:05 EET): the key carries the time, it is UTC, and it is already the row's identity. A row
    without a `kickoff_utc` stamp is not a row nobody knows about - refusing it for the missing stamp is the guard
    guessing, and letting it pass is the guard guessing the other way. It reads the key.
    """
    parts = str(match_key or '').split('|')
    if len(parts) < 2:
        return None
    date, clock = parts[0].strip(), parts[1].strip()
    if len(date) != 10 or len(clock) < 4:
        return None
    return _parse('%sT%s:00Z' % (date, clock[:5]))


def kickoff_age_min(row, now_utc):
    """Minutes since this row's own kickoff, or None when the row carries no readable kickoff.

    The row's `kickoff_utc` first; the key's own time when the stamp is missing (parent 23:05 EET).
    """
    if not isinstance(row, dict):
        return None
    now = _parse(now_utc) or _dt.datetime.now(_dt.timezone.utc)
    ko = _parse(row.get('kickoff_utc')) or kickoff_from_key(row.get('match_key'))
    if ko is None:
        return None
    return (now - ko).total_seconds() / 60.0


def in_window(row, now_utc, window_min):
    """Whether a started row is still inside the window in which it is a match on a screen.

    A row with no readable kickoff is NOT in the window: it cannot prove it is current, and a rule that keeps
    everything it cannot read keeps the file growing forever. A row that has not started yet is not this rule's
    business - `live_scope` already keeps upcoming fixtures.
    """
    age = kickoff_age_min(row, now_utc)
    if age is None:
        return False
    # 2026-12-15 (parent 22:57 Cairo): a kickoff that has not happened yet is not inside this window. `age` is
    # NEGATIVE for a future fixture, and `age < window_min` was true for every one of them - so the guard kept every
    # future row, and refused a build that re-keyed one. The docstring above already said a row that has not started
    # is not this rule's business; the code now says it too. A row that has started and is inside the window is
    # unchanged, and a row past it still leaves.
    if age < 0:
        return False
    return age < window_min
