#!/usr/bin/env python3
"""Build player_stats/index.json: per-fixture player numbers for both squads.

Why this file exists
--------------------
The match-details page had nothing about the players themselves. The centre carries
team-level stats (match_stats.json) and season team rows (team_stats.json), and the lineup
shard carries who was picked, but nothing joined the two: for the XI and the bench of either
side there were no appearances, goals, assists, cards, minutes or rating.

What it holds, and the two rules that decide it
-----------------------------------------------
  * One block per fixture, self-contained: home and away squads with each player's numbers
    inline, so the screen reads one match row and draws it without a second lookup.
  * Every number sits inside a `season` block that names the competition and the season the
    source states for THAT PLAYER. That is his primary league, not the fixture's competition:
    a league figure is never presented as a cup figure, and the block says which league it is.
  * Absent is absent. A player with no page, or a field the source does not print, has no key
    at all - never 0, never "", never a dash. The squad entry stays (he was picked) and carries
    `season_absent` with the reason instead.
  * Symmetry: for each field, if one side can state it and the other side cannot for any player,
    the field is dropped from BOTH sides and the reason is written in `omitted`. A lopsided
    comparison is worse than a missing one.

Where the numbers come from
---------------------------
The FotMob public player page (`https://www.fotmob.com/players/<id>/`), page data `mainLeague`
- the same source family and the same fetch pattern as scripts/build_match_stats.py and
team_blocks/. No key, no paid tier, no scraping of anything behind a login. The squad itself
(and the FotMob player ids) comes from the lineup shard the lineups lane publishes; this script
never invents an XI and never fills one from a squad list.

Two shapes, and they are not the same job
-----------------------------------------
  * player_stats/index.json - every fixture in one document. The audit and full-refresh path, and what a server
    wants. At 243 fixtures it is 8.3 MB: fine on a server, wrong on the box.
  * player_stats/<slug>.json - one fixture per file, the row plus its match_key. This is what the screen reads,
    because the TV has 1 GB of RAM and parsing 8.3 MB into objects costs several times that in heap. The slug rule
    is the one lineups/ uses (`re.sub(r'[^A-Za-z0-9]+', '_', key).strip('_')`), so one match key has one name in
    both directories. `--shards-only` rebuilds them from a pushed index with no network.

Budget
------
One page read per player, cached in .stats_cache/player_<id>.json. A run reads at most
N_PLAYERS uncached players, nearest fixture first (next 72 hours, then the recent past), so a
fresh file grows into coverage instead of trying to read thousands of pages in one go.

Reading 3,305 pages on 2026-12-08 took about 8 minutes at 7-8 pages a second with no blocks, by setting
PLAYER_WORKERS=12 and PLAYER_SPACING=0.12 for that run only. The defaults below stay at 4 and 0.25: the env vars
are the way to go faster, not the constants, and a 403/429 stops the run rather than pushing through it.
"""
import concurrent.futures
import datetime
import gzip
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('REPO_ROOT') or os.path.dirname(HERE)
CACHE = os.environ.get('PLAYER_CACHE') or os.path.join(ROOT, '.stats_cache')
OUT_DIR = os.path.join(ROOT, 'player_stats')
OUT = os.path.join(OUT_DIR, 'index.json')
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
NOW_DT = datetime.datetime.now(datetime.timezone.utc)
NOW = NOW_DT.strftime('%Y-%m-%dT%H:%M:%SZ')

N_PLAYERS = int(os.environ.get('N_PLAYERS', '1200'))
WORKERS = int(os.environ.get('PLAYER_WORKERS', '4'))
SPACING = float(os.environ.get('PLAYER_SPACING', '0.25'))
CACHE_MAX_AGE_DAYS = int(os.environ.get('PLAYER_CACHE_DAYS', '3'))
MISS_MAX_AGE_HOURS = int(os.environ.get('PLAYER_MISS_HOURS', '12'))
UPCOMING_DAYS = int(os.environ.get('PLAYER_UPCOMING_DAYS', '4'))
PAST_DAYS = int(os.environ.get('PLAYER_PAST_DAYS', '3'))

