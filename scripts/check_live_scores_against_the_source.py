#!/usr/bin/env python3
"""Compare every finished live-lane score against the 365 page it came from, by team names AND kickoff time.

Parent 2026-12-16 15:58 (Cairo): the number has to print in the log every day, not be measured when someone asks.
And the matcher must use a time key: the first pass matched by team names alone and reported 6 wrong rows, two of
which were its own error - the same teams had played another fixture at another hour.

Measured with this matcher on the served match_live.json on 2026-12-16: 276 finished rows carry score_source
live-lane/365scores,
168 matched a game within 90 minutes of their kickoff, 164 agree, 4 do not:
  2026-12-10|17:45|ys:9752|ys:7758  product 0-1  source 2-0  gameId 4828859
  2026-12-12|14:30|ys:9789|ys:8406  product 5-2  source 4-2  gameId 4755317
  2026-12-12|17:00|ys:9888|ys:7943  product 0-2  source 0-1  gameId 4732594
  2026-12-13|11:30|ys:8543|ys:8686  product 2-2  source 2-1  gameId 4732595
The other 108 could not be matched by name and time at all - they are unknown, not clean, and never part of a ratio.

Owner 2026-12-18 (parent 03:09): that measurement was taken against a file the app no longer reads -
`match_live.json` was frozen at 1-2 on 23:01 while the screen draws `match_center.json`. A counter that compares a
retired file reports on the retired file. The scope is the centre's own rows now, and a row a correction moved out of
`live-lane/365scores` is still counted: the corrected Panathinaikos row carries `score.source: 365scores` with the
live lane's number under `score.superseded`, and dropping it would take the row out of the counter silently and make
the number fall for a reason that is not a fix.

It runs once a day from a lane that already runs every 15 minutes, because a new lane with a cron is a lane with zero
runs in its life (refresh-crosswalk.yml sat that way for its whole existence). The gate is the day's own state file,
live_history/check-YYYY-MM-DD.json, and a second run the same day exits 0 with "already checked today". A day that is
still uncovered after a throttled run continues in the next cycle instead of being lost.

The 365 allscores endpoint takes dd/mm/yyyy. A yyyy-mm-dd date is ignored and the endpoint answers 200 with today's
games, which is a wrong request that looks like a success - that is why the format is checked here before any call.

Usage: check_live_scores_against_the_source.py [--root DIR] [--max-requests 50] [--strict] [--json]
Exit: 0 when the run finished or was gated or was throttled (the state file says what is left), 1 with --strict when
a matched row differs, 2 with --strict when no row could be matched at all (NOT A PASS).
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request

C365 = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sports=1'
BASE = 'https://webws.365scores.com/web/games/allscores/?' + C365
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATCH_WINDOW_MIN = 90
MAX_REQUESTS = 50


def ddmmyyyy(iso):
    """The only date format this endpoint honours; anything else is silently today."""
    if len(iso) != 10 or iso[4] != '-' or iso[7] != '-':
        raise ValueError('date %r is not yyyy-mm-dd' % (iso,))
    return '%s/%s/%s' % (iso[8:10], iso[5:7], iso[:4])


def fetch_day(iso, timeout=25):
    url = BASE + '&startDate=%s&endDate=%s' % (ddmmyyyy(iso), ddmmyyyy(iso))
    req = urllib.request.Request(url, headers={'User-Agent': 'madrid-live'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8')).get('games') or []


LIVE_LANE = 'live-lane/365scores'


def rows_in_play_scope(root):
    """The rows whose score the live lane stated, read from the file the screen draws.

    Owner 2026-12-18 (parent 03:09): this read `match_live.json`, which was frozen at 1-2 on 23:01 and is not served
    to the app - a matcher pointed at a retired file counts a retired file. The scope is `match_center.json` and its
    `matches`, and the lane's number is recognised both where it stands (`score.source`) and where a correction
    replaced it (`score.superseded.source`): the corrected Panathinaikos row carries `365scores` on top and the live
    lane's 1-2 underneath, and a filter that only looked at the first would drop it from the counter without saying so.
    """
    p = os.path.join(root, 'match_center.json')
    doc = json.load(open(p, encoding='utf8'))
    out = []
    for r in doc.get('matches') or []:
        if str(r.get('status')).lower() != 'finished':
            continue
        score = r.get('score') or {}
        source = str(score.get('source') or '')
        superseded = str((score.get('superseded') or {}).get('source') or '')
        if LIVE_LANE not in source and LIVE_LANE not in superseded:
            continue
        out.append(r)
    return out


def best_game(row, games):
    h = str(row.get('home_ar') or '').strip()
    a = str(row.get('away_ar') or '').strip()
    if not h or not a:
        return None, None
    try:
        ko = dt.datetime.strptime(str(row.get('kickoff_utc'))[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None, None
    best = None
    for g in games:
        hc = (g.get('homeCompetitor') or {}).get('name') or ''
        ac = (g.get('awayCompetitor') or {}).get('name') or ''
        if not (h in hc and a in ac):
            continue
        try:
            gs = dt.datetime.fromisoformat(g.get('startTime') or '')
        except ValueError:
            continue
        gs = gs.astimezone(dt.timezone.utc).replace(tzinfo=None)
        delta = abs((gs - ko).total_seconds()) / 60
        if best is None or delta < best[0]:
            best = (delta, g)
    if not best or best[0] > MATCH_WINDOW_MIN:
        return None, None
    return best[1], best[0]


def state_path(root, today):
    return os.path.join(root, 'live_history', 'check-%s.json' % today)


def load_state(path, today):
    if os.path.exists(path):
        try:
            return json.load(open(path, encoding='utf8'))
        except ValueError:
            pass
    return {'date': today, 'days_covered': [], 'checked': 0, 'same': 0, 'differ': [], 'unmatched': 0,
            'complete': False}


def save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    os.replace(tmp, path)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--max-requests', type=int, default=MAX_REQUESTS)
    ap.add_argument('--strict', action='store_true', help='exit 1 on a differing row, 2 when nothing matched')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)

    today = dt.datetime.utcnow().strftime('%Y-%m-%d')
    path = state_path(a.root, today)
    state = load_state(path, today)
    if state.get('complete'):
        print('already checked today: %s | %d checked | %d same | %d differ | %d unmatched'
              % (state['date'], state['checked'], state['same'], len(state['differ']), state['unmatched']))
        return 0

    rows = rows_in_play_scope(a.root)
    days = sorted({str(r.get('match_key'))[:10] for r in rows})
    remaining = [d for d in days if d not in state['days_covered']]
    used = 0
    throttled_at = None
    for iso in remaining:
        if used >= a.max_requests:
            break
        used += 1
        try:
            games = fetch_day(iso)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                throttled_at = iso
                break
            print('day %s: the source answered HTTP %s' % (iso, e.code))
            continue
        except Exception as e:  # noqa: BLE001 - a day that cannot be read is named, never counted as clean
            print('day %s: could not read the source (%s)' % (iso, type(e).__name__))
            continue
        for r in rows:
            if not str(r.get('match_key') or '').startswith(iso):
                continue
            g, delta = best_game(r, games)
            if g is None:
                state['unmatched'] += 1
                continue
            gh = (g.get('homeCompetitor') or {}).get('score')
            ga = (g.get('awayCompetitor') or {}).get('score')
            try:
                ok = float(gh) == float(r.get('score_home')) and float(ga) == float(r.get('score_away'))
            except (TypeError, ValueError):
                state['unmatched'] += 1
                continue
            state['checked'] += 1
            if ok:
                state['same'] += 1
            else:
                state['differ'].append({'match_key': r.get('match_key'),
                                        'product': [r.get('score_home'), r.get('score_away')],
                                        'source': [gh, ga], 'game_id': g.get('id'), 'minutes_off': round(delta)})
        state['days_covered'].append(iso)

    state['days_remaining'] = [d for d in days if d not in state['days_covered']]
    state['complete'] = not state['days_remaining']
    state['checked_utc'] = dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
    state['max_requests'] = a.max_requests
    if throttled_at:
        state['note'] = 'throttled at day %s' % throttled_at
    save_state(path, state)

    print('live scores vs 365: %d checked | %d same | %d differ | %d unmatched (unknown, not clean)'
          % (state['checked'], state['same'], len(state['differ']), state['unmatched']))
    print('days_covered %d of %d%s' % (len(state['days_covered']), len(days),
                                       '' if state['complete'] else ' | NOT FINISHED, %d day(s) left'
                                       % len(state['days_remaining'])))
    if throttled_at:
        print('throttled at day %s - the rest continue on the next cycle' % throttled_at)
    for d in state['differ']:
        print('  DIFF %(match_key)s | product %(product)s | source %(source)s | gameId %(game_id)s' % d)
    if a.json:
        print(json.dumps(state, ensure_ascii=False))
    if not a.strict:
        return 0
    if not state['checked']:
        print('NOT A PASS: no row could be matched to a source game, so nothing was measured')
        return 2
    return 1 if state['differ'] else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
