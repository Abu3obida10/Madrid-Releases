#!/usr/bin/env python3
"""A live row's score on the served centre is the tick's score, and its flat pair agrees with its own object.

2026-12-13 (parent 22:41): "صف لايف بسكور قديم هو أسوأ عيب في التطبيق ده". Measured on the served centre at
22:40Z: 2026-12-13|19:00|ys:9826|ys:10260 carried score_home 2 score_away 0 beside {"home":2,"away":1} from the
tick, because the edge overlay wrote the object and left the flat pair - and the card draws the flat pair. The
owner saw 2-0 on his screen while the match was 2-1.

Two checks, both of which name the row and stop:
  - a row whose score_home/score_away is not its score.home/score.away (the overlay's own contradiction)
  - a live row whose flat score is not the tick's score for the same match_key
A live row with no tick is counted and printed, never failed: the tick set is a window and a row outside it is not
a stale score, it is a row the live lane is not carrying.
"""
import argparse
import json
import sys
import urllib.request

BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
LIVE = ('live', 'in_play', '1h', '2h', 'ht', 'half_time', 'et', 'pen')


def _get(url):
    # the worker answers 403 to a request with no user agent (measured here: urllib's default gets Forbidden and
    # curl gets 200 on the same URL), so the guard names itself rather than reading as a blocked route.
    req = urllib.request.Request(url, headers={'User-Agent': 'madrid-guard/1.0'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode('utf-8'))


def check(centre, ticks):
    rows = centre.get('matches') or []
    tm = ticks.get('matches') or {}
    if not isinstance(tm, dict):
        tm = {r.get('match_key'): r for r in tm if isinstance(r, dict)}
    bad, live, no_tick, tick_differs = [], 0, 0, 0
    for rec in rows:
        if not isinstance(rec, dict):
            continue
        sc = rec.get('score') if isinstance(rec.get('score'), dict) else None
        if sc and sc.get('home') is not None and sc.get('away') is not None:
            if (sc.get('home'), sc.get('away')) != (rec.get('score_home'), rec.get('score_away')):
                bad.append('%s score_home/away=%s-%s but score=%s-%s'
                           % (rec.get('match_key'), rec.get('score_home'), rec.get('score_away'),
                              sc.get('home'), sc.get('away')))
        if str(rec.get('status') or '').strip().lower() not in LIVE:
            continue
        live += 1
        t = tm.get(rec.get('match_key'))
        if not isinstance(t, dict):
            no_tick += 1
            continue
        th, ta = t.get('home_goals'), t.get('away_goals')
        if th is None or ta is None:
            no_tick += 1
            continue
        if (rec.get('score_home'), rec.get('score_away')) != (th, ta):
            tick_differs += 1
            bad.append('%s live score=%s-%s but the tick says %s-%s'
                       % (rec.get('match_key'), rec.get('score_home'), rec.get('score_away'), th, ta))
    print('rows=%d | live=%d | live_without_a_tick=%d | tick_differs=%d | contradictions=%d'
          % (len(rows), live, no_tick, tick_differs, len(bad)))
    if bad:
        return '%d row(s) whose score is not the score behind it: %s' % (len(bad), '; '.join(bad[:8]))
    return None


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default=BASE)
    ap.add_argument('--centre')
    ap.add_argument('--ticks')
    a = ap.parse_args()
    if a.centre and a.ticks:
        centre = json.load(open(a.centre, encoding='utf-8'))
        ticks = json.load(open(a.ticks, encoding='utf-8'))
    else:
        centre = _get(a.base_url.rstrip('/') + '/match_center.json')
        ticks = _get(a.base_url.rstrip('/') + '/live_ticks.json')
    err = check(centre, ticks)
    if err:
        print('::error title=a live row shows the tick::' + err)
    sys.exit(1 if err else 0)
