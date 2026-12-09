"""One place that decides a match_live row's identity: (home_id, away_id).

Owner 2026-12-07: match_live.json has two writers - live_from_lane.py every five minutes and live_job.py hourly,
which rebuilds every row from match_channels.json - and only the first derived home_id/away_id at all. So an id
fill lived on one writer's rows and vanished on the other's rebuild, which is how the app's detail screens went
back to empty after a repair. Both writers call row_ids() now, so the fill sits where the rows are built.

The rule never changes: an id comes from data that already names the club, and a row with no such data keeps
None and is counted. A guessed identity is worse than none.
"""
import re

import match_identity  # the one place the key string is formatted (match_identity.match_key)

_YS = re.compile(r'ys:(\d+)')
_KO = re.compile(r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})')
_HASH = re.compile(r'\|([xh][0-9a-f]{6})\|([xh][0-9a-f]{6})')


def _ys(value):
    if value in (None, '', 0, '0', 'None'):
        return None
    s = str(value)
    m = _YS.search(s)
    if m:
        return 'ys:%s' % m.group(1)
    return 'ys:%s' % s if s.isdigit() else None


def row_ids(row, feed_row=None):
    """(home_id, away_id) for a match_live row, from the row itself and then from its match_channels row."""
    h, a = _ys((row or {}).get('ys_home_team_id')), _ys((row or {}).get('ys_away_team_id'))
    if h and a:
        return h, a
    src = feed_row or {}
    fh, fa = _ys(src.get('ys_home_team_id')), _ys(src.get('ys_away_team_id'))
    if fh and fa:
        return fh, fa
    m = _YS.findall(str(src.get('canon') or ''))
    if len(m) >= 2:
        return 'ys:%s' % m[0], 'ys:%s' % m[1]
    m = _HASH.search(str(src.get('match_key') or ''))
    if m:
        return 'x%s' % m.group(1)[1:], 'x%s' % m.group(2)[1:]
    return h, a


def row_canon(row, home_id, away_id):
    """The canon this row's own data supports: the kickoff it states, and the two ids it carries.

    Owner 2026-12-07: fourteen served live rows carried both ids and no canon, so the centre could not derive their
    ids (build_match_center.py:348 reads canon when the id is null). That is the hole the Orlando row had, fourteen
    times over. A canon is only ever built from a kickoff the row already states and ids the row already carries: a
    postponed row has no kickoff, so it gets no canon here rather than a guessed one.
    """
    if not (home_id and away_id):
        return None
    kickoff = str((row or {}).get('kickoff_utc') or (row or {}).get('kickoff') or '')
    if not _KO.match(kickoff):
        return None
    # the time half comes from match_identity, so a live row and a channel row spell the same kickoff the same way
    return match_identity.canon_key(kickoff, home_id, away_id)


def row_key(date, kickoff_utc, home_id, away_id, fallback=None):
    """(key, shape): the centre's key shape when the row carries both ys ids, else the key it already had.

    Owner 2026-12-07 (parent): build match_key from the ys ids when the row has them, and only fall back to the name
    shape when it does not, recording which shape was used. 262 of the 285 served rows carried a non-null
    ys_match_id and still keyed on club names, so 4 of them joined the centre by their own match_key and 277 only
    through legacy_keys - a lookup nobody performs. That is the shared key shape abandoned while still appearing to
    be in use, the same shape as channel_key() writing a display value into channel_id.

    The shape is `match_identity.match_key`'s - the one formatter, which this function calls: date|HH:MM|ys:home|ys:away,
    HH:MM in UTC from the row's own kickoff. It used to name `forward_walk.build_key` as the owner of the rule, which
    was a second name for the same shape and the thing the shared module exists to remove (owner 2026-12-09). A row
    with no kickoff keeps the key it had here rather than inventing a time.
    """
    ko = _KO.match(str(kickoff_utc or ''))
    day = date or (ko.group(1)[:10] if ko else None)
    if home_id and away_id and ko and day:
        # formatted by match_identity.match_key, never here: a second copy of the format is what made the served
        # files disagree about the same fixture in the first place
        return match_identity.match_key(day, ko.group(1), home_id, away_id), 'ys'
    return fallback, ('name' if fallback else None)


