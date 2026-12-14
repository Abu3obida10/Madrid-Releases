#!/usr/bin/env python3
"""Name a goal the centre published without a player, from the 365 game's own event by player id.

Owner 2026-12-14 (parent 09:34 Cairo): 41 published goals carry no player name, and a goal with no name is a tab
that is missing a row. The centre publishes the goal and does not print who scored it; 365's game payload carries
the same goal as an event with a `playerId`, and `/web/athletes/?athletes=<id>` prints the name for that id.

The link is an id, never a spelling, and the event is found by the minute and the side the centre already printed:
exactly one goal event at that minute on that side is the answer; zero, or two goals in the same minute, is a written
reason and the name stays null. A name 365 prints in Latin letters is not an Arabic name and is not published.

Usage:
  name_the_unnamed_goals.py            report what it would name
  name_the_unnamed_goals.py --write    ask 365 and write data/unnamed_goal_names.json
"""
import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_match_scorers import REASON_URL, resolve_game_ids  # noqa: E402  the game payload this repo already reads

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, 'match_scorers.json')
OUT = os.path.join(ROOT, 'data', 'unnamed_goal_names.json')
HEALTH = os.path.join(ROOT, 'health', 'unnamed_goal_names.json')
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36')
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
ATHLETES = 'https://webws.365scores.com/web/athletes/?' + P + '&athletes=%s'
ARABIC = re.compile(r'[\u0600-\u06FF]')


def get_json(url):
    try:
        req = urllib.request.Request(urllib.parse.quote(url, safe=':/?&=%,'),
                                     headers={'User-Agent': UA, 'Accept': 'application/json',
                                              'Accept-Language': 'ar'})
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode('utf-8', 'replace'))
    except Exception:                       # noqa: BLE001 - a refusal is a reason on the row, not a crash
        return None


def goal_events(game):
    """[(minute, added, side, player id)] for every goal 365 lists in the game payload."""
    out = []
    home = str((game.get('homeCompetitor') or {}).get('id') or '')
    for e in game.get('events') or []:
        if (e.get('eventType') or {}).get('id') != 1:
            continue
        try:
            minute = int(float(e.get('gameTime')))
        except (TypeError, ValueError):
            continue
        side = 'home' if str(e.get('competitorId')) == home else 'away'
        out.append((minute, int(e.get('addedTime') or 0), side, e.get('playerId')))
    return out


def match_name(minute, side, events):
    """(player id, None) or (None, reason) for one goal the centre printed without a name."""
    hits = [e for e in events if e[2] == side and (e[0] == minute or e[0] + e[1] == minute)]
    if not hits:
        return None, 'no_goal_event_at_that_minute_on_that_side'
    if len(hits) > 1:
        return None, 'more_than_one_goal_in_that_minute'
    pid = hits[0][3]
    if not pid:
        return None, 'the_goal_event_carries_no_player_id'
    return pid, None


