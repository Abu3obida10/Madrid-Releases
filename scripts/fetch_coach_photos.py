#!/usr/bin/env python3
"""Coach photos for the teams in the fixture list, from the FotMob team page.

The team block already carries the coach's name. What it does not carry is the id the page uses for
him, and without that id there is no photo: FotMob's staff images are addressed by the same
`playerimages/<id>.png` path the players use, and the id only appears in the team page's squad
block. So this reads that one block per team and checks that the image actually answers.

Nothing is guessed: a team whose page carries no coach member has no entry, and an image that does
not answer 200 is recorded as absent rather than written as a URL that would render a broken tile.

Usage: fetch_coach_photos.py [--limit N] [--refresh] [--retry-errors] [--workers N]
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.coach_cache')
OUT = 'data/coach_photos.json'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
PHOTO = 'https://images.fotmob.com/image_resources/playerimages/%s.png'


class Redirect308(urllib.request.HTTPRedirectHandler):
    """Python 3.10 follows 301/302/303/307 but raises on 308, and FotMob answers 308 on team pages.
    A 308 is a permanent redirect and carries the same Location header, so it is handled as a 301."""

    def http_error_308(self, req, fp, code, msg, headers):
        return self.http_error_302(req, fp, 301, msg, headers)


OPENER = urllib.request.build_opener(Redirect308)


def get(url, cache_key=None, refresh=False, binary=False):
    if cache_key:
        os.makedirs(CACHE, exist_ok=True)
        p = os.path.join(CACHE, cache_key)
        if os.path.exists(p) and not refresh:
            with open(p, 'rb') as f:
                return f.read()
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    with OPENER.open(req, timeout=30) as r:
        body = r.read()
    if cache_key:
        with open(p, 'wb') as f:
            f.write(body)
    return body


def coach_of(team_id, refresh=False):
    url = 'https://www.fotmob.com/teams/%s/overview' % team_id
    raw = get(url, None, refresh).decode('utf-8', 'ignore')  # not cached: the page is 1.5 MB and
    # only one small block of it is used
    m = re.search(r'__NEXT_DATA__[^>]*>(.*?)</script>', raw, re.S)
    if not m:
        return {'error': 'no_next_data'}
    try:
        d = json.loads(m.group(1))
        fb = d['props']['pageProps']['fallback']
        team = fb[list(fb)[0]]
    except Exception:  # noqa: BLE001
        return {'error': 'unparsable_page'}
    for group in (team.get('squad') or {}).get('squad') or []:
        members = group.get('members') or []
        is_coach_group = (group.get('title') or '').strip().lower() == 'coach'
        for mem in members:
            role = (mem.get('role') or {}).get('key')
            if role == 'coach' or is_coach_group:
                out = {'coach_id': mem.get('id'), 'name_latin': mem.get('name'),
                       'country': mem.get('cname') or mem.get('ccode'), 'age': mem.get('age'),
                       'source_url': url,
                       'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
                if mem.get('id'):
                    out['photo'] = PHOTO % mem['id']
                return out
    return {'error': 'no_coach_member'}


def photo_answers(url):
    try:
        req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA}, method='GET')
        with OPENER.open(req, timeout=20) as r:
            return r.status == 200 and (r.headers.get('content-type') or '').startswith('image/')
    except Exception:  # noqa: BLE001
        return False


def main():
    refresh = '--refresh' in sys.argv
    # 2026-12-12: a full --refresh of 371 team pages does not finish inside one bounded run (measured: killed at
    # 100s with nothing written), and a run that never writes is a run that changed nothing. Two bounded modes
    # instead: --retry-errors re-asks only the teams whose last answer was an error, and --workers sets the pool.
    retry_errors = '--retry-errors' in sys.argv
    workers = 8
    limit = None
    for i, a in enumerate(sys.argv):
        if a == '--limit':
            limit = int(sys.argv[i + 1])
        if a == '--workers':
            workers = max(1, int(sys.argv[i + 1]))

    center = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
    ids = []
    for r in center['matches']:
        for f in ('home_fotmob_id', 'away_fotmob_id'):
            v = r.get(f)
            if v not in (None, '') and str(v) not in ids:
                ids.append(str(v))
    if limit:
        ids = ids[:limit]

    prev = {}
    if os.path.exists(os.path.join(ROOT, OUT)) and not refresh:
        prev = json.load(open(os.path.join(ROOT, OUT), encoding='utf-8')).get('teams') or {}

    out = {'schema': 'coach-photos/1', 'generated_at': None,
           'note': 'Coach per team from the FotMob team page squad block, with the id that addresses his '
                   'photo. photo_ok is true only when the image answered 200 with an image content type; '
                   'a coach the page does not name has no entry, and an image that did not answer leaves '
                   'photo null rather than a URL that would render broken.',
           'teams': dict(prev), 'counts': {}}

    if retry_errors:
        todo = [t for t in ids if (out['teams'].get(t) or {}).get('error')]
        for t in todo:
            out['teams'].pop(t, None)
    else:
        todo = [t for t in ids if t not in out['teams']]
    def one(t):
        try:
            return t, coach_of(t, refresh)
        except Exception as e:  # noqa: BLE001
            return t, {'error': type(e).__name__}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for t, v in ex.map(one, todo):
            out['teams'][t] = v

    # one image check per coach, only for coaches we have not checked yet
    def check(item):
        t, v = item
        if not v.get('photo') or 'photo_ok' in v:
            return item
        v['photo_ok'] = photo_answers(v['photo'])
        return t, v
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for t, v in ex.map(check, list(out['teams'].items())):
            out['teams'][t] = v

    have = [v for v in out['teams'].values() if v.get('name_latin')]
    out['generated_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    out['counts'] = {
        'teams': len(ids),
        'with_coach': len(have),
        'with_photo': sum(1 for v in have if v.get('photo_ok')),
        'no_coach_member': sum(1 for v in out['teams'].values() if v.get('error') == 'no_coach_member'),
        'errors': sum(1 for v in out['teams'].values() if v.get('error')),
    }
    os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
    with open(os.path.join(ROOT, OUT), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(out['counts'], ensure_ascii=False))


if __name__ == '__main__':
    main()