# FotMob's localizedTitleId -> our field key. Anything not listed is kept verbatim under
# `extra` with the title the source printed, because it is genuinely about that player and
# dropping it would be losing data; inventing our own name for it would be worse.
FIELD_MAP = {
    'matches_uppercase': 'appearances',
    'player_started_matches': 'starts',
    'minutes_played': 'minutes',
    'goals': 'goals',
    'assists': 'assists',
    'yellow_cards': 'yellow_cards',
    'red_cards': 'red_cards',
    'rating': 'rating',
    'clean_sheet_title': 'clean_sheets',
    'goals_conceded': 'goals_conceded',
    'saved_penalties': 'saved_penalties',
}
LABEL_AR = {
    'appearances': 'المشاركات',
    'starts': 'أساسي',
    'minutes': 'الدقائق',
    'goals': 'الأهداف',
    'assists': 'التمريرات الحاسمة',
    'yellow_cards': 'البطاقات الصفراء',
    'red_cards': 'البطاقات الحمراء',
    'rating': 'التقييم',
    'clean_sheets': 'الشباك النظيفة',
    'goals_conceded': 'الأهداف المستقبلة',
    'saved_penalties': 'ركلات الترجيح التي تصدى لها',
}

_lock = threading.Lock()
_stop = threading.Event()
_last_call = [0.0]


# ------------------------------------------------------------------ fetching
def fetch_player(pid):
    """One public player page, gzip, parsed to the small block the file needs."""
    url = 'https://www.fotmob.com/players/%s/player' % pid
    with _lock:
        if _stop.is_set():
            return None, 'stopped'
        gap = SPACING - (time.time() - _last_call[0])
        _last_call[0] = time.time() + max(0.0, gap)
    if gap > 0:
        time.sleep(gap)
    headers = {
        'User-Agent': UA,
        'Accept-Language': 'en,ar;q=0.8',
        'Accept-Encoding': 'gzip',
    }
    try:
        html, final_url = http_get(url, headers)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            with _lock:
                _stop.set()
            print('BLOCKED %s %s' % (e.code, url))
        return None, 'http %s' % e.code
    except Exception as e:  # noqa: BLE001 - any transport failure is a miss, not a crash
        return None, 'err %s' % e
    block = parse_player(html, pid)
    if block.get('season'):
        block['season']['source_url'] = final_url
    return block, None


