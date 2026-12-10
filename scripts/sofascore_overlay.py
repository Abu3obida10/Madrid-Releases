#!/usr/bin/env python3
"""SofaScore sides for the published expected_lineups.json, only where 365 published no XI.

Owner 2026-12-09 13:41 Cairo (parent): the lane's SofaScore pass gave 17 `both` fixtures today and the published file
gave 15; the two extra were Egyptian league matches, the league the 365 source almost never carries. The overlay lived
in /tmp, so the file the app reads never had it. This module is the same rule set, with no /tmp path in it: it takes
the fixtures, a payload and a clock, and returns what it did.

Rules, all carried from the lane's overlay and its owner decisions:
  - 365 first. A side that already has starters is never touched and never blended.
  - Where BOTH sources have an eleven for a side, they are compared by surname. Fewer than AGREE_MIN of 11 in common
    is a conflict: the row says so (`ss_conflict`, with both lists) and 365 stays. Nothing is picked by taste.
  - A side is added only with a full eleven. A partial list is recorded (`ss_partial`), never drawn.
  - The payload carries its own read time. Past MAX_AGE_S it is not used at all, and the run says `stale`; a side is
    never carried from an earlier build, because the publisher has no earlier pass to vouch for it.
  - The state of every row the payload mentions is written on the row: `xi_available`, `none_in_source` (asked, the
    source has nothing), `not_in_source` (the fixture is not in SofaScore), `unreachable` (we could not ask).
  - SofaScore ids are namespaced `ss:` so they can never resolve as a 365 id; there are no x/y, so no pitch.
"""
import datetime as dt
import json
import os

PAYLOAD_PATH = 'data/sofascore_lineups.json'
# The window is deliberately wide: there is no writer for this payload yet, so no cadence is known, and a tight
# number hides a slow writer instead of showing it (3 hours would reject a payload that is still
# correct for a 20:00 kick-off read at 12:00). Real accuracy comes per fixture, from the fixture's own state: a
# payload that names the eleven of a match that already kicked off is wrong, not late. Do not narrow this back to
# three hours thinking it is a correction.
MAX_AGE_S = 24 * 3600
AGREE_MIN = 9
SOURCE = 'sofascore'
PHOTO = 'https://img.sofascore.com/api/v1/player/%s/image'
POS = {'G': ('GK', 'حارس مرمى'), 'D': ('DF', 'الدفاع'), 'M': ('MF', 'الوسط'), 'F': ('FW', 'الهجوم')}


def _parse(ts):
    try:
        t = dt.datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def load_payload(path, now, max_age_s=MAX_AGE_S):
    """(payload or None, status, age_s). status: applied | missing | unreadable | stale | no_read_time."""
    if not os.path.exists(path):
        return None, 'missing', None
    try:
        payload = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return None, 'unreadable', None
    t = _parse((payload or {}).get('read_at'))
    if not t:
        return None, 'no_read_time', None
    age = (now - t).total_seconds()
    if age > max_age_s:
        return None, 'stale', int(age)
    return payload, 'applied', int(age)


def surname(name):
    parts = (name or '').lower().replace('-', ' ').replace('.', ' ').split()
    return parts[-1] if parts else ''


def agree(a, b):
    x, y = surname(a), surname(b)
    if not x or not y:
        return False
    if x == y:
        return True
    if len(x) >= 4 and len(y) >= 4 and (x in y or y in x):
        return True
    return len(x) >= 5 and len(y) >= 5 and x[0] == y[0] and abs(len(x) - len(y)) <= 2 and x[:4] == y[:4]


def compare(ours, theirs):
    """How many of our eleven the other source names, and who is only on one side."""
    n = sum(1 for a in ours if any(agree(a, b) for b in theirs))
    return {'agree': n, 'of': len(ours),
            'only_365': [a for a in ours if not any(agree(a, b) for b in theirs)],
            'only_sofascore': [b for b in theirs if not any(agree(a, b) for a in ours)]}


def players(rows, crosswalk=None):
    """The eleven, with the Arabic name read from an Arabic source by id - never the sheet's own transliteration.

    Owner 2026-12-10 (parent): 44 players published with `name_ar_source: sofascore` carried the source's machine
    transliteration («Ahmed El Aash» -> «أحمد العاش» where 365 prints «أحمد العش»). The Arabic name is now copied
    from 365 for the same athlete, joined by his 365 id (`scripts/player_id_365.py`, which stores the link);
    a player with no such link keeps his Latin name and says `name_ar_source: latin`. The sheet's own Arabic is not
    written anywhere: `tests/test_details_no_generated_names.py` is the rule - a rule-built spelling is not carried
    beside the value, because a field that exists gets drawn by some consumer.
    """
    out = []
    for p in rows or []:
        code, label = POS.get((p.get('pos') or '').upper(), ('', ''))
        pid = p.get('id')
        num = p.get('num')
        link = (crosswalk or {}).get('ss:%s' % pid) if pid else None
        name_ar = (link or {}).get('name_ar')
        out.append({
            'player_id': ('ss:%s' % pid) if pid else None,
            'player_id_source': SOURCE,
            'shirt_number': int(num) if str(num or '').isdigit() else num,
            # `name_ar` is the field the card prints, so a player with no Arabic name carries his Latin name there
            # and says `name_ar_source: latin` - the shape the 290 Latin rows in the published file already have.
            'name_ar': name_ar or p.get('name'),
            'name_ar_source': '365scores' if name_ar else 'latin',
            'name_ar_365_id': (link or {}).get('player_365_id'),
            'name_latin': p.get('name'),
            'position': code,
            'position_ar': label,
            'photo': (PHOTO % pid) if pid else None,
            'photo_thumb': (PHOTO % pid) if pid else None,
            'x': None, 'y': None,
        })
    return out


