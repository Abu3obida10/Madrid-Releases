#!/usr/bin/env python3
"""Every finished centre row with a score, compared to the score ysscores publishes for that fixture.

Why this lives in the repo (parent 2026-12-08): a number nobody else can reproduce is not evidence. The audit runs
off a committed cache of what was read - the day listings as fixtures, the match pages as the facts the page showed -
so the same centre file gives the same answer with no network, no rate limit and no dependence on a page still saying
today what it said when it was read. `--online` is the only path that touches ysscores, and it exists to refill the
cache, never to make the number.

A row is judged one of three ways, and the report says which:
  ids    the ordered pair of ys team ids from a day listing, nearest day within three days
  page   the match page recorded for the row in this repo, and only when the page names the row's own two ids
  -      unjudged, with the reason (no listing, no id, or a page naming another fixture)

Usage:
    python3 scripts/audit/score_vs_ys.py [--centre match_center.json] [--cache data/ys_cache] [--online]

Exit code is 1 when any row disagrees: a check that only prints is a check nobody reads.
"""
import argparse
import collections
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_scorers as B  # noqa: E402  (offline: reads repo files only)

UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/122.0 Safari/537.36')
DAY_URL = 'https://www.ysscores.com/ar/match_date_to?get_date=%s'
PAGE_URL = 'https://www.ysscores.com/ar/match/%s/x'


def parse_day(html):
    """The fixtures a day listing carries: id, teams, team ids, and the score when it has one."""
    out = []
    for b in re.split(r'<div class="mb-row-shell">', html)[1:]:
        mid = re.search(r'match_id="(\d+)"', b)
        nm = re.search(r'home_name="([^"]*)"\s*away_name="([^"]*)"', b)
        ids = re.findall(r'/ar/team/(\d+)/', b)
        h = re.search(r'class="first-team-result[^"]*">\s*(\d+)', b)
        a = re.search(r'class="second-team-result[^"]*">\s*(\d+)', b)
        if mid and nm and len(ids) >= 2:
            out.append({'match_id': mid.group(1), 'home': nm.group(1), 'away': nm.group(2),
                        'home_id': ids[0], 'away_id': ids[1],
                        'home_score': int(h.group(1)) if h else None,
                        'away_score': int(a.group(1)) if a else None})
    return out


def parse_page(html, mid):
    """The facts a match page states: its two teams with their ids, the header score, and the goal events.

    The goal counts are carried because the header and the events disagree exactly where a disallowed goal sits: the
    Aalesund page reads 1-4 and carries five goal events, one of them typed disallowed. A reader who wants to know why
    a row was judged the way it was needs both numbers on the record.
    """
    i = html.find('main-result')
    seg = html[i:i + 800] if i >= 0 else ''
    sc = re.findall(r'<b[^>]*>\s*(\d+)\s*</b>', seg)[:2]
    home = away = {}
    for blk in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            j = json.loads(blk)
        except ValueError:
            continue
        if isinstance(j, dict) and j.get('homeTeam'):
            home, away = j['homeTeam'], j['awayTeam']
            break

    def side(t):
        u = (t or {}).get('url') or ''
        m = re.search(r'/ar/team/(\d+)', u)
        return {'id': m.group(1) if m else None, 'name': (t or {}).get('name')}

    goals = {'home': 0, 'away': 0}
    disallowed = []
    for ev in re.finditer(r'event_name="([^"]*)"[^>]*?min="(\d+)"', html):
        name, minute = ev.group(1), int(ev.group(2))
        before = html[max(0, ev.start() - 400):ev.start()]
        if name in ('هدف', 'ضربة جزاء', 'هدف في مرماه'):
            goals['home' if 'for-team-a' in before else 'away'] += 1
        elif name == 'هدف ملغي':
            disallowed.append(minute)
    return {'match_id': str(mid), 'source_url': PAGE_URL % mid, 'read_at_utc': None,
            'score': [int(sc[0]), int(sc[1])] if len(sc) == 2 else None,
            'home_id': side(home)['id'], 'away_id': side(away)['id'],
            'home_name': side(home)['name'], 'away_name': side(away)['name'],
            'goals': goals, 'disallowed_minutes': disallowed}


def fetch(url):
    """The only function that touches the network, and it is only reachable under --online."""
    import urllib.request
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar'})
    return urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'ignore')


def load_cache(cache_dir):
    days, pages = {}, {}
    ddir = os.path.join(cache_dir, 'days')
    pdir = os.path.join(cache_dir, 'pages')
    for name in sorted(os.listdir(ddir)) if os.path.isdir(ddir) else []:
        if name.endswith('.json'):
            doc = json.load(open(os.path.join(ddir, name), encoding='utf-8'))
            days[doc['day']] = doc
    for name in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        if name.endswith('.json'):
            doc = json.load(open(os.path.join(pdir, name), encoding='utf-8'))
            pages[doc['match_id']] = doc
    return days, pages


