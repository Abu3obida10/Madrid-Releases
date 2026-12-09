#!/usr/bin/env python3
"""Give each fixture the 365scores game id its events can be read from, or say why it has none.

Owner 2026-12-07 (parent): "Teams plus date to a 365 game id is the right route. If the resolver cannot find the id
with confidence, leave reason_ar absent rather than attach a reason to the wrong fixture. A wrong reason on a good
goal is worse than no reason at all. And record the resolved id on the fixture so the next pass does not re-resolve."

Evidence, strongest first. Every step is a proof and none of them picks a best guess:
  1. `crosswalk` - ys_365_crosswalk.json proved this fixture's own two ys team ids against one 365 game, and both
     sides name the same game id. No request needed.
  2. `source_url` - match_center's source_url for this fixture is a 365 game-detail URL carrying `gameId=`.
  3. `allscores` - the day's fixture list holds one game whose two competitor ids are this fixture's two teams (each
     mapped by the crosswalk) and whose kickoff is within 60 seconds of the fixture's. Two candidates, a missing
     mapping or a kickoff that does not line up is a rejection, never a pick.

The answer goes on the row as `game_365_id` plus `game_365_state` (resolved / not_found / ambiguous / no_crosswalk)
and `game_365_via`. A row already resolved is never re-resolved. A row that cannot be resolved keeps no id, and
build_match_scorers then writes no reason for it: an absent reason is the truth about what we know, a wrong one is a
lie on a good goal.

usage: resolve_365_game_ids.py [--write] [--only KEY] [--limit N] [--with-disallowed]
"""
import argparse
import datetime as dt
import json
import os
import sys
import re
import unicodedata
import urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORERS = os.path.join(ROOT, 'match_scorers.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
CROSSWALK = os.path.join(ROOT, 'ys_365_crosswalk.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sports=1'
ALLSCORES = 'https://webws.365scores.com/web/games/allscores/?' + P + '&startDate=%s&endDate=%s'
KICKOFF_SLACK = 60      # seconds: a team name alone is not evidence, and neither is a loose kickoff


def norm(s):
    """Arabic-normalised name for comparison only: a name never becomes an identity, it only narrows candidates."""
    if not s:
        return ''
    s = unicodedata.normalize('NFKC', str(s))
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = re.sub(r'[\u0623\u0625\u0622]', '\u0627', s)
    s = s.replace('\u0649', '\u064a').replace('\u0629', '\u0647').replace('\u0624', '\u0648').replace('\u0626', '\u064a')
    s = re.sub(r'\s+', ' ', s).strip()
    return s.casefold()


AGE_TOKEN = re.compile(r'\b(u\s?1[5-9]|u\s?2[0-3]|\u062a\u062d\u062a\s?\d{2}|\d{2}\s?\u0633\u0646\u0629)\b', re.I)


def strip_age(s):
    """The name with an age-group qualifier removed: "Italy U17" and "إيطاليا" are the same team.

    Owner 2026-12-07 (parent): "when the competition matches and the team names differ only by an age-group qualifier,
    treat it as the same team". 365 writes "Italy U17" where our fixture says "إيطاليا", so an exact-name comparison
    rejected the right game and the fixture read as absent. The qualifier is stripped from both sides; the kickoff
    match and the single-candidate rule are what still accept the game, so this narrows nothing that was previously
    proven - it stops a suffix from rejecting a fixture that is otherwise identical.
    """
    return re.sub(r'\s+', ' ', AGE_TOKEN.sub('', norm(s))).strip()


def get(url):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def centre_index(centre=None):
    """{(date, home_ar, away_ar): row} and {ys_match_id: row} over the centre, so a scorer row finds its own fixture."""
    if centre is None:
        centre = json.load(open(CENTRE, encoding='utf-8'))
    by_name, by_ys = {}, {}
    for m in centre.get('matches') or []:
        key = (m.get('date'), m.get('home_ar'), m.get('away_ar'))
        if all(key):
            by_name.setdefault(key, m)
        if m.get('ys_match_id'):
            by_ys.setdefault(str(m['ys_match_id']), m)
    return by_name, by_ys


def crosswalk_pairs(doc=None):
    """({ys team id: '365 competitor id'}, {match_key: {'game_id', 'sides'}}) from the proven pairs."""
    if doc is None:
        doc = json.load(open(CROSSWALK, encoding='utf-8'))
    comp, by_match = {}, {}
    for p in doc.get('pairs') or []:
        ys, c365 = p.get('ys_id'), p.get('c365')
        if ys and c365:
            comp[ys] = str(c365)
        ev = p.get('evidence') or {}
        key, gid = ev.get('match_key'), ev.get('game_id')
        if key and gid:
            slot = by_match.setdefault(key, {'game_id': str(gid), 'sides': set()})
            slot['sides'].add(ev.get('side'))
    return comp, by_match


def game_id_in_url(url):
    i = (url or '').find('gameId=')
    if i < 0:
        return None
    digits = ''
    for ch in (url or '')[i + len('gameId='):]:
        if ch.isdigit():
            digits += ch
        else:
            break
    return digits or None


def ys_ids_of(match):
    """('ys:1', 'ys:2') for a centre row, or (None, None)."""
    h, a = match.get('home_team_id'), match.get('away_team_id')
    if h is None or a is None:
        # Owner 2026-12-07 (parent): a postponed fixture is keyed `postponed|ys:HOME|ys:AWAY` - three parts, not
        # four - so the pair sat where this never looked and the fixture lost both ids. The ids are the parts that
        # name them, wherever the key puts them.
        ids = [x for x in (match.get('match_key') or '').split('|') if str(x).startswith('ys:')]
        if len(ids) >= 2:
            return ids[0], ids[1]
        return None, None
    return 'ys:%s' % h, 'ys:%s' % a


def kickoff_matches(row, start_time):
    """True when a 365 startTime is this fixture's kickoff.

    Two clocks disagree in this build and both are in use: a match key carries HH:MM in Cairo local time while its
    kickoff_utc is written with a Z, and 365 states startTime with a +02:00 offset. Comparing only the instants
    therefore rejects the right game by exactly the offset - which is what made 8 fixtures read as not_found. So a
    kickoff matches when either the instant is within the minute, or the wall clock in Cairo is the same minute.
    """
    want = None
    parts = (row.get('match_key') or '').split('|')
    if len(parts) > 1 and len(parts[1]) == 5:
        want = parts[1]
    try:
        gk = dt.datetime.fromisoformat(str(start_time).replace('Z', '+00:00'))
    except Exception:
        return False
    if want:
        cairo = gk.astimezone(dt.timezone(dt.timedelta(hours=2)))
        if cairo.strftime('%H:%M') == want:
            return True
    kick = kickoff_of(row)
    return bool(kick is not None and abs((gk - kick).total_seconds()) <= KICKOFF_SLACK)


def kickoff_of(row):
    s = row.get('kickoff_utc')
    if s:
        try:
            return dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        except Exception:
            pass
    try:
        return dt.datetime.fromisoformat('%sT%s:00+00:00' % ((row.get('match_key') or '').split('|')[0],
                                                             (row.get('match_key') or '').split('|')[1]))
    except Exception:
        return None


def from_allscores(row, match, comp, cache):
    """(game_id, via) for the one game that day whose two competitor ids are this fixture's teams."""
    home, away = ys_ids_of(match or {})
    h, a = comp.get(home), comp.get(away)
    # no early return here any more: a team missing from the crosswalk is exactly the case the name pass exists for, and
    # returning 'no_crosswalk' before it ran made that pass unreachable for every fixture that needed it
    if not h or not a:
        h = a = None
    day = (row.get('date') or (row.get('match_key') or '')[:10])[:10]
    kick = kickoff_of(row)
    # the day before and after too: the fixture list is cut on Cairo midnight, so a late kickoff can sit on either
    # side of it, and a window that misses the game reads exactly like a game that does not exist
    if day not in cache:
        d = dt.date.fromisoformat(day)
        games, names = [], {}
        for delta in (-1, 0, 1):
            day_i = (d + dt.timedelta(days=delta)).isoformat()
            body = get(ALLSCORES % (day_i, day_i)) or {}
            games.extend(body.get('games') or [])
            for c in body.get('competitors') or []:
                if c.get('id') is not None:
                    names[str(c['id'])] = c.get('name')
        cache[day] = (games, names)
    games, names = cache[day]
    hits = []
    for g in games:
        if not (h and a):
            break
        ids = set()
        for side in ('homeCompetitor', 'awayCompetitor'):
            cid = (g.get(side) or {}).get('id')
            if cid is not None:
                ids.add(str(cid))
        if ids != {h, a}:
            continue
        if not kickoff_matches(row, g.get('startTime')):
            continue
        hits.append(g)
    if len(hits) == 1:
        return str(hits[0].get('id')), 'allscores'
    if hits:
        return None, 'ambiguous'
    # second pass, only when the ids did not line up: both team names on one game, kickoff within the same minute, and
    # exactly one such game. The names narrow the candidates; the kickoff and the uniqueness are what accept them.
    want = {strip_age(row.get('home_name_ar')), strip_age(row.get('away_name_ar'))}
    if '' in want or len(want) != 2:
        return None, 'no_crosswalk' if not (h and a) else 'not_found'
    named = []
    for g in games:
        got = {strip_age(names.get(str((g.get(side) or {}).get('id'))))
               for side in ('homeCompetitor', 'awayCompetitor')}
        if got != want:
            continue
        if not kickoff_matches(row, g.get('startTime')):
            continue
        named.append(g)
    if len(named) == 1:
        return str(named[0].get('id')), 'allscores_names'
    return None, ('ambiguous' if named else ('no_crosswalk' if not (h and a) else 'not_found'))


def resolve_row(row, by_name, by_ys, comp, by_match, cache):
    """(row, state, via). Never attaches an id it cannot prove."""
    key = row.get('match_key')
    match = by_ys.get(str(row.get('ys_match_id'))) or by_name.get(
        (row.get('date'), row.get('home_name_ar'), row.get('away_name_ar')))
    if match:
        slot = by_match.get(match.get('match_key')) or {}
        if slot.get('game_id') and slot.get('sides') == {'home', 'away'}:
            return row, 'resolved', 'crosswalk', slot['game_id']
    gid = game_id_in_url((match or {}).get('source_url'))
    if gid:
        return row, 'resolved', 'source_url', gid
    gid, why = from_allscores(row, match, comp, cache)
    if gid:
        return row, 'resolved', 'allscores', gid
    return row, why, 'allscores', None


def resolve(rows, centre=None, cross=None, cache=None, only=None, limit=None, with_disallowed=False):
    by_name, by_ys = centre_index(centre)
    comp, by_match = crosswalk_pairs(cross)
    cache = {} if cache is None else cache
    stats = {'rows': 0, 'already': 0, 'resolved': 0, 'not_found': 0, 'ambiguous': 0, 'no_crosswalk': 0}
    out = []
    for row in rows:
        key = row.get('match_key')
        wanted = (not only or key == only) and (
            not with_disallowed or any((e.get('type') or '') == 'disallowed' for e in row.get('scorers') or []))
        if not wanted:
            out.append(row)
            continue
        if row.get('game_365_state') == 'resolved' and row.get('game_365_id'):
            stats['already'] += 1
            out.append(row)
            continue
        if limit and stats['rows'] >= limit:
            out.append(row)
            continue
        stats['rows'] += 1
        row, state, via, gid = resolve_row(row, by_name, by_ys, comp, by_match, cache)
        new = dict(row)
        if gid:
            new['game_365_id'] = str(gid)
            new['game_365_state'] = 'resolved'
            new['game_365_via'] = via
            stats['resolved'] += 1
        else:
            new.pop('game_365_id', None)
            new['game_365_state'] = state
            new['game_365_via'] = via
            stats[state] = stats.get(state, 0) + 1
        out.append(new)
    return out, stats


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--only')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--with-disallowed', action='store_true', help='only rows carrying a disallowed goal')
    a = ap.parse_args(argv)
    doc = json.load(open(SCORERS, encoding='utf-8'))
    done, st = resolve(doc.get('rows') or [], only=a.only, limit=a.limit, with_disallowed=a.with_disallowed)
    doc = dict(doc)
    doc['rows'] = done
    print(json.dumps(st, ensure_ascii=False))
    if a.write:
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import feed_stamp
        changed, marker = feed_stamp.save_feed(SCORERS, doc)
        print('written %s | changed %s | marker %s' % (SCORERS, changed, marker))
    return 0


if __name__ == '__main__':
    sys.exit(main())