def row_state(r):
    ls = r.get('ls')
    n = sum(len((r.get(s) or {}).get('players') or []) for s in ('home', 'away'))
    # Asked or not, before anything else: a search that never answered leaves no `ev`, exactly like a fixture the
    # source does not carry, and only the payload can tell the two apart. Without this, a blocked run publishes
    # «not in the source» for every fixture it never reached. Measured 2026-12-10: the API answered 403 to the
    # resolver's machine for every endpoint, and this is the label that would have carried it to the screen.
    # Both names on purpose: the payload's own word is `unreachable` now, and a payload written before that rename
    # says `could_not_ask`. Drop the second name once every producer writes the first - a reader that keeps a dead
    # word is how a third vocabulary starts.
    if {'unreachable', 'could_not_ask'} & {r.get('state_h'), r.get('state_a')}:
        return 'unreachable'
    searched = r.get('searched') or {}
    if searched.get('h') is False or searched.get('a') is False:
        return 'unreachable'
    if not r.get('ev'):
        return 'not_in_source'
    if ls == 404 or (ls == 200 and n == 0):
        return 'none_in_source'
    if ls is None or (isinstance(ls, int) and ls >= 400):
        return 'unreachable'
    return 'xi_available'


def apply(fixtures, payload, status, read_age_s=None, ever_prev=None, crosswalk=None):
    """Write the SofaScore verdicts and sides onto `fixtures` in place. Returns the counts the run publishes.

    `status` is load_payload's verdict. With no usable payload nothing is added and the summary says why, so "we
    did not ask" is never confused with "the source has nothing".
    """
    summary = {'payload': status, 'age_s': read_age_s, 'rows_in_payload': 0, 'sides_added': 0, 'fixtures_added': 0,
               'compared': 0, 'conflicts': 0, 'partial_sides': 0,
               'states': {}}
    if payload is None:
        return summary
    read_at = payload.get('read_at')
    rows = {r['k']: r for r in (payload.get('rows') or []) if r.get('k')}
    summary['rows_in_payload'] = len(rows)
    ever_prev = ever_prev or {}
    for f in fixtures:
        key = f.get('match_key')
        r = rows.get(key)
        if not r or f.get('state') in ('not_mapped',):
            continue
        st = row_state(r)
        f['ss_state'] = st
        summary['states'][st] = summary['states'].get(st, 0) + 1
        confirmed = bool(r.get('confirmed'))
        added = []
        check = {}
        partial = {}
        for s in ('home', 'away'):
            theirs = (r.get(s) or {}).get('players') or []
            mine = f.get(s) or {}
            if mine.get('starters'):
                if len(theirs) >= 11:
                    check[s] = compare([p.get('name_latin') for p in mine['starters']],
                                       [p.get('name') for p in theirs])
                continue
            if len(theirs) < 11:
                if theirs:
                    partial[s] = len(theirs)
                continue
            sd = r.get(s) or {}
            f[s] = {
                'team_name_ar': f.get('%s_name_ar' % s),
                'team_id': None,
                'status': 'confirmed' if confirmed else 'predicted',
                'status_label_ar': 'مؤكدة' if confirmed else 'متوقعة',
                'status_source_ar': 'سوفا سكور',
                'formation': sd.get('formation') or sd.get('f'),
                'has_field_positions': False,
                'source': SOURCE,
                'source_url': 'https://www.sofascore.com/event/%s' % r.get('ev'),
                'source_page_url': 'https://www.sofascore.com/event/%s' % r.get('ev'),
                'event_id': r.get('ev'),
                'first_seen_utc': read_at,
                'first_seen_ever_utc': (f.get('first_seen_ever') or {}).get(s) or ever_prev.get((key, s)) or read_at,
                'sources_seen': [SOURCE],
                'single_source': True,
                'starters': players(theirs, crosswalk),
                'bench': [],
            }
            (f.setdefault('first_seen_ever', {}))[s] = f[s]['first_seen_ever_utc']
            xs = dict(f.get('xi_state') or {})
            xs[s] = 'parsed'
            f['xi_state'] = xs
            added.append(s)
        if check:
            f['ss_check'] = check
            summary['compared'] += 1
            if min(c['agree'] for c in check.values()) < AGREE_MIN:
                f['ss_conflict'] = True
                summary['conflicts'] += 1
        if partial:
            f['ss_partial'] = partial
            summary['partial_sides'] += len(partial)
        if added:
            both = bool((f.get('home') or {}).get('starters') and (f.get('away') or {}).get('starters'))
            f['state'] = 'both' if both else 'one_side'
            f['checked_at'] = read_at
            f['source_has_lineups'] = True
            f.pop('reason_ar', None)
            f['source'] = SOURCE if len(added) == 2 else 'mixed'
            f['source_url'] = 'https://www.sofascore.com/event/%s' % r.get('ev')
            summary['sides_added'] += len(added)
            summary['fixtures_added'] += 1
    return summary