def rekey_map(channel_rows):
    """legacy key -> the one channel key that claims it. A key two channel rows claim is not a mapping.

    Owner 2026-12-07: every match_live row was keyed by the retired slug key while the centre is keyed by the ys pair,
    so not one live row joined the centre by its own key and all 232 that joined at all did so through legacy_keys -
    a lookup nobody performs. The mapping is the tree's own statement about which keys mean the same fixture.
    """
    claims = {}
    for r in channel_rows or []:
        cur = (r or {}).get('match_key')
        if not cur:
            continue
        for lk in (r.get('legacy_keys') or []):
            if lk and lk != cur:
                claims.setdefault(lk, set()).add(cur)
    return {k: next(iter(v)) for k, v in claims.items() if len(v) == 1}


def ambiguous_keys(channel_rows):
    """legacy keys that more than one channel row claims: a first leg and a return leg, sides swapped."""
    claims = {}
    for r in channel_rows or []:
        cur = (r or {}).get('match_key')
        for lk in ((r or {}).get('legacy_keys') or []):
            if lk and lk != cur:
                claims.setdefault(lk, set()).add(cur)
    return {k: sorted(v) for k, v in claims.items() if len(v) > 1}


def rekey_rows(rows, channel_rows):
    """Move every live row to the channel row's current key. Only the key changes.

    The retired key is kept in `rekeyed_from`, so the row can still be found by what it used to be called and no
    lookup path is closed. A row whose key two channel rows claim is left exactly as it is: picking one would put a
    live score on the wrong fixture. A row whose key no channel row claims is left as it is and counted.
    """
    mapping = rekey_map(channel_rows)
    amb = ambiguous_keys(channel_rows)
    current = {(r or {}).get('match_key') for r in channel_rows or []}
    taken = {(r or {}).get('match_key') for r in rows or []}
    moved, ambiguous, unjoinable, collisions = [], [], [], []
    for row in rows or []:
        old = (row or {}).get('match_key')
        new = mapping.get(old)
        if not new:
            if old in amb:
                ambiguous.append(old)
            elif old not in current:
                unjoinable.append(old)
            continue
        if new in taken:
            # the file already carries the fixture under its current key: moving this row would make two rows one
            collisions.append((old, new))
            continue
        row['match_key'] = new
        row['rekeyed_from'] = old
        taken.discard(old)
        taken.add(new)
        moved.append((old, new))
    return moved, ambiguous, unjoinable, collisions


def match_id_of_row(row, value=None, fill_from_url=False):
    """The ys match id this row can prove, or None when the number it carries is one of its own two team ids.

    Owner 2026-12-09 (parent 14:54): the rule lived in two files and neither of them was the writer. live_job.py and
    build_match_stats.py each guarded a number against the fixture's team ids, while live_from_lane.py - the writer
    that touches match_live.json every five minutes - copied ys_match_id from the published file untouched, so 69 of
    340 rows kept a team id and match_stats served 36 rows carrying it in fotmob_match_id. One body here, called by
    all three, so the writer and the guards cannot drift apart again.

    A number equal to one of the fixture's own team ids is not a match id by definition. The row's own page url
    carries the real id on all 69 of them (`/match/<id>/`), so that is where it is read from. `fill_from_url` is for
    the caller that also takes an id from the page when the field is empty (live_job); the repair callers leave it
    off, because a row that already carries a number is the only one they may change.
    """
    r = row or {}
    raw = r.get('ys_match_id') if value is None else value
    v = '' if raw is None else str(raw)
    teams = set()
    for part in str(r.get('match_key') or '').split('|'):
        if part.startswith('ys:'):
            teams.add(part[3:])
    for slot in ('home_id', 'away_id', 'ys_home_team_id', 'ys_away_team_id'):
        t = str(r.get(slot) or '')
        if t:
            teams.add(t[3:] if t.startswith('ys:') else t)
    if v and v not in teams:
        return v
    if not v and not fill_from_url:
        return v or None
    m = re.search(r'/match/(\d+)', str(r.get('source_url') or ''))
    return m.group(1) if m else None
