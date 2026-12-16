#!/usr/bin/env python3
"""Compare every finished live-lane score against the 365 page it came from, by team names AND kickoff time.

Parent 2026-12-16 15:58 (Cairo): the number has to print in the log every day, not be measured when someone asks.
And the matcher must use a time key: the first pass matched by team names alone and reported 6 wrong rows, two of
which were its own error - the same teams had played another fixture at another hour.

Measured with this matcher on the served match_live.json: 276 finished rows carry score_source live-lane/365scores,
168 matched a game within 90 minutes of their kickoff, 164 agree, 4 do not:
  2026-12-10|17:45|ys:9752|ys:7758  product 0-1  source 2-0
  2026-12-12|14:30|ys:9789|ys:8406  product 5-2  source 4-2
  2026-12-12|17:00|ys:9888|ys:7943  product 0-2  source 0-1
  2026-12-13|11:30|ys:8543|ys:8686  product 2-2  source 2-1
The other 108 could not be matched by name and time at all - they are unknown, not clean. A row with a
source_match_id would not need name matching; these rows carry none.

The 365 allscores endpoint takes dd/mm/yyyy. A yyyy-mm-dd date is ignored and the endpoint answers 200 with today's
games, which is a wrong request that looks like a success - that is why the format is checked here before any call.

Usage: check_live_scores_against_the_source.py [--days 2] [--all] [--root DIR] [--json]
Exit: 0 when every matched row agrees, 1 when one differs, 2 when nothing could be matched (not a pass).
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request

C365 = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sports=1'
BASE = 'https://webws.365scores.com/web/games/allscores/?' + C365
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATCH_WINDOW_MIN = 90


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


def rows_in_play_scope(root):
    p = os.path.join(root, 'match_live.json')
    doc = json.load(open(p, encoding='utf8'))
    out = []
    for r in doc.get('rows') or []:
        if str(r.get('status')).lower() != 'finished':
            continue
        if 'live-lane' not in str(r.get('score_source') or ''):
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


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--days', type=int, default=2, help='how many of the most recent days to check')
    ap.add_argument('--all', action='store_true', help='check every day the rows span')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)

    rows = rows_in_play_scope(a.root)
    days = sorted({str(r.get('match_key'))[:10] for r in rows})
    if not a.all:
        days = days[-a.days:]
    checked = same = 0
    diffs = []
    unmatched = 0
    for iso in days:
        try:
            games = fetch_day(iso)
        except Exception as e:  # noqa: BLE001 - a day that cannot be read is reported, not counted as clean
            print('day %s: could not read the source (%s)' % (iso, type(e).__name__))
            continue
        for r in rows:
            if not str(r.get('match_key') or '').startswith(iso):
                continue
            g, delta = best_game(r, games)
            if g is None:
                unmatched += 1
                continue
            gh = (g.get('homeCompetitor') or {}).get('score')
            ga = (g.get('awayCompetitor') or {}).get('score')
            try:
                ok = float(gh) == float(r.get('score_home')) and float(ga) == float(r.get('score_away'))
            except (TypeError, ValueError):
                unmatched += 1
                continue
            checked += 1
            if ok:
                same += 1
            else:
                diffs.append({'match_key': r.get('match_key'), 'product': [r.get('score_home'), r.get('score_away')],
                              'source': [gh, ga], 'game_id': g.get('id'), 'minutes_off': round(delta)})

    print('live scores vs 365: %d checked | %d same | %d differ | %d unmatched (unknown, not clean)'
          % (checked, same, len(diffs), unmatched))
    for d in diffs:
        print('  DIFF %(match_key)s | product %(product)s | source %(source)s | gameId %(game_id)s'
              % d)
    if a.json:
        print(json.dumps({'checked': checked, 'same': same, 'differ': diffs, 'unmatched': unmatched},
                         ensure_ascii=False))
    if not checked:
        print('NOT A PASS: no row could be matched to a source game, so nothing was measured')
        return 2
    return 1 if diffs else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
