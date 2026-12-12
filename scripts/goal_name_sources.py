"""A second source for a scorer name: the centre row this repository already publishes.

The lane names a goal from the 365 game payload. When that payload has no name for the goal -
a lower-division match, a fetch that ran out of budget - the row is published as "هدف <team>",
which is honest but is not a scorer.

match_center.json already carries scorers per match, read from a different source, and it is
already in the tree on every run, so asking it costs nothing. This module asks it strictly:

  * the same side, and
  * a minute within CENTRE_MINUTE_TOLERANCE,

and nothing else. A row that matches by position alone is refused: a name on the wrong goal is
worse than "هدف <team>", because the second reads as a source that has not named the scorer yet
and the first reads as a fact.

Owner 2026-12-12 (parent): measured on the 62 unnamed goals, strict matching recovers 17;
order-only matching would have added 3 guesses whose minute gaps were 16, 35 and 39. The 45
that remain have no name in any file this repository reads - a source limit, not a defect.
"""
import re

CENTRE_MINUTE_TOLERANCE = 3

_YS_ID = re.compile(r'ys:\d+')


def _apply(rule, name):
    """The Arabic name rule, asked and never trusted to succeed: a rule that raises or
    returns nothing leaves the name exactly as the source printed it."""
    try:
        return (rule(name) if rule else None) or name
    except Exception:
        return name


def _centre_index(centre):
    """({match_key: row}, {frozenset(ys ids): row}) for one match_center document."""
    by_key, by_ids = {}, {}
    for row in (centre or {}).get('matches') or []:
        if not isinstance(row, dict):
            continue
        key = row.get('match_key')
        if key:
            by_key[key] = row
        ids = frozenset(_YS_ID.findall(str(key or '')))
        if len(ids) == 2:
            by_ids[ids] = row
    return by_key, by_ids


def centre_row_for(lane_key, by_key, by_ids):
    """The centre row for one lane match key, by the key itself or by its two ys ids.

    match_live's keys and the centre's are the same shape today, but a postponed or rekeyed
    row is not, so the two ids are the join that survives both.
    """
    row = by_key.get(lane_key)
    if row:
        return row
    ids = frozenset(_YS_ID.findall(str(lane_key or '')))
    return by_ids.get(ids) if len(ids) == 2 else None


def scorer_for(event, row, used):
    """(scorer, position) for one lane goal from one centre row, or (None, None).

    Strict on purpose: same side, a whole minute within CENTRE_MINUTE_TOLERANCE, exactly one
    candidate. Two candidates inside the window is ambiguous and is refused, not guessed.
    """
    side = event.get('team')
    minute = event.get('minute')
    if side not in ('home', 'away') or not isinstance(minute, int) or isinstance(minute, bool):
        return None, None
    pool = ((row or {}).get('scorers') or {}).get(side) or []
    hits = []
    for i, s in enumerate(pool):
        if not isinstance(s, dict):
            continue
        name, m = s.get('player'), s.get('minute')
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(m, int) or isinstance(m, bool):
            continue
        if (side, i) in used:
            continue
        if abs(m - minute) <= CENTRE_MINUTE_TOLERANCE:
            hits.append((i, s))
    if len(hits) != 1:
        return None, None
    return hits[0][1], hits[0][0]


def fill_from_match_centre(lane, centre, arabic=None):
    """Name every still-unnamed lane goal from match_center, strictly. Returns how many it filled.

    `arabic` is the name rule (player_names_rule.arabic_from_map), applied to every name this
    fills: the same rule the 365 path and the published row go through, so a Latin name cannot
    reach the screen down this path either. An event that already carries a name is never
    touched, and the name it already has is never replaced.
    """
    by_key, by_ids = _centre_index(centre)
    if not by_key and not by_ids:
        return 0
    filled = 0
    for key, match in (lane.get('matches') or {}).items():
        row = centre_row_for(key, by_key, by_ids)
        if not row:
            continue
        used = set()
        for e in match.get('events') or []:
            if not isinstance(e, dict) or e.get('type') != 'goal':
                continue
            if e.get('player') or e.get('player_name'):
                continue
            scorer, pos = scorer_for(e, row, used)
            if not scorer:
                continue
            name = _apply(arabic, scorer['player'].strip())
            e['player_name'] = name
            e['player'] = name
            e['name_state'] = 'resolved'
            e['name_source'] = 'match_center'
            e.pop('name_missing_reason', None)
            assist = scorer.get('assist')
            if isinstance(assist, str) and assist.strip():
                e['assist_name'] = _apply(arabic, assist.strip())
            used.add((e.get('team'), pos))
            filled += 1
    return filled