def http_get(url, headers, redirects=4):
    """GET following every redirect code urllib ignores, 308 included - FotMob answers
    /players/<id>/player with a 308 to the canonical slug URL."""
    for _ in range(redirects + 1):
        req = urllib.request.Request(quote_url(url), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    body = gzip.decompress(body)
                return body.decode('utf-8', 'replace'), r.url
        except urllib.error.HTTPError as e:
            loc = e.headers.get('Location') if e.headers else None
            if e.code in (301, 302, 303, 307, 308) and loc:
                url = urllib.parse.urljoin(url, loc)
                continue
            raise
    raise urllib.error.HTTPError(url, 508, 'too many redirects', None, None)


def parse_player(html, pid):
    i = html.find('__NEXT_DATA__')
    if i < 0:
        return {'state': 'no_page_data'}
    s = html.find('>', i) + 1
    e = html.find('</script>', s)
    if s <= 0 or e < 0:
        return {'state': 'no_page_data'}
    try:
        data = json.loads(html[s:e])['props']['pageProps'].get('data')
    except Exception:  # noqa: BLE001
        return {'state': 'no_page_data'}
    if not isinstance(data, dict):
        return {'state': 'no_page_data'}
    ml = data.get('mainLeague') or {}
    rows = ml.get('stats') or []
    season = {}
    extra = {}
    for row in rows:
        key = FIELD_MAP.get(row.get('localizedTitleId') or '')
        val = row.get('value')
        if val is None:
            continue
        if key is None:
            extra[row.get('title') or '?'] = val
            continue
        if key == 'rating':
            try:
                val = round(float(val), 2)
            except (TypeError, ValueError):
                continue
        season[key] = val
    block = {
        'state': 'ok' if season else 'no_main_league_stats',
        'name_latin': data.get('name'),
        'photo': 'https://images.fotmob.com/image_resources/playerimages/%s.png' % pid,
        'primary_team': ((data.get('primaryTeam') or {}).get('teamName')),
        'read_at_utc': NOW,
    }
    if season:
        block['season'] = {
            'competition': ml.get('leagueName'),
            'competition_id': ml.get('leagueId'),
            'season': ml.get('season'),
            'source': 'FotMob player page',
            'source_url': 'https://www.fotmob.com/players/%s/player' % pid,
            'read_at_utc': NOW,
        }
        block['season'].update(season)
        if extra:
            block['extra'] = extra
    return block


def cache_path(pid):
    return os.path.join(CACHE, 'player_%s.json' % pid)


def cache_read(pid):
    p = cache_path(pid)
    if not os.path.exists(p):
        return None
    try:
        b = json.load(open(p, encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return None
    age = time.time() - os.path.getmtime(p)
    max_age = (CACHE_MAX_AGE_DAYS * 86400) if b.get('state') == 'ok' else (MISS_MAX_AGE_HOURS * 3600)
    if age > max_age:
        return None
    return b


def cache_write(pid, block):
    os.makedirs(CACHE, exist_ok=True)
    with open(cache_path(pid), 'w', encoding='utf-8') as f:
        json.dump(block, f, ensure_ascii=False, sort_keys=True)


# ------------------------------------------------------------------ inputs
def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as f:
        return json.load(f)


def squad_players(shard):
    """[(player dict, role)] for both sides, starters first."""
    out = []
    for side in ('home', 'away'):
        s = shard.get(side) or {}
        for role, key in (('starter', 'starters'), ('bench', 'bench')):
            for p in s.get(key) or []:
                if p.get('player_id'):
                    out.append((side, role, p))
    return out


def fixture_priority(row):
    """Nearest fixture first: the next days, then the recent past, then everything else."""
    date = row.get('date') or ''
    try:
        d = datetime.date.fromisoformat(date)
    except ValueError:
        return (9, date)
    today = NOW_DT.date()
    delta = (d - today).days
    if 0 <= delta <= UPCOMING_DAYS:
        return (0, abs(delta), date)
    if -PAST_DAYS <= delta < 0:
        return (1, abs(delta), date)
    return (2, abs(delta), date)


# ------------------------------------------------------------------ shards
# Owner 2026-12-08 (parent): one slug rule for the whole repo, imported rather than copied. A second
# implementation of the same idea drifts, and a match file whose name the worker's route regex rejects is a 404 for
# a file that is committed and correct. build_match_details.slug() is what already names every file under lineups/.
sys.path.insert(0, HERE)
from build_match_details import slug as match_slug  # noqa: E402  (needs HERE on sys.path first)


# files that live in player_stats/ and are not match shards
NOT_A_SHARD = ('index.json', 'team_crosswalk.json')


def write_match_files(matches):
    """One file per match under player_stats/, because the TV must never parse the whole document.

    Owner 2026-12-08 (parent): 8.3 MB is fine on a server and wrong on a 1 GB box - parsing it into objects costs
    several times that in heap, and fetching it per match is a stall and an OOM risk on a device where neither is
    affordable. The single index stays as the audit and full-refresh path; the screen reads
    player_stats/<slug>.json for the one match it is showing, the same shape lineups/ already uses. A match file is
    the index row plus its own match_key, so the two can never describe a fixture differently.
    """
    os.makedirs(OUT_DIR, exist_ok=True)
    keep = set()
    written = total = 0
    for key, row in matches.items():
        name = match_slug(key) + '.json'
        keep.add(name)
        doc = {'schema': 'player-stats-match/1', 'match_key': key}
        doc.update(row)
        path = os.path.join(OUT_DIR, name)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, separators=(',', ':'))
        written += 1
        total += os.path.getsize(path)
    # a match file for a fixture that is no longer in the index is a row this run decided it cannot stand behind
    removed = 0
    for name in os.listdir(OUT_DIR):
        if (not name.endswith('.json') or name in keep or name in NOT_A_SHARD
                or not re.match(r'^\d{4}_\d{2}_\d{2}_', name)):
            continue
        os.remove(os.path.join(OUT_DIR, name))
        removed += 1
    if removed:
        print('removed %d match file(s) for fixtures no longer in the index' % removed)
    return written, total


# ------------------------------------------------------------------ build
def main():
    # the match files are derived from the index alone, so they can be rebuilt from a pushed index with no network
    if '--shards-only' in sys.argv:
        doc = load('player_stats/index.json')
        n, size = write_match_files(doc.get('matches') or {})
        print('wrote %d match file(s), %.1f MB total, under %s' % (n, size / 1e6, OUT_DIR))
        return 0
    centre = load('match_center.json')['matches']
    by_key = {r['match_key']: r for r in centre}
    index = load('lineups_index.json')['matches']
    names_ar = load('player_names_ar.json').get('names') or {}

    fixtures = []
    for key, entry in index.items():
        row = by_key.get(key)
        if not row:
            continue
        f = entry.get('file')
        if not f or not os.path.exists(os.path.join(ROOT, f)):
            continue
        fixtures.append((key, row, os.path.join(ROOT, f)))
    fixtures.sort(key=lambda t: fixture_priority(t[1]))

    # existing file: keep fixtures outside the rebuilt window, so a run never blanks the screen
    old = {}
    if os.path.exists(OUT):
        try:
            old = load('player_stats/index.json').get('matches') or {}
        except Exception:  # noqa: BLE001
            old = {}

    # collect the players of the fixtures we are about to (re)build, in priority order
    shards = {}
    fx_players = {}
    todo = []
    seen = set()
    id_space_skipped = 0
    buildable = []
    for key, row, path in fixtures:
        shard = json.load(open(path, encoding='utf-8'))
        # player_id is a FotMob id only for the lineups that came from FotMob's own feeds.
        # A 365scores sheet carries 365 athlete ids, and there is no crosswalk between the two
        # for players - treating one as the other would put a stranger's numbers on the screen.
        if shard.get('lineup_source') not in ('enetpulse', 'optaSdapi'):
            id_space_skipped += 1
            continue
        shards[key] = shard
        buildable.append((key, row, path))
        ids = []
        for side, role, p in squad_players(shard):
            pid = str(p['player_id'])
            ids.append(pid)
            if pid not in seen:
                seen.add(pid)
                todo.append(pid)
        fx_players[key] = ids
    cached = {}
    missing = []
    for pid in todo:
        b = cache_read(pid)
        if b is not None:
            cached[pid] = b
        else:
            missing.append(pid)

    fixtures = buildable
    # A fixture is built whole or not at all: its squad is read inside the budget, or it waits
    # for the next run. A half-read squad is a screen with holes in it, not a partial answer.
    budget = N_PLAYERS
    selected = []
    read = []
    skipped = 0
    for key, row, path in fixtures:
        need = [pid for pid in fx_players[key] if pid not in cached]
        if len(need) > budget:
            skipped += 1
            continue
        budget -= len(need)
        read.extend(need)
        selected.append(key)
    fixtures = [t for t in fixtures if t[0] in set(selected)]
    print('fixtures %d selected, %d deferred, %d skipped (365 player id space)  players %d  cached %d  to read %d (budget %d)'
          % (len(fixtures), skipped, id_space_skipped, len(todo), len(cached), len(read), N_PLAYERS))
    fetched = 0
    if read:
        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(fetch_player, pid): pid for pid in read}
            for fut in concurrent.futures.as_completed(futs):
                pid = futs[fut]
                block, err = fut.result()
                if block is None:
                    block = {'state': 'fetch_failed', 'error': err, 'read_at_utc': NOW}
                cache_write(pid, block)
                cached[pid] = block
                fetched += 1
        print('read %d players in %.1fs' % (fetched, time.time() - t0))

    # ---- assemble
    matches = {}
    counts = {'fixtures': 0, 'players': 0, 'with_season': 0, 'no_page': 0,
              'no_main_league_stats': 0, 'fetch_failed': 0, 'fields_omitted_symmetric': 0}
    for key, row, path in fixtures:
        shard = shards[key]
        match = {
            'kickoff_utc': row.get('kickoff_utc'),
            'date': row.get('date'),
            'competition_ar': row.get('competition_ar'),
            'status': row.get('status'),
            'squad_basis': 'confirmed_lineup' if shard.get('lineup_type') == 'standard' else shard.get('lineup_type'),
            'lineup_source_url': shard.get('source_url'),
            'lineup_read_at_utc': shard.get('read_at_utc'),
            'sides': {},
        }
        field_presence = {'home': set(), 'away': set()}
        for side in ('home', 'away'):
            s = shard.get(side) or {}
            players = []
            for role, grp in (('starter', 'starters'), ('bench', 'bench')):
                for p in s.get(grp) or []:
                    if not p.get('player_id'):
                        continue
                    pid = str(p['player_id'])
                    # Owner 2026-12-08: a key whose value is null is not an absent key - it is a dash on the
                    # screen. The shard carries "position": null for the players a source could not place, and
                    # copying that through put 314 null positions and 208 null photos in the file. Absent is
                    # absent: the key is dropped, and the player keeps his place in the squad.
                    entry = {k: v for k, v in {
                        'player_id': p['player_id'],
                        'role': role,
                        'shirt_number': p.get('shirt_number'),
                        'position': p.get('position'),
                        'name_latin': p.get('name_latin'),
                        'photo': p.get('photo'),
                    }.items() if v is not None}
                    ar = names_ar.get(p.get('name_latin') or '')
                    if ar and ar.get('ar'):
                        entry['name_ar'] = ar['ar']
                        entry['name_ar_source'] = ar.get('source')
                        entry['name_ar_source_url'] = ar.get('source_url')
                    b = cached.get(pid) or {'state': 'not_read'}
                    st = b.get('state')
                    if st == 'ok':
                        season = dict(b['season'])
                        entry['season'] = season
                        field_presence[side].update(k for k in season
                                                    if k not in ('competition', 'competition_id',
                                                                 'season', 'source', 'source_url',
                                                                 'read_at_utc'))
                        counts['with_season'] += 1
                    else:
                        entry['season_absent'] = st
                        if st in counts:
                            counts[st] += 1
                        else:
                            counts[st] = 1
                    if b.get('extra'):
                        entry['extra'] = b['extra']
                    players.append(entry)
                    counts['players'] += 1
            match['sides'][side] = {
                'team_id': s.get('team_id'),
                'team_name_latin': s.get('team_name_latin'),
                'formation': s.get('formation'),
                'players': players,
            }
        # symmetry: a field one side can state and the other cannot is dropped from both
        omitted = {}
        only_home = field_presence['home'] - field_presence['away']
        only_away = field_presence['away'] - field_presence['home']
        for f in sorted(only_home | only_away):
            omitted[f] = ('symmetric_drop: only the %s side can state it'
                          % ('home' if f in only_home else 'away'))
            for side in ('home', 'away'):
                for pl in match['sides'][side]['players']:
                    if 'season' in pl:
                        pl['season'].pop(f, None)
            counts['fields_omitted_symmetric'] += 1
        if omitted:
            match['omitted'] = omitted
        # nothing symmetric left to show: the fixture does not belong in the file at all,
        # rather than sitting there as a row of names with no numbers under it
        if not (field_presence['home'] & field_presence['away']):
            counts['dropped_no_symmetric_data'] = counts.get('dropped_no_symmetric_data', 0) + 1
            continue
        matches[key] = match
        counts['fixtures'] += 1

    # fixtures outside this run's window keep their last build
    window_keys = {k for k, _, _ in fixtures}
    buildable_keys = {k for k, _, _ in buildable}
    for k, v in old.items():
        # a fixture that is no longer buildable (a 365 id space, a sheet that went away) is not
        # carried forward: keeping it would serve a row this run just decided it cannot stand behind
        if k not in window_keys and k in buildable_keys:
            matches[k] = v

    # counts describe the file as written, not this run's slice of it
    counts['fixtures'] = len(matches)
    counts['players'] = sum(len(m['sides'][s]['players']) for m in matches.values()
                            for s in ('home', 'away'))
    counts['players_with_season'] = sum(1 for m in matches.values() for s in ('home', 'away')
                                        for p in m['sides'][s]['players'] if 'season' in p)
    out = {
        'schema': 'player-stats/1',
        'block': 'player_stats',
        'updated_at': NOW,
        'note': ('Per-fixture player numbers for both squads. A player\'s numbers are the ones '
                 'FotMob states for HIS primary competition and season, named in his season '
                 'block - that is his league, not necessarily this fixture\'s competition, and '
                 'the block never claims otherwise. Absent is absent: no key, no zero, no empty '
                 'string; a squad member whose page could not be read keeps his place and says '
                 'why in season_absent. Symmetry is enforced per field per fixture: a field one '
                 'side cannot state for any player is dropped from both sides and listed in '
                 'omitted with the reason. Squad basis is the confirmed lineup shard; a fixture '
                 'with no sheet is not in this file at all.'),
        'fields': {k: {'label_ar': v} for k, v in LABEL_AR.items()},
        'sources': {'FotMob player page': 'https://www.fotmob.com/players/<player_id>/ (page data mainLeague)',
                    'squad': 'lineups_index.json -> lineups/<file>.json (starters + bench, FotMob player ids)'},
        'counts': counts,
        'matches': matches,
    }
    # Owner 2026-12-08: a fixture carried forward from the previous file keeps the keys it was built with, and an
    # earlier build wrote "position": null / "photo": null where the shard held no value. A null is a dash on the
    # screen, so every player entry is normalised here, whichever build produced it.
    for _fx in matches.values():
        for _side in (_fx.get('sides') or {}).values():
            for _p in _side.get('players') or []:
                for _k in [k for k, v in _p.items() if v is None]:
                    del _p[_k]
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=False)
    print('wrote %s  %.1f MB  %s' % (OUT, os.path.getsize(OUT) / 1e6, counts))
    n, size = write_match_files(matches)
    print('wrote %d match file(s) under %s, %.1f MB total' % (n, OUT_DIR, size / 1e6))
    return 0


if __name__ == '__main__':
    sys.exit(main())