def athlete_name(pid, members, cache):
    """(name, None) or (None, reason). The game's own members list first: it names every player on the pitch.

    Measured 2026-12-14: `/web/athletes/?athletes=<id>` answers for the ids in its own current space (79873 ->
    مصطفى شوبير) and returns an empty body for the ids these older games print (75456578 -> `{"lastUpdateId":0}`),
    while the game payload itself carries that same id in `members` with the name 365 prints for it. So the name is
    read from the payload that printed the goal, and the endpoint is only a second look for an id the list misses.
    """
    if pid in cache:
        return cache[pid]
    name = ((members or {}).get(str(pid)) or {}).get('name') or ''
    name = name.strip()
    if name:
        cache[pid] = (name, 'game_members')
        return cache[pid]
    d = get_json(ATHLETES % pid) or {}
    got = (d.get('athletes') or [{}])[0] or {}
    name = (got.get('name') or '').strip()
    cache[pid] = (name, 'athletes_endpoint') if name else (None, 'no_name_for_that_player_id_anywhere')
    return cache[pid]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--doc', default=DOC)
    args = ap.parse_args()
    doc = json.load(open(args.doc, encoding='utf-8'))
    want = []
    for r in doc.get('rows') or []:
        unnamed = [g for g in (r.get('scorers') or []) if not (g.get('player_name_ar') or '').strip()]
        if unnamed:
            want.append((r, unnamed))
    print('rows with an unnamed goal: %d | unnamed goals: %d' % (len(want), sum(len(u) for _, u in want)))
    found, why, cache, games, members = [], {}, {}, {}, {}
    # 2026-12-14 (parent 09:34 Cairo): every one of these rows is parsed from the centre, so the fallback never
    # asked 365 for a game id - the row needed no list. A name still needs the game, so the ids are resolved here
    # for the rows that have none, by the two team ids and the kickoff, and never by a name.
    need_ids = [r['match_key'] for r, _u in want if not r.get('game_365_id')]
    resolved, id_why = (resolve_game_ids(need_ids, json_fetch=get_json) if need_ids else ({}, {}))
    print('game ids resolved for the unnamed rows: %d of %d | reasons: %s'
          % (len(resolved), len(need_ids), json.dumps({k: v for k, v in list(id_why.items())[:4]}, ensure_ascii=False)))
    for r, unnamed in want:
        gid = r.get('game_365_id') or (resolved.get(r['match_key']) or {}).get('game_id')
        if not gid:
            for g in unnamed:
                why['%s|%s|%s' % (r['match_key'], g.get('minute'), g.get('side'))] = 'no_365_game_id_on_the_row'
            continue
        if gid not in games:
            payload = get_json(REASON_URL % gid) or {}
            g = payload.get('game') or {}
            games[gid] = goal_events(g)
            members[gid] = {str(m.get('id')): m for m in g.get('members') or []}
        for g in unnamed:
            pid, reason = match_name(int(g.get('minute') or -1), g.get('side'), games[gid])
            if pid is None:
                why['%s|%s|%s' % (r['match_key'], g.get('minute'), g.get('side'))] = reason
                continue
            name, how = athlete_name(pid, members.get(gid), cache)
            if name is None:
                why['%s|%s|%s' % (r['match_key'], g.get('minute'), g.get('side'))] = how
                continue
            found.append({'match_key': r['match_key'], 'minute': g.get('minute'), 'side': g.get('side'),
                          'player_365_id': pid, 'name_ar': name, 'game_id': str(gid),
                          'source_url': ('https://webws.365scores.com/web/game/?%s&gameId=%s' % (P, gid))
                          if how == 'game_members' else (ATHLETES % pid),
                          'named_from': how,
                          'name_script': 'arabic' if ARABIC.search(name) else 'latin',
                          'resolved_at': __import__('datetime').datetime.now(
                              __import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
    print('named: %d | reasons: %s' % (len(found), json.dumps(
        {k: v for k, v in list(why.items())[:8]}, ensure_ascii=False)))
    from collections import Counter
    print('reason counts:', dict(Counter(why.values())))
    os.makedirs(os.path.dirname(HEALTH), exist_ok=True)
    json.dump({'rows_with_an_unnamed_goal': len(want),
               'unnamed_goals': sum(len(u) for _, u in want), 'named': len(found),
               'reasons': dict(Counter(why.values())), 'detail': why},
              open(HEALTH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if not args.write:
        for f in found[:5]:
            print('  would name', f['match_key'], f['minute'], f['side'], '->', f['name_ar'], f['player_365_id'])
        return
    try:
        old = json.load(open(OUT, encoding='utf-8'))
    except (OSError, ValueError):
        old = {'schema': 'unnamed-goal-names/1', 'entries': []}
    have = {(e['match_key'], e['minute'], e['side']): e for e in old.get('entries') or []}
    for f in found:
        have[(f['match_key'], f['minute'], f['side'])] = f
    old['entries'] = list(have.values())
    json.dump(old, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('wrote %s: %d entries' % (OUT, len(old['entries'])))


if __name__ == '__main__':
    main()