def judge(centre_path, cache_dir, online=False):
    days, pages = load_cache(cache_dir)
    centre = json.load(open(centre_path, encoding='utf-8'))
    rows = [r for r in centre.get('matches') or []
            if str(r.get('status') or '').lower() == 'finished'
            and isinstance(r.get('score_home'), int) and isinstance(r.get('score_away'), int)]
    idx = collections.defaultdict(list)
    for day, doc in days.items():
        for f in doc['fixtures']:
            if f.get('home_score') is not None:
                idx[(f['home_id'], f['away_id'])].append(dict(f, day=day))
    ids, _conflicts = B.repo_match_ids([r['match_key'] for r in rows])
    agree, disagree, unjudged = [], [], []
    for r in rows:
        pair = (str(r.get('home_team_id')), str(r.get('away_team_id')))
        got = (r['score_home'], r['score_away'])
        cands = idx.get(pair) or []
        if cands:
            def gap(c):
                try:
                    return abs((datetime.date.fromisoformat(c['day'])
                                - datetime.date.fromisoformat(str(r.get('date') or ''))).days)
                except ValueError:
                    return 99
            y = sorted(cands, key=gap)[0]
            if gap(y) <= 3:
                want = (y['home_score'], y['away_score'])
                rec = {'match_key': r['match_key'], 'centre': got, 'ys': want, 'joined_by': 'ids',
                       'ys_match_id': y['match_id'], 'source_url': PAGE_URL % y['match_id'], 'day': y['day']}
                (agree if want == got else disagree).append(rec)
                continue
        # the row's own ys id first (the centre carries it), then the id another repo file records for the fixture
        mid = str(r.get('ys_match_id') or (ids.get(r['match_key']) or (None,))[0] or '') or None
        pg = pages.get(str(mid)) if mid else None
        if pg is None and online and mid:
            raw = fetch(PAGE_URL % mid)
            pg = parse_page(raw, mid)
            pg['read_at_utc'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            os.makedirs(os.path.join(cache_dir, 'pages'), exist_ok=True)
            json.dump(pg, open(os.path.join(cache_dir, 'pages', '%s.json' % mid), 'w', encoding='utf-8'),
                      ensure_ascii=False)
        if pg is None:
            unjudged.append({'match_key': r['match_key'], 'centre': got,
                             'why': 'no day listing carries this pair and no page is cached for it'})
            continue
        if (str(pg.get('home_id')), str(pg.get('away_id'))) != pair:
            unjudged.append({'match_key': r['match_key'], 'centre': got, 'ys_match_id': mid,
                             'why': 'page %s names %s/%s' % (mid, pg.get('home_id'), pg.get('away_id'))})
            continue
        if not pg.get('score'):
            unjudged.append({'match_key': r['match_key'], 'centre': got, 'ys_match_id': mid,
                             'why': 'page %s carries no header score' % mid})
            continue
        want = tuple(pg['score'])
        rec = {'match_key': r['match_key'], 'centre': got, 'ys': want, 'joined_by': 'page',
               'ys_match_id': mid, 'source_url': pg.get('source_url'), 'read_at_utc': pg.get('read_at_utc'),
               'page_goals': pg.get('goals'), 'disallowed_minutes': pg.get('disallowed_minutes') or []}
        (agree if want == got else disagree).append(rec)
    return {'finished_with_score': len(rows), 'agree': agree, 'disagree': disagree, 'unjudged': unjudged}


def main(argv=None):
    ap = argparse.ArgumentParser(description='Compare the centre scores to the scores ysscores published.')
    ap.add_argument('--centre', default='match_center.json')
    ap.add_argument('--cache', default=os.path.join(HERE, 'data', 'ys_cache'))
    ap.add_argument('--online', action='store_true',
                    help='read ysscores for a page the cache lacks and write it into the cache (the only network path)')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    out = judge(args.centre, args.cache, online=args.online)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 1 if out['disagree'] else 0
    print('%s | finished with a score %d' % (args.centre, out['finished_with_score']))
    print('agree %d | disagree %d | unjudged %d' % (len(out['agree']), len(out['disagree']), len(out['unjudged'])))
    for r in out['disagree']:
        print('  DISAGREE %-34s centre %d-%d  ys %d-%d  (%s, %s)'
              % (r['match_key'], r['centre'][0], r['centre'][1], r['ys'][0], r['ys'][1],
                 r['joined_by'], r['source_url']))
    for r in out['unjudged']:
        print('  UNJUDGED %-34s %s' % (r['match_key'], r['why']))
    return 1 if out['disagree'] else 0


if __name__ == '__main__':
    sys.exit(main())
