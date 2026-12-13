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
  5. ATTRIBUTION (owner 2026-12-07): a table is published only when the row names the stats file it came from and
     that file belongs to the row's own league, and two competitions may not carry the same rows at the same
     updated time. Resuming from the published file made a wrong body permanent - 139 was carrying the Egyptian
     league's rows, 10074 the Conference League's - so the rules live in league_scorers_guard.py and refuse the
     write. A league id with no stats page keeps status no_source instead of inheriting a neighbour's table.

The league map and the Arabic names are derived from the published file itself (league_map2.json,
league_names_ar.json), so losing those two inputs no longer blocks the build.

Usage: build_league_scorers.py [--write]   (default: report only)
Env: FOTMOB_PACE (seconds between requests), LS_BUDGET (seconds of fetching per run)
"""
import json, re, gzip, time, subprocess, datetime, os, sys, tempfile
UA = 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
# 2026-12-10: the paths were a sandbox's. `/downloads/` only exists on the machine this was recovered from, so no
# workflow could run it and the file it owns was written by hand whenever someone remembered. The inputs now live in
# the checkout it runs in: league_map2.json and league_names_ar.json are committed beside it, team_crests.json is
# already published here, and the output is the served file. LEAGUE_SCORERS_ROOT points a run at a copy.
ROOT = os.environ.get('LEAGUE_SCORERS_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DL = ROOT + os.sep
OUT = os.path.join(ROOT, 'league_scorers.json')


def map_path(name):
    """One of the two committed maps: data/ first, the root name still read so an older checkout runs.

    They lived at the root until 2026-12-10, and the manifest guard reads every root json as a file the worker
    must serve - `FAIL not served by the worker: league_map2.json, league_names_ar.json` on every details run
    from 10:09Z. They are inputs nothing serves: build_league_scorers.py is their only reader in the repo.
    """
    moved = os.path.join(DL, 'data', name)
    return moved if os.path.exists(moved) else DL + name
# the resume cache is scratch, not a published file: it lives outside the tree so a run never commits it, and a
# run that starts without it simply refetches what its budget allows and carries the rest from the published file.
CK = os.environ.get('LEAGUE_SCORERS_CACHE') or os.path.join(tempfile.gettempdir(), 'league_scorers_cache.json')
PACE = float(os.environ.get('FOTMOB_PACE', '62'))          # fotmob.com HTML pages
CDN_PACE = float(os.environ.get('FOTMOB_CDN_PACE', '5'))   # data.fotmob.com static json
BUDGET = float(os.environ.get('LS_BUDGET', '300'))
WRITE = '--write' in sys.argv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from write_attempt import nonnull, record_refusal, write_attempt  # noqa: E402  the one attempt record every guard writes
from league_scorers_guard import (league_of, body_is_sourced, pick_stats_urls, repair_unsourced,  # noqa: E402
                                  guard_no_copies)
from scorer_row_names import re_resolve_names  # noqa: E402  re-derived names on carried rows

now = datetime.datetime.now(datetime.timezone.utc)
nows = now.strftime('%Y-%m-%dT%H:%M:%SZ')
lm = json.load(open(map_path('league_map2.json')))
try:
    cache = json.load(open(CK))
except Exception:
    cache = {}
# a cached body that cannot be attributed to its own league is another competition's table: drop it here too, or
# the next run would republish it before any fetch gets a chance to correct it
cache = dict((k, v) for k, v in cache.items() if body_is_sourced((v or {}).get('row') or {}))
try:
    prev_doc = json.load(open(OUT))
    prev = {c.get('fotmob_league_id'): c for c in prev_doc.get('competitions') or []}
except Exception:
    prev_doc, prev = {}, {}


def age_minutes(stamp, now=None):
    """How long ago the file says it was written, or None when it does not say. Unknown never skips a run."""
    try:
        then = datetime.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None
    return int(((now or datetime.datetime.now(datetime.timezone.utc)) - then).total_seconds() // 60)


def dropped_competitions(prev_doc, res):
    """The competitions the previous file carried that this build would not publish. Must be empty."""
    before = {c.get('fotmob_league_id') for c in prev_doc.get('competitions') or []}
    after = {r.get('fotmob_league_id') for r in res}
    return sorted(x for x in before - after if x is not None)


# 2026-12-10: a lane runs this every hour and FotMob is paced, so a run whose own file is hours old is the only run
# worth making. Without this the hourly cron would refetch 38 competitions every hour for no new rows.
MAX_AGE = int(os.environ.get('LS_MAX_AGE_MINUTES', '360'))
if '--force' not in sys.argv and prev_doc.get('updated'):
    _age = age_minutes(prev_doc['updated'])
    if _age is not None and _age < MAX_AGE:
        print('skip: %s was written %d minute(s) ago (limit %d, LS_MAX_AGE_MINUTES); --force fetches anyway'
              % (os.path.relpath(OUT, ROOT), _age, MAX_AGE))
        sys.exit(0)
tn = {}
for t in json.load(open(DL + 'team_crests.json'))['teams']:
    if t.get('ys_team_id') and t.get('name_ar'):
        tn[str(t['ys_team_id'])] = t['name_ar']
# 2026-12-13 (parent): the crests map is keyed by ys_team_id and a scorer row carries only fotmob_team_id, so a
# team outside that map keeps an empty name even when it is in a competition the centre carries - measured on the
# served file: 15 rows in four cup competitions with no team_ar, none of their ids in the map. This map is the join
# by fotmob id, beside the crests map rather than instead of it, and every name in it is the owner's.
try:
    _fotmob_names = (json.load(open(os.path.join(ROOT, 'data', 'team_names_fotmob_ar.json'))) or {}).get('teams') or {}
except (OSError, ValueError):
    _fotmob_names = {}
for _tid, _name in _fotmob_names.items():
    if _tid and _name:
        tn.setdefault(str(_tid), _name)
stop = False
T0 = time.time()
LAST = [0.0]
STATS = {'requests': 0, 'budget_stop': False, 'carried': 0, 'kept_on_empty': 0, 'assists_kept': 0}


def get(url, follow=False):
    """One paced request. Returns bytes or None; stops the run on 403/429.

    follow=True follows redirects, which is how a league with no stats page tells us so: its stats URL lands on the
    league overview. Without it the 308 reads as a failed request and the row silently keeps its old table.
    """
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
    p = subprocess.run(['curl', '-s', '-A', UA, '--max-time', '30', '-w', '\n%{http_code}', '-o', '/tmp/_ls.bin']
                       + (['-L'] if follow else []) + [url], capture_output=True, text=True)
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


AR = json.load(open(map_path('league_names_ar.json')))
HIDE = {'77', '9806', '9807', '9808', '9809'}  # season not verified (parent 14:54)
res, processed = [], set()
for comp, m in lm.items():
    lid = m.get('fotmob_league_id')
    old = prev.get(lid)
    row = {'competition_ar': m.get('competition_ar'), 'competition_en': m.get('competition_en'),
           'fotmob_league_id': lid, 'slug': None, 'scorers': [], 'assists': [],
           'status': 'no_source', 'source': None, 'updated': None}
    absent = False   # the source has no stats page for this league at all, as opposed to a failed request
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
        if league_of(src) != str(lid):
            src = ''   # a URL that names another league is not a source for this row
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
            h = get('https://www.fotmob.com/leagues/%s/stats/x/players' % lid, follow=True) if lid else None
        else:
            h = None
        if True:
            if h:
                s = h.decode('utf-8', 'replace')
                urls = pick_stats_urls(s, lid)   # only this league's links: a page can carry other leagues'
                absent = not urls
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
    if absent and not row['scorers'] and not row['assists']:
        # the source has no stats page for this competition, so no table for it can be checked. Say that, and never
        # inherit a neighbour's table in its place.
        row['status'] = 'no_source'
        row['updated'] = nows
        row['refresh_note'] = ('no stats page for this league id at %s: the stats URL lands on the league overview and '
                               'carries no stats files. Nothing is guessed.' % nows)
    if not absent and not row['scorers'] and not row['assists'] and old and (old.get('scorers') or old.get('assists')):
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
# 2026-12-11 (parent): a carried row is re-derived, not copied. competition_ar above was already re-resolved; the
# team name was not, so a row written before its team reached team_crests.json stayed empty for good - measured on
# the served file: 20 rows with an empty team_ar whose id the crests file already carries a name for.
re_resolve_names(res, tn)
res = [r for r in res if r['fotmob_league_id'] != 1000004282]
# a table with no source of its own is another competition's rows wearing this one's name:
# drop it on the row, then refuse the write outright if two competitions still carry the same rows at one stamp
res, _repaired = repair_unsourced(res, nows)
if _repaired:
    print('REPAIRED', [(r['fotmob_league_id'], r['competition_ar']) for r in _repaired])
try:
    guard_no_copies(res)
except ValueError as _nocopies:
    # 2026-12-11 (parent): this guard raises from another module, so nothing was ever written where a reader of
    # league_scorers.json could see that two competitions were about to carry the same rows.
    record_refusal(OUT, {'competitions': res}, nonnull(prev_doc), nonnull({'competitions': res}),
                   why=str(_nocopies))
    raise
doc = {'schema': 1, 'updated': nows,
       'note': 'Top 15 scorers (with penalties, null if no SubStatValue) and assists per competition from FotMob '
               'static stats files. Names are English as the source writes them (no guessed Arabic); team_ar from '
               'ysscores via shared team id (null if unknown). status: ok | partial | no_source | season_unverified '
               '(hidden until season confirmed) | skipped_not_meaningful (no usable source, lists empty, nothing '
               'guessed). Refreshed daily; a competition this run could not reach keeps its previous row and says so '
               'in refresh_note.',
       'competitions': res}
dropped = dropped_competitions(prev_doc, res)
if dropped and '--allow-shrink' not in sys.argv:
    print('REFUSED: this build would drop %d competition(s) the published file carries: %s'
          % (len(dropped), ', '.join(str(x) for x in dropped)))
    print('the file on disk is unchanged; --allow-shrink publishes the smaller file on purpose')
    record_refusal(OUT, {'competitions': res}, nonnull(prev_doc), nonnull({'competitions': res}),
                   why='this build would drop %d competition(s) the published file carries'
                       % len(dropped))
    sys.exit(1)
if WRITE:
    # 2026-12-10: the write was a bare json.dump, so `updated` moved with the clock instead of with the rows and the
    # file named a fresh instant over three-day-old content. save_feed moves the stamps only when the body moved.
    from feed_stamp import save_feed
    write_attempt(doc, nonnull(doc), False, path=OUT)
    changed, stamp = save_feed(OUT, doc)
    json.dump(cache, open(CK, 'w'), ensure_ascii=False, indent=1)
    print('written', OUT, '(changed)' if changed else '(unchanged)', stamp)
from collections import Counter
print('STATUS', dict(Counter(r['status'] for r in res)), '| requests', STATS['requests'],
      '| budget_stop', STATS['budget_stop'], '| stopped', stop,
      '| carried', STATS['carried'], '| kept_on_empty', STATS['kept_on_empty'], '| assists_kept', STATS['assists_kept'], '| comps', len(res))
