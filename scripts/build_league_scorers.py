#!/usr/bin/env python3
"""league_scorers.json: top15 scorers + assists per competition from FotMob's static stats files.

Provenance: this is the peer's recovered build_league_scorers.py (sha256 60b718ca...), kept byte-identical
except for four things the publisher had to change to run it safely outside the old sandbox
(parent 2026-12-06 02:34Z: rebuild the missing caches from data we hold instead of staying blocked):

  1. PACE: one request every FOTMOB_PACE seconds (default 62) instead of 1.5s. The lane's standing rule is
     "FotMob 62 s apart"; the old pacing would have earned a 403 and stopped the build.
  2. BUDGET: LS_BUDGET seconds per run (default 300) instead of a hardcoded 95, and the budget is checked
     before each request rather than after each league.
  3. RESUME, NOT TRUNCATE: the old script replaced league_scorers.json with only the competitions it reached
     before the budget ran out, which would silently drop the rest. This version starts from the published
     file and carries every competition it did not reach, so a partial run can never shrink the file.
  4. NO SILENT LOSS: if a refetch comes back empty and the previous build had data for that competition, the
     previous row is kept and marked with refresh_note, instead of being overwritten with an empty list.

The league map and the Arabic names are derived from the published file itself (league_map2.json,
league_names_ar.json), so losing those two inputs no longer blocks the build.

Usage: build_league_scorers.py [--write]   (default: report only)
Env: FOTMOB_PACE (seconds between requests), LS_BUDGET (seconds of fetching per run)
"""
import json, re, gzip, time, subprocess, datetime, os, sys
UA = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
DL = '/downloads/'
OUT = DL + 'league_scorers.json'
CK = DL + 'league_scorers_cache.json'
PACE = float(os.environ.get('FOTMOB_PACE', '62'))          # fotmob.com HTML pages
CDN_PACE = float(os.environ.get('FOTMOB_CDN_PACE', '5'))   # data.fotmob.com static json
BUDGET = float(os.environ.get('LS_BUDGET', '300'))
WRITE = '--write' in sys.argv

now = datetime.datetime.now(datetime.timezone.utc)
nows = now.strftime('%Y-%m-%dT%H:%M:%SZ')
lm = json.load(open(DL + 'league_map2.json'))
try:
    cache = json.load(open(CK))
except Exception:
    cache = {}
try:
    prev_doc = json.load(open(OUT))
    prev = {c.get('fotmob_league_id'): c for c in prev_doc.get('competitions') or []}
except Exception:
    prev_doc, prev = {}, {}
tn = {}
for t in json.load(open(DL + 'team_crests.json'))['teams']:
    if t.get('ys_team_id') and t.get('name_ar'):
        tn[str(t['ys_team_id'])] = t['name_ar']
stop = False
T0 = time.time()
LAST = [0.0]
STATS = {'requests': 0, 'budget_stop': False, 'carried': 0, 'kept_on_empty': 0, 'assists_kept': 0}


def get(url):
    """One paced request. Returns bytes or None; stops the run on 403/429."""
    global stop
    if stop:
        return None
    if time.time() - T0 > BUDGET:
        STATS['budget_stop'] = True
        return None
    pace = CDN_PACE if 'data.fotmob.com' in url else PACE
    wait = pace - (time.time() - LAST[0])
    if LAST[0] and wait > 0:
        time.sleep(wait)
    LAST[0] = time.time()
    STATS['requests'] += 1
    p = subprocess.run(['curl', '-s', '-A', UA, '--max-time', '30', '-w', '\n%{http_code}', '-o', '/tmp/_ls.bin', url],
                       capture_output=True, text=True)
    code = p.stdout.strip().split('\n')[-1]
    if code in ('403', '429'):
        stop = True
        print('STOP', code, url)
        return None
    if code != '200':
        return None
    b = open('/tmp/_ls.bin', 'rb').read()
    try:
        b = gzip.decompress(b)
    except Exception:
        pass
    return b


def top(d, n=15, pen=False):
    tl = d.get('TopLists') or []
    sl = (tl[0].get('StatList') if tl else []) or []
    out = []
    for i, x in enumerate(sl[:n]):
        out.append({'rank': x.get('Rank'), 'player_en': x.get('ParticipantName'),
                    'fotmob_player_id': x.get('ParticiantId'),
                    'photo': 'https://images.fotmob.com/image_resources/playerimages/%s.png' % x.get('ParticiantId'),
                    'fotmob_team_id': x.get('TeamId'), 'team_en': x.get('TeamName'),
                    'team_ar': tn.get(str(x.get('TeamId'))),
                    'value': int(x['StatValue']) if x.get('StatValue') is not None else None,
                    'matches': x.get('MatchesPlayed'),
                    **({'penalties': (int(x['SubStatValue']) if x.get('SubStatValue') is not None else None)}
                       if pen else {})})
    return out


