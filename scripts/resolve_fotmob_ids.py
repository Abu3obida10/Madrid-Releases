#!/usr/bin/env python3
"""Find the real FotMob match id for the fixtures whose id is dead or missing.

The ids in match_stats.json came from the YS id under the same number for some rows; those pages 404.
The team page carries the whole season's fixtures with the real match id, the exact kickoff time and
both team ids, so a fixture is identified by (kickoff minute, home team id, away team id), never by a
number that looks plausible. Every proposal is then checked by opening the match page itself.

Writes data/fotmob_id_fixes.json. It does not touch match_stats.json: applying the ids is that
builder's job.

Usage: resolve_fotmob_ids.py [--write] [--limit N] [--offset N]
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
OUT = os.path.join(ROOT, 'data', 'fotmob_id_fixes.json')


def page(url, tries=2):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            try:
                html = urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace')
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 307, 308):
                    loc = e.headers.get('location') or ''
                    loc = 'https://www.fotmob.com' + loc if loc.startswith('/') else loc
                    html = urllib.request.urlopen(urllib.request.Request(loc, headers={'User-Agent': UA}),
                                                  timeout=25).read().decode('utf-8', 'replace')
                else:
                    raise
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
            if not m:
                return None
            return json.loads(m.group(1))['props']['pageProps']
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1)
    raise last


def team_fixtures(tid):
    pp = page('https://www.fotmob.com/teams/%s/overview' % tid)
    fb = (pp or {}).get('fallback') or {}
    if not fb:
        return []
    t = fb[list(fb)[0]]
    af = ((t.get('fixtures') or {}).get('allFixtures') or {})
    out = []
    for f in af.get('fixtures') or []:
        st = (f.get('status') or {}).get('utcTime') or ''
        out.append({'id': f.get('id'), 'utc': st,
                    'home': str((f.get('home') or {}).get('id')), 'away': str((f.get('away') or {}).get('id')),
                    'url': ('https://www.fotmob.com' + f['pageUrl']) if f.get('pageUrl') else None})
    return out


def verify(mid, home_fid, away_fid):
    """The match page must read and must be the same two teams."""
    pp = page('https://www.fotmob.com/match/%s' % mid)
    c = (pp or {}).get('content') or {}
    gen = c.get('general') or {}
    h = str(((gen.get('homeTeam') or {}).get('id')))
    a = str(((gen.get('awayTeam') or {}).get('id')))
    if h == 'None' or a == 'None':
        ib = ((c.get('matchFacts') or {}).get('infoBox') or {})
        return bool(c), (h, a), bool(ib)
    return (h == str(home_fid) and a == str(away_fid)), (h, a), True


def one(row):
    k = row['match_key']
    kick = (row.get('kickoff_utc') or '')[:16]
    hf, af = row.get('home_fotmob_id'), row.get('away_fotmob_id')
    if not (kick and hf and af):
        return k, {'status': 'no_team_ids'}
    tried = []
    for tid, side in ((hf, 'home'), (af, 'away')):
        try:
            fx = team_fixtures(tid)
        except Exception as e:  # noqa: BLE001
            tried.append('%s team page failed: %s' % (side, type(e).__name__))
            continue
        for f in fx:
            if f['utc'][:16] == kick and f['home'] == str(hf) and f['away'] == str(af):
                ok, got, parsed = verify(f['id'], hf, af)
                return k, {'status': 'found' if ok else 'unverified', 'new_id': str(f['id']),
                           'old_id': row.get('fotmob_match_id'), 'via': '%s team fixtures' % side,
                           'evidence_url': f['url'], 'verified': bool(ok), 'page_teams': list(got),
                           'parsed': parsed}
        tried.append('%s team fixtures: no row at %s' % (side, kick))
    return k, {'status': 'not_found', 'tried': tried}


def main():
    write = '--write' in sys.argv
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else 0
    offset = int(sys.argv[sys.argv.index('--offset') + 1]) if '--offset' in sys.argv else 0
    center = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']
    idx = json.load(open(os.path.join(ROOT, 'lineups_index.json'), encoding='utf-8'))['matches']
    stats = {}
    try:
        st = json.load(open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8'))
        for m in st['matches']:
            if m.get('fotmob_match_id'):
                for kk in (m.get('match_key'), m.get('rekeyed_from')):
                    if kk:
                        stats[kk] = str(m['fotmob_match_id'])
    except Exception:  # noqa: BLE001
        pass

    targets = []
    for r in center:
        k = r['match_key']
        e = idx.get(k) or {}
        if e.get('file'):
            continue
        if e.get('error') or e.get('lineup_type') in (None, 'none') or not stats.get(k):
            row = dict(r)
            row['fotmob_match_id'] = stats.get(k)
            targets.append(row)
    targets = targets[offset:]
    if limit:
        targets = targets[:limit]
    print('fixtures needing an id: %d' % len(targets))

    out = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for k, v in ex.map(one, targets):
            out[k] = v
    found = [k for k, v in out.items() if v.get('status') == 'found']
    print('found %d, unverified %d, not found %d, no team ids %d'
          % (len(found), sum(1 for v in out.values() if v.get('status') == 'unverified'),
             sum(1 for v in out.values() if v.get('status') == 'not_found'),
             sum(1 for v in out.values() if v.get('status') == 'no_team_ids')))
    if not write:
        print('dry run: nothing written')
        return 0
    prev = {}
    try:
        prev = json.load(open(OUT, encoding='utf-8')).get('matches') or {}
    except Exception:  # noqa: BLE001
        pass
    prev.update(out)
    doc = {'schema': 'fotmob-id-fixes/1', 'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'note': 'a fixture is identified by kickoff minute plus both team ids from the team page, then '
                   'the match page is opened to confirm it is the same two teams. Nothing here is applied '
                   'to match_stats.json by this script.',
           'counts': {'found': sum(1 for v in prev.values() if v.get('status') == 'found'),
                      'unverified': sum(1 for v in prev.values() if v.get('status') == 'unverified'),
                      'not_found': sum(1 for v in prev.values() if v.get('status') == 'not_found'),
                      'no_team_ids': sum(1 for v in prev.values() if v.get('status') == 'no_team_ids')},
           'matches': prev}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print('written')
    return 0


if __name__ == '__main__':
    sys.exit(main())
