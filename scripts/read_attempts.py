"""One read record for every lane that reads a page, in one shape: {at, url, outcome, lane}.

Owner 2026-12-13 (parent): "لو مش قادرين نقول مقروءة، يبقى مش مقروءة من ناحية الحارس". The centre's absence guard
could only see the 365scores read record, so 144 cells that say a page was read carried no attempt from that lane and
the guard could not decide about them. A record per lane means every consumer has to know every lane's shape; this
module converts the lanes that read a stadium, a referee or a score into one list per fixture.

Nothing here reads the network or writes a file. A lane whose record is in a shape of its own is converted below -
converted, not skipped: a lane that is silently ignored reads exactly like a lane that never ran.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

GAME_365 = ('https://webws.365scores.com/web/game/?appTypeId=5&langId=27'
            '&timezoneName=Africa/Cairo&userCountryId=21&gameId=%s')


def _load(path):
    try:
        with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _attempt(at, url, outcome, lane):
    return {'at': at or None, 'url': url or None, 'outcome': outcome or 'read', 'lane': lane}


def from_365_game_page():
    """data/venue_referee_365_reads.json: one read per fixture, with the game id the url is rebuilt from."""
    doc = _load('data/venue_referee_365_reads.json')
    out = {}
    for key, rec in (doc.get('reads') or {}).items():
        if not isinstance(rec, dict):
            continue
        at = rec.get('read_at_utc') or rec.get('score_read_at_utc')
        gid = rec.get('game_365_id')
        url = (rec.get('read_attempt') or {}).get('url') or (GAME_365 % gid if gid else None)
        out.setdefault(str(key), []).append(_attempt(at, url, 'read', '365scores game page'))
    for rec in (doc.get('failed') or []):
        key = str((rec or {}).get('match_key') or '')
        if key:
            out.setdefault(key, []).append(_attempt((rec.get('read_attempt') or {}).get('at'),
                                                    (rec.get('read_attempt') or {}).get('url'),
                                                    'failed', '365scores game page'))
    return out


def from_referee_fill():
    """pipeline/referee_fill.json: a read that named a referee, with the page and the moment it was read."""
    doc = _load('pipeline/referee_fill.json')
    out = {}
    for rec in (doc.get('rows') or []):
        if not isinstance(rec, dict):
            continue
        prov = rec.get('referee_provenance') or {}
        if not prov.get('read_at_utc'):
            continue
        out.setdefault(str(rec.get('match_key') or ''), []).append(
            _attempt(prov.get('read_at_utc'), prov.get('source_url'), 'read', 'ysscores match page'))
    return out


def from_venue_fill():
    """pipeline/venue_fill.json: a read that named a stadium."""
    doc = _load('pipeline/venue_fill.json')
    out = {}
    for rec in (doc.get('rows') or []):
        if not isinstance(rec, dict):
            continue
        prov = rec.get('stadium_provenance') or {}
        if not prov.get('read_at_utc'):
            continue
        out.setdefault(str(rec.get('match_key') or ''), []).append(
            _attempt(prov.get('read_at_utc'), prov.get('source_url'), 'read', 'venue fill page'))
    return out


def from_filgoal_pages():
    """data/filgoal_match_pages.json: an attempt that may have failed to find the page at all."""
    doc = _load('data/filgoal_match_pages.json')
    out = {}
    for key, rec in (doc.get('matches') or {}).items():
        if not isinstance(rec, dict):
            continue
        at = rec.get('last_attempt_at') or rec.get('read_at_utc')
        if not at:
            continue
        outcome = 'failed' if rec.get('error') else 'read'
        out.setdefault(str(key), []).append(_attempt(at, rec.get('url'), outcome, 'filgoal match page'))
    return out


def from_ys_hand_reads():
    """data/ys_past_reads.json: pages read by hand, which is still a read."""
    doc = _load('data/ys_past_reads.json')
    out = {}
    for rec in (doc.get('reads') or []):
        if not isinstance(rec, dict):
            continue
        out.setdefault(str(rec.get('match_key') or ''), []).append(
            _attempt(rec.get('fetched_at'), rec.get('url'), 'read', 'ysscores match page (hand read)'))
    return out


LANES = (from_365_game_page, from_referee_fill, from_venue_fill, from_filgoal_pages, from_ys_hand_reads)


def attempts():
    """match_key -> every recorded attempt on it, newest first, each {at, url, outcome, lane}."""
    out = {}
    for lane in LANES:
        for key, rows in lane().items():
            if not key:
                continue
            out.setdefault(key, []).extend(rows)
    for key in out:
        out[key].sort(key=lambda a: (a.get('at') or ''), reverse=True)
    return out


def latest(key, all_attempts=None):
    rows = (all_attempts if all_attempts is not None else attempts()).get(str(key)) or []
    return rows[0] if rows else None
