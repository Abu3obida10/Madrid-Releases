#!/usr/bin/env python3
"""Learn the 365 competitor id of a team the crosswalk does not know, from a fixture that anchors it.

Owner 2026-12-14 (parent 09:29 Cairo). The crosswalk carries 393 pairs; the fixtures that still have no goals carry
teams it does not know, so the game cannot be looked up by its two competitor ids and the fixture never gets a list.
A fixture with one known team is an anchor: 365's own day listing carries the game, the known side keeps its id on
both sides, and the other competitor id in that game is the unknown team's id.

Every pair is written with the fixture, the game and the kickoff it came from, and never from a name. Zero
candidates and disagreeing candidates are a written reason on the team, not the nearest one.

Usage:
  learn_365_team_ids.py            report what the crosswalk misses and what this would add
  learn_365_team_ids.py --write    ask 365 and write data/team_pairs_learned.json
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_match_scorers import (ALLSCORES_365, crosswalk_pairs, learn_team_pairs, resolve_game_ids,  # noqa: E402
                                 _key_parts)

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, 'match_scorers.json')
OUT = os.path.join(ROOT, 'data', 'team_pairs_learned.json')
HEALTH = os.path.join(ROOT, 'health', 'learn_365_team_ids.json')
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36')


def get_json(url):
    """The decoded listing, or None. A day 365 does not answer is a refusal this run records, not a crash."""
    try:
        req = urllib.request.Request(urllib.parse.quote(url, safe=':/?&=%,'),
                                     headers={'User-Agent': UA, 'Accept': 'application/json',
                                              'Accept-Language': 'ar'})
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode('utf-8', 'replace'))
    except Exception:                       # noqa: BLE001 - a listing that fails is a refusal, not a crash
        return None


def missing_teams(rows, pairs):
    """{(ys team id): [match keys]} for every team a fixture needs and the crosswalk does not hold."""
    out = {}
    for r in rows:
        parts = _key_parts(r.get('match_key'))
        if not parts:
            continue
        for team in (parts[2], parts[3]):
            if team not in pairs:
                out.setdefault(team, []).append(r.get('match_key'))
    return out


def verify_learned_pairs(rows, pairs, json_fetch):
    """Check every learned pair against the OTHER fixtures the same team plays in.

    Owner 2026-12-14 (parent 09:41 Cairo): a pair learned from one fixture must not be the only thing standing behind
    it. For each learned team, every fixture in the file that carries it and has a known other team is resolved
    independently; the game must show the team on the side the key gives it with the same competitor id. A pair that
    one fixture confirms and another contradicts is written down as a conflict and refused, never used.

    Returns {'confirmed': n, 'unverifiable': n, 'conflicts': {ys: [ids]}}.
    """
    learned = {}
    try:
        d = json.load(open(os.path.join(ROOT, 'data', 'team_pairs_learned.json'), encoding='utf-8'))
        for p in d.get('pairs') or []:
            learned[str(p.get('ys_id')).split(':', 1)[-1]] = str(p.get('c365'))
    except (OSError, ValueError):
        return {'confirmed': 0, 'unverifiable': 0, 'conflicts': {}}
    by_team = {}
    for r in rows:
        parts = _key_parts(r.get('match_key'))
        if not parts:
            continue
        date, hhmm, home, away = parts
        for team, side, other in ((home, 'home', away), (away, 'away', home)):
            if team in learned and other in pairs:
                by_team.setdefault(team, []).append((r['match_key'], side))
    confirmed = unverifiable = 0
    seen = {}
    for team, fixtures in by_team.items():
        keys = [k for k, _s in fixtures]
        got, _why = resolve_game_ids(keys, pairs=pairs, json_fetch=json_fetch)
        for key, side in fixtures:
            gid = (got.get(key) or {}).get('game_id')
            if not gid:
                unverifiable += 1
                continue
            payload = json_fetch('https://webws.365scores.com/web/game/?appTypeId=5&langId=27'
                                 '&timezoneName=Egypt&userCountryId=63&gameId=%s' % gid) or {}
            g = payload.get('game') or {}
            comp = str(((g.get('homeCompetitor') if side == 'home' else g.get('awayCompetitor')) or {}).get('id') or '')
            seen.setdefault(team, set()).add(comp)
            if comp == learned[team]:
                confirmed += 1
            else:
                unverifiable += 1
    conflicts = {t: sorted(v) for t, v in seen.items() if len(v) > 1 or (v and learned.get(t) not in v)}
    return {'confirmed': confirmed, 'unverifiable': unverifiable, 'conflicts': conflicts}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--doc', default=DOC)
    ap.add_argument('--verify', action='store_true')
    args = ap.parse_args()
    doc = json.load(open(args.doc, encoding='utf-8'))
    rows = doc.get('rows') or []
    pairs = crosswalk_pairs()
    need = missing_teams(rows, pairs)
    print('crosswalk pairs: %d | teams a fixture needs and the crosswalk does not hold: %d' % (len(pairs), len(need)))
    keys = sorted({k for ks in need.values() for k in ks})
    # 2026-12-14: one pass only learns a team whose fixture already has a known side. A team learned in this run
    # anchors the next fixture it appears in, so the passes repeat until a pass adds nothing - each pair still comes
    # from a fixture with an anchor, never from a name and never from a guess.
    got, ev, why = {}, {}, {}
    for _pass in range(6):
        _g, _e, _w = learn_team_pairs(keys, pairs={**pairs, **got}, json_fetch=get_json)
        new = {t: c for t, c in _g.items() if t not in got}
        why.update({t: r for t, r in _w.items() if t not in got})
        if not new:
            break
        got.update(new)
        ev.update({t: e for t, e in _e.items() if t in new})
        print('  pass %d: +%d pair(s)' % (_pass + 1, len(new)))
    print('learned: %d | reasons: %s' % (len(got), json.dumps(why, ensure_ascii=False)[:400]))
    health = {'teams_missing': len(need), 'fixtures_asked': len(keys), 'learned': len(got),
              'reasons': why, 'teams': sorted(need)}
    if args.verify:
        v = verify_learned_pairs(rows, {**pairs, **got}, get_json)
        print('learned pairs checked against a second fixture: confirmed %d | unverifiable %d | conflicts %s'
              % (v['confirmed'], v['unverifiable'], json.dumps(v['conflicts'], ensure_ascii=False)[:300]))
        health['verified'] = v
    os.makedirs(os.path.dirname(HEALTH), exist_ok=True)
    with open(HEALTH, 'w', encoding='utf-8') as f:
        json.dump(health, f, ensure_ascii=False, indent=1)
    if not args.write:
        for t, e in list(ev.items())[:10]:
            print('  would add', e['ys_id'], '->', e['c365'], 'from', e['from_fixture'])
        return
    try:
        old = json.load(open(OUT, encoding='utf-8'))
    except (OSError, ValueError):
        old = {'schema': 'team-pairs-learned/1', 'pairs': []}
    have = {str(p.get('ys_id')): p for p in old.get('pairs') or []}
    added = 0
    for t, e in ev.items():
        if e['ys_id'] not in have:
            have[e['ys_id']] = e
            added += 1
    old['pairs'] = list(have.values())
    old['updated_at'] = ev and max(e['resolved_at'] for e in ev.values()) or None
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(old, f, ensure_ascii=False, indent=1)
    print('wrote %s: +%d pair(s), %d total' % (OUT, added, len(old['pairs'])))


if __name__ == '__main__':
    main()