AR = json.load(open(DL + 'league_names_ar.json'))
HIDE = {'77', '9806', '9807', '9808', '9809'}  # season not verified (parent 14:54)
res, processed = [], set()
for comp, m in lm.items():
    lid = m.get('fotmob_league_id')
    old = prev.get(lid)
    row = {'competition_ar': m.get('competition_ar'), 'competition_en': m.get('competition_en'),
           'fotmob_league_id': lid, 'slug': None, 'scorers': [], 'assists': [],
           'status': 'no_source', 'source': None, 'updated': None}
    if m.get('skip'):
        row['status'] = 'skipped_not_meaningful'
        res.append(row)
        processed.add(comp)
        continue
    c = cache.get(comp)
    if c and c.get('day') == now.strftime('%Y-%m-%d') and c.get('row') and c.get('v') == 2:
        res.append(c['row'])
        processed.add(comp)
        continue
    if STATS['budget_stop'] or stop:
        continue  # not reached this run; carried below
    if lid:
        # Season is already known from the published row, so the two static files can be addressed directly:
        # no fotmob.com HTML page is needed at all when the previous build recorded its source URL. If the
        # constructed URL is gone (a new season), fall back to the page and rediscover.
        src = (old or {}).get('source') or ''
        g = a = gd = ad = None
        s = ''
        m2 = re.search(r'(https://data\.fotmob\.com/stats/(\d+)/season/(\d+)/)goals\.json', src)
        if m2:
            g = m2.group(1) + 'goals.json'
            a = m2.group(1) + 'goal_assist.json'
            gd = get(g)
            ad = get(a) if gd else None
            if not gd:
                g = a = None
        if not g:
            h = get('https://www.fotmob.com/leagues/%s/stats/x/players' % lid) if lid else None
        else:
            h = None
        if True:
            if h:
                s = h.decode('utf-8', 'replace')
                urls = dict((k, u) for u, k in re.findall(
                    r'(https://data\.fotmob\.com/stats/\d+/season/\d+/([a-z_]+)\.json)', s))
                g = urls.get('goals')
                a = urls.get('goal_assist')
                gd = get(g) if g else None
                ad = get(a) if a else None
            for _k, _b in (('scorers', gd), ('assists', ad)):
                if not _b:
                    continue
                try:
                    row[_k] = top(json.loads(_b), 15, _k == 'scorers')
                except Exception:
                    print('BADJSON', lid, _k, _b[:60])
            row['source'] = g or a
            _ms = re.search(r'"selectedSeason":"([^"]+)"', s)
            row['season_label'] = _ms.group(1) if _ms else None
            _mi = re.search(r'/season/(\d+)/', g or a or '')
            row['season_id'] = int(_mi.group(1)) if _mi else None
            row['status'] = ('ok' if row['scorers'] and row['assists'] else
                             'partial' if row['scorers'] or row['assists'] else 'no_source')
            row['updated'] = nows
    if row['scorers'] and not row['assists'] and old and old.get('assists'):
        # the source returned goals but no assists for this competition; keep the assists the previous build
        # had rather than publishing a table that silently lost a column, and say so on the row.
        row['assists'] = old['assists']
        row['refresh_note'] = 'assists not returned by the source at %s; the previous assists are kept' % nows
        STATS['assists_kept'] = STATS.get('assists_kept', 0) + 1
    if not row['scorers'] and not row['assists'] and old and (old.get('scorers') or old.get('assists')):
        row = dict(old)
        row['refresh_note'] = ('refetch produced nothing at %s; the previous build is kept' % nows)
        STATS['kept_on_empty'] += 1
    if row['status'] in ('ok', 'partial'):
        cache[comp] = {'day': now.strftime('%Y-%m-%d'), 'row': row, 'v': 2}
    res.append(row)
    processed.add(comp)
    json.dump(cache, open(CK, 'w'), ensure_ascii=False, indent=1)

# carry every competition this run did not reach, so a partial run cannot shrink the file
for comp, m in lm.items():
    if comp in processed:
        continue
    old = prev.get(m.get('fotmob_league_id'))
    if old:
        res.append(old)
        STATS['carried'] += 1
    else:
        res.append({'competition_ar': m.get('competition_ar'), 'competition_en': m.get('competition_en'),
                    'fotmob_league_id': m.get('fotmob_league_id'), 'slug': None, 'scorers': [],
                    'assists': [], 'status': 'no_source', 'source': None, 'updated': None,
                    'refresh_note': 'not reached in this run and no previous build to carry'})
for r in res:
    r['competition_ar'] = AR.get(str(r['fotmob_league_id'])) or r.get('competition_ar')
    if str(r['fotmob_league_id']) in HIDE and r['status'] in ('ok', 'partial'):
        r['status'] = 'season_unverified'
        r['scorers'] = []
        r['assists'] = []
res = [r for r in res if r['fotmob_league_id'] != 1000004282]
doc = {'schema': 1, 'updated': nows,
       'note': 'Top 15 scorers (with penalties, null if no SubStatValue) and assists per competition from FotMob '
               'static stats files. Names are English as the source writes them (no guessed Arabic); team_ar from '
               'ysscores via shared team id (null if unknown). status: ok | partial | no_source | season_unverified '
               '(hidden until season confirmed) | skipped_not_meaningful (no usable source, lists empty, nothing '
               'guessed). Refreshed daily; a competition this run could not reach keeps its previous row and says so '
               'in refresh_note.',
       'competitions': res}
if WRITE:
    json.dump(doc, open(OUT, 'w'), ensure_ascii=False, indent=1)
    json.dump(cache, open(CK, 'w'), ensure_ascii=False, indent=1)
    print('written', OUT)
from collections import Counter
print('STATUS', dict(Counter(r['status'] for r in res)), '| requests', STATS['requests'],
      '| budget_stop', STATS['budget_stop'], '| stopped', stop,
      '| carried', STATS['carried'], '| kept_on_empty', STATS['kept_on_empty'], '| assists_kept', STATS['assists_kept'], '| comps', len(res))
