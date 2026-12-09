#!/usr/bin/env python3
"""Fill the goal list of a fixture that has no ysscores page from the 365scores game detail.

2026-12-08 (parent): eighteen rows carry no ys_match_id anywhere in the repo, and one more pair of rows has a centre
list that is shorter than its own score. Scheduling can never reach the first eighteen - the fetch loop skips a row
without an id - and the ysscores page cannot answer for the second pair either. The 365scores game detail can, and it
was already the source that linked the fifteen `ticks_fill_only` scores.

`verification` is the point of this file and it is never upgraded:
  * `by_id`            - both competitor ids came from ys_365_crosswalk.json, so the game was identified by id;
  * `by_name_and_date` - no id existed anywhere, so the game was located by competition, date and the source's own
                         printed names, with the similarity kept in `located_by`. A matching score is evidence the two
                         are the same match; it is not evidence that the right page was found.
A row located by name is therefore recorded as located, never as verified.

The list is written only when it adds up to the score the row already carries, the same rule the ysscores path uses.
A game whose goal events are missing or short leaves the row exactly as it was and says so on the row.

Usage: build_scorers_from_365.py [--write] [--only MATCH_KEY] [--force]
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from net_url import quote_url  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'match_scorers.json')
RES = os.path.join(ROOT, 'data', 'scorers_365_resolutions.json')
URL = ('https://webws.365scores.com/web/game/?gameId=%s&appTypeId=5&langId=27'
       '&timezoneName=Egypt&userCountryId=63')
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
GOAL = 1
DISALLOWED = 11


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def read_game(game_id, fetch=None):
    """The 365scores game document, or None when the source does not answer."""
    if fetch is not None:
        return fetch(game_id)
    req = urllib.request.Request(quote_url(URL % game_id), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as fh:
        return (json.loads(fh.read().decode('utf8')) or {}).get('game')


def names_of(game):
    """player id -> the name 365scores prints for it."""
    out = {}
    for m in game.get('members') or []:
        if m.get('id') is not None and m.get('name'):
            out[m['id']] = m['name']
    return out


def entries(game):
    """(goals, disallowed, sides) for one game: a flat list in this file's shape, and the cancelled goals apart.

    The side is read from the event's own competitorId against the game's two competitor ids, never from the order
    the events appear in. A goal that 365 marks cancelled is not a goal and never enters the list the score is
    checked against.
    """
    home = (game.get('homeCompetitor') or {})
    away = (game.get('awayCompetitor') or {})
    names = names_of(game)
    goals, disallowed = [], []
    for e in game.get('events') or []:
        t = (e.get('eventType') or {})
        if t.get('id') not in (GOAL, DISALLOWED):
            continue
        side = 'home' if e.get('competitorId') == home.get('id') else (
            'away' if e.get('competitorId') == away.get('id') else None)
        if not side:
            continue
        row = {'player_name_ar': names.get(e.get('playerId')), 'side': side,
               'minute': int(e.get('gameTime')) if e.get('gameTime') is not None else None,
               'added': None, 'type': 'normal' if t.get('id') == GOAL else 'disallowed',
               'photo': None, 'assist_ar': None, 'state': 'single_source_365scores',
               'unverified': True, 'audit_possible_flattened': False}
        (goals if t.get('id') == GOAL else disallowed).append(row)
    goals.sort(key=lambda g: (g['minute'] is None, g['minute'] or 0))
    return goals, disallowed, [home.get('id'), away.get('id')]


def apply_one(row, res, game, nows):
    """Write the game's list onto the row when it adds up, and say on the row why when it does not."""
    goals, disallowed, sides = entries(game)
    fs = row.get('final_score') or []
    found = [sum(1 for g in goals if g['side'] == 'home'), sum(1 for g in goals if g['side'] == 'away')]
    want = [int(fs[0]), int(fs[1])] if len(fs) == 2 and None not in fs else None
    row['goals_source'] = '365scores'
    row['goals_url'] = URL % res['game_365']
    row['goals_read_at_utc'] = nows
    row['verification'] = res['verification']
    if res.get('located_by'):
        row['located_by'] = res['located_by']
    row['goals_365_sides'] = res.get('sides_365')
    if want is not None and found == want:
        row['scorers'] = goals
        row['scorers_state'] = 'parsed'
        if disallowed:
            row['goals_disallowed'] = disallowed
        row.pop('goals_incomplete', None)
        row['note'] = ('goals read from the 365scores game detail at %s (%s): the source lists %d, which is the %d-%d '
                       'the row already carried' % (nows, res['verification'], len(goals), want[0], want[1]))
        return 'parsed'
    row['scorers'] = []
    row['scorers_state'] = 'incomplete'
    row['goals_incomplete'] = {
        'expected': (want[0] + want[1]) if want else None,
        'found': len(goals),
        'expected_by_side': want,
        'found_by_side': found,
        'url': URL % res['game_365'],
        'why': ('the 365scores game detail lists %d goals against the row\'s %s score, so nothing is published'
                % (len(goals), ('%d-%d' % (want[0], want[1])) if want else 'unknown'))}
    if disallowed:
        row['goals_disallowed'] = disallowed
    return 'incomplete'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--only')
    ap.add_argument('--force', action='store_true', help='also replace a row that already carries a list')
    args = ap.parse_args(argv)

    doc = json.load(open(OUT, encoding='utf-8'))
    res = json.load(open(RES, encoding='utf-8')).get('fixtures') or {}
    nows = now_utc()
    counts = {'parsed': 0, 'incomplete': 0, 'skipped_has_list': 0, 'no_row': 0, 'no_game': 0}
    for key, r in res.items():
        if args.only and key != args.only:
            continue
        row = next((x for x in doc.get('rows') or [] if x.get('match_key') == key), None)
        if row is None:
            counts['no_row'] += 1
            print('no row: %s' % key)
            continue
        if row.get('scorers_state') == 'parsed' and not args.force:
            counts['skipped_has_list'] += 1
            continue
        try:
            game = read_game(r['game_365'])
        except Exception as exc:                               # noqa: BLE001 - recorded, not raised
            game = None
            print('fetch failed %s: %s' % (key, exc))
        if not game:
            counts['no_game'] += 1
            continue
        state = apply_one(row, r, game, nows)
        counts[state] += 1
        print('%-46s %-10s %s' % (key, state, r['verification']))
        time.sleep(0.4)
    if args.write:
        doc['updated_at'] = nows
        tmp = OUT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
        os.replace(tmp, OUT)
    print('rows %d | parsed %d | incomplete %d | skipped (already has a list) %d | no row %d | no game %d'
          % (len(res), counts['parsed'], counts['incomplete'], counts['skipped_has_list'],
             counts['no_row'], counts['no_game']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
