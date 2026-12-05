#!/usr/bin/env python3
"""Mirror the live lane (Cloudflare worker live_ticks.json) into live_ticks.json and match_live.json.

Only status, minute and score fields of match_live.json rows are written, and only for rows whose match_key the lane
carries. channel_ar, commentator_ar, stadium, referee and every other field are left exactly as they are.
Rules (nothing guessed):
  - lane FT            -> status finished, minute null
  - lane LIVE / HT     -> status live, minute "43'" (HT -> "HT")
  - score written only when lane confidence is confirmed or single, and both goal counts are integers;
    disputed or none leaves the file's score as it was
  - a lane row marked stale keeps its score but gets score_is_current false
Usage: live_from_lane.py [--input FILE | --url URL] [--root DIR]
Exit 0 always when the lane is readable; 2 when the lane is unreadable or paused/empty (files untouched).
"""
import argparse, datetime as dt, json, os, sys, urllib.request

DEFAULT_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/live_ticks.json'


def apply_lane(live, lane, now_iso):
    rows = live.get('rows', [])
    changed = 0
    lm = lane.get('matches', {})
    for row in rows:
        t = lm.get(row.get('match_key'))
        if not t:
            continue
        before = json.dumps(row, sort_keys=True)
        st = t.get('status')
        if st == 'FT':
            row['status'], row['minute'] = 'finished', None
        elif st in ('LIVE', 'HT'):
            row['status'] = 'live'
            row['minute'] = 'HT' if st == 'HT' else (t.get('minute_text') or None)
        else:
            continue
        conf = (t.get('confidence') or {}).get('score')
        h, a = t.get('home_goals'), t.get('away_goals')
        if conf in ('confirmed', 'single') and isinstance(h, int) and isinstance(a, int):
            row['score_home'], row['score_away'] = h, a
            row['score'] = {'home': h, 'away': a, 'source': 'live-lane/' + str(t.get('status_source')),
                            'side_basis': 'match_key', 'as_of': t.get('minute_at') or lane.get('generated_utc'),
                            'confidence': conf, 'ticks_agree': None, 'verified_url': None, 'verified_at': None}
            row['score_as_of_utc'] = lane.get('generated_utc')
            row['score_is_current'] = not t.get('stale', False)
        elif row.get('score_home') is not None:
            row['score_is_current'] = False
        if json.dumps(row, sort_keys=True) != before:
            changed += 1
    if changed:
        live['updated_at'] = now_iso
    return changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input'); ap.add_argument('--url', default=DEFAULT_URL)
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    a = ap.parse_args()
    try:
        if a.input:
            raw = open(a.input, 'rb').read()
        else:
            req = urllib.request.Request(a.url, headers={'User-Agent': 'MadridTV-personal-app'})
            raw = urllib.request.urlopen(req, timeout=30).read()
        lane = json.loads(raw)
    except Exception as e:
        print('lane unreadable:', e); return 2
    if lane.get('paused') or not lane.get('matches'):
        print('lane paused or empty, files untouched'); return 2
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    p = os.path.join(a.root, 'match_live.json')
    live = json.load(open(p, encoding='utf8'))
    n = apply_lane(live, lane, now)
    with open(p, 'w', encoding='utf8') as f:
        json.dump(live, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.root, 'live_ticks.json'), 'wb') as f:
        f.write(raw)
    print('rows changed:', n, 'lane generated', lane.get('generated_utc'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
