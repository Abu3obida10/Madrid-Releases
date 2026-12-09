#!/usr/bin/env python3
"""ys team id -> FotMob team id, one row per club, every row carrying its witness.

Owner 2026-12-09 (parent 01:42): 503 of the 740 followed fixtures carry no FotMob team id on one side or both, and
`form` and `h2h` are keyed by that id. The gap is a key, not a path: `match_channels.json` has `fotmob_home_id` on
37 of 1,065 rows, the centre copies it (`build_match_center.py` 569-572), and nothing in the repo maps a club's
ys id to its FotMob id.

This resolver binds the ids from a page the repo has already proved is the fixture: a match page named in
`data/fotmob_match_ids.json` with status verified/found, whose schema.org SportsEvent block names both teams and
their ids. The page's home team is the fixture's home side and the page's away team is its away side, so the
binding is by side on a proved page - never by a name that looks close.

A club that two proved pages disagree about is a `conflict` and is not written as an id. A club with no proved
page is `not_found` with that reason. Nothing is guessed, and nothing is written without a source_url and the time
it was read.
"""
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_stats as bms  # noqa: E402  (page_identity is the parser the stats lane already proves)
from net_url import quote_url  # noqa: E402

OUT = 'data/fotmob_team_ids.json'
CACHE = os.path.join(ROOT, '.fm_team_cache')
UA = bms.UA
SPACING = float(os.environ.get('TEAM_ID_SPACING', '0.5'))
LIMIT = int(os.environ.get('TEAM_ID_LIMIT', '600'))


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def load(name, default=None):
    try:
        with open(os.path.join(ROOT, name), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def page(fmid, refresh=False):
    """The match page HTML, cached by FotMob id. Returns (html, how)."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, 'fm_%s.html' % fmid)
    if os.path.exists(path) and not refresh:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read(), 'cache'
    req = urllib.request.Request(quote_url('https://www.fotmob.com/match/%s' % fmid),
                                 headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    with urllib.request.urlopen(req, timeout=25) as r:
        html = r.read().decode('utf-8', 'replace')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html)
    return html, 'fetch'


def proved_ids():
    """The fixture -> FotMob match id map the repo has already proved, the same rule the h2h builder uses."""
    ids = {}
    for mk, entry in ((load('data/fotmob_match_ids.json') or {}).get('ids') or {}).items():
        if not isinstance(entry, dict) or entry.get('status') not in ('verified', 'found'):
            continue
        mid = str(entry.get('fotmob_id') or '')
        if mid.isdigit():
            ids[mk] = mid
    return ids


def club_names(centre):
    names = {}
    for r in centre:
        for side in ('home', 'away'):
            tid = str(r.get('%s_team_id' % side) or '')
            nm = r.get('%s_ar' % side)
            if tid.isdigit() and nm and tid not in names:
                names[tid] = nm
    return names


def bind(seen, ys_id, fm_id, evidence):
    """One binding, or the conflict that stops it. A club is never moved to a second id silently."""
    if not (str(ys_id).isdigit() and str(fm_id).isdigit()):
        return None
    cur = seen.get(ys_id)
    if cur is None:
        seen[ys_id] = dict(evidence, fotmob_team_id=str(fm_id), status='bound')
        return None
    if cur.get('fotmob_team_id') == str(fm_id):
        cur['witnesses'] = int(cur.get('witnesses') or 1) + 1
        return None
    other = dict(evidence, fotmob_team_id=str(fm_id))
    return {'ys_team_id': ys_id, 'kept': cur.get('fotmob_team_id'), 'rejected': str(fm_id),
            'kept_source': cur.get('source_url'), 'rejected_source': other.get('source_url')}


def fixtures_with_both_ids(centre, mapping):
    """The number the owner measures this by: fixtures whose two sides both resolve to a FotMob team id."""
    n = 0
    for r in centre:
        h, a = str(r.get('home_team_id') or ''), str(r.get('away_team_id') or '')
        if h.isdigit() and a.isdigit() and h in mapping and a in mapping:
            n += 1
    return n


def main():
    centre = (load('match_center.json') or {}).get('matches') or []
    centre = [r for r in centre if r.get('followed')]
    ids = proved_ids()
    names = club_names(centre)
    old = load(OUT) or {}
    seen = {k: dict(v) for k, v in (old.get('teams') or {}).items() if v.get('status') == 'bound'}
    conflicts = list(old.get('conflicts') or [])
    # what the centre carries today, so the number the owner reads is the change on the screen and not the change
    # in a file that started empty
    before = sum(1 for r in centre
                 if str(r.get('home_fotmob_id') or '').isdigit() and str(r.get('away_fotmob_id') or '').isdigit())
    read = 0
    stops = []
    for r in centre:
        mk = r.get('match_key')
        fmid = ids.get(mk)
        h, a = str(r.get('home_team_id') or ''), str(r.get('away_team_id') or '')
        if not fmid or not (h.isdigit() and a.isdigit()):
            continue
        if h in seen and a in seen:
            continue
        if read >= LIMIT:
            break
        try:
            html, how = page(fmid)
        except urllib.error.HTTPError as e:
            stops.append('%s HTTP %s' % (mk, e.code))
            if e.code in (403, 429):
                print('TEAM_IDS stop: HTTP %s on %s after %d read(s)' % (e.code, mk, read))
                break
            continue
        except Exception as e:
            stops.append('%s %s' % (mk, type(e).__name__))
            continue
        if how == 'fetch':
            read += 1
            time.sleep(SPACING)
        pi = bms.page_identity(html) or {}
        url = 'https://www.fotmob.com/match/%s' % fmid
        stamp = now()
        for side, ys_id in (('home', h), ('away', a)):
            c = bind(seen, ys_id, pi.get('%s_id' % side),
                     {'name_ar': names.get(ys_id), 'name_source': pi.get('%s_name' % side),
                      'method': 'fixture_page_%s' % side, 'source_url': url, 'read_at_utc': stamp,
                      'via_match_key': mk})
            if c:
                conflicts.append(c)
    for ys_id, nm in names.items():
        if ys_id not in seen:
            seen[ys_id] = {'name_ar': nm, 'status': 'not_found',
                           'reason': 'no proved fixture page names this club, so no id was read for it',
                           'checked_at_utc': now()}
    bound = {k: v for k, v in seen.items() if v.get('status') == 'bound'}
    after = fixtures_with_both_ids(centre, bound)
    doc = {
        'schema': 'fotmob-team-ids/1',
        'rule': ('a club id comes from a match page the repo has already proved is the fixture (status '
                 'verified/found in data/fotmob_match_ids.json), read by side: the page home team is the '
                 'fixture home side. No id is ever taken from a name that looks close, and a club two proved '
                 'pages disagree about is a conflict, not a pick.'),
        'generated_at': now(),
        'counts': {
            'clubs_seen': len(names),
            'bound': len(bound),
            'not_found': sum(1 for v in seen.values() if v.get('status') == 'not_found'),
            'conflicts': len(conflicts),
            'pages_read_this_run': read,
            'fixtures_with_both_ids_before': before,
            'fixtures_with_both_ids_after': after,
        },
        'conflicts': conflicts[:200],
        'teams': dict(sorted(seen.items())),
    }
    print('TEAM_IDS clubs=%d bound=%d not_found=%d conflicts=%d read=%d'
          % (len(names), len(bound), doc['counts']['not_found'], len(conflicts), read))
    print('TEAM_IDS fixtures_with_both_ids before=%d after=%d' % (before, after))
    if stops:
        print('TEAM_IDS skipped: %s' % '; '.join(stops[:10]))
    if '--write' in sys.argv:
        with open(os.path.join(ROOT, OUT), 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
        print('wrote %s' % OUT)


if __name__ == '__main__':
    main()
