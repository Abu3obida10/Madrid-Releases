#!/usr/bin/env python3
"""league_scorers_eg.json: top scorers and assists for competitions FotMob's static stats files do not cover
(Egypt Cup, Egyptian League Cup, Egyptian Super Cup, King's Cup (Saudi), AFCON qualification, Asian Cup, friendlies),
read from the public ysscores championship '-goals' page (static HTML, Arabic names as the site prints them).

This lane never touches league_scorers.json (its own publisher owns it). Same row shape as league_scorers.json
(rank, player_ar, value, penalties, team ids) so the app can read either file.

Column meaning on the ysscores table (checked against Egyptian Premier League: Salah Mohsen 5 goals / 4 penalties
on both ysscores and FotMob): first number = goals, second = penalty goals, third = penalties missed. Assists tab = one number.

Politeness: honest UA, ONE GET per page, 62 s apart, stop on 403/429. Team of each player comes from the player page
(first club link), cached in pipeline/league_scorers_eg_teams.json so each player costs one GET ever. National-team
competitions get no team (the site prints no team for the table row and the player page lists the club, not the country).
Nothing is guessed: no table = status no_source; a table whose newest played match is older than 120 days is
status previous_season (rows kept for reference, the app should hide it).
Usage: build_league_scorers_eg.py [--write] [--pace 62] [--budget 2700]
"""
import argparse, datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'league_scorers_eg.json')
CACHE = os.path.join(ROOT, 'pipeline', 'league_scorers_eg_teams.json')
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
NATIONAL = {10608, 290}
# fotmob_league_id (the id the app already uses) -> (ysscores championship id + slug, Arabic name, English name)
COMPS = [
    (9941, '58881/Egypt-Cup', 'كأس مصر', 'Egypt Cup'),
    (10270, '560100/Egyptian-League-Cup', 'كأس الرابطة المصرية', 'League Cup Egypt'),
    (10314, '34290/Egyptian-Super-Cup', 'كأس السوبر المصري', 'Super Cup Egypt'),
    (9942, '9609/Kings-Cup', 'كأس خادم الحرمين الشريفين', "King's Cup Saudi"),
    (10608, '61351/Africa-Cup-of-Nations-Qualification', 'تصفيات كأس الأمم الأفريقية', 'AFCON Qualification'),
    (290, '51893/AFC-Asian-Cup', 'كأس آسيا', 'Asian Cup'),
    (114, '54947/Friendlies', 'المباريات الودية', 'Friendlies'),
]


class Stop(Exception):
    pass


def get(u, last=[0.0], pace=62.0):
    wait = pace - (time.time() - last[0])
    if last[0] and wait > 0:
        time.sleep(wait)
    last[0] = time.time()
    u = urllib.parse.quote(u, safe=":/?#[]@!$&'()*+,;=%")
    try:
        return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=25).read().decode('utf8')
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Stop('%s %s' % (e.code, u))
        return None
    except (urllib.error.URLError, OSError):
        return None


def parse_table(t):
    """-> (scorers, assists): rows {rank, name, ys_player_id, photo, nums}. Scorer rows carry 2-3 numbers, assist rows 1."""
    scorers, assists = [], []
    for blk in re.split(r'<div class="rank-row">', t)[1:]:
        m = re.search(r'rank-col number">(\d+)<', blk)
        n = re.search(r'<a title="([^"]*)" href="https://www\.ysscores\.com/ar/player/(\d+)/', blk)
        if not (m and n) or 'rank-group matches' not in blk:
            continue
        nums = [int(x) for x in re.findall(r'<div class="rank-col[^"]*"[^>]*>(\d+)</div>', blk.split('rank-group matches')[1])]
        ph = re.search(r'<img src="([^"]*)"', blk)
        row = {'rank': int(m.group(1)), 'name': html.unescape(n.group(1)), 'ys_player_id': int(n.group(2)),
               'photo': ph.group(1) if ph else None, 'nums': nums}
        (scorers if len(nums) >= 2 else assists).append(row)
    return scorers, assists


def newest_played(t, today):
    ds = []
    for d, mo, y in re.findall(r'(\d\d)-(\d\d)-(20\d\d)', re.sub(r'<[^>]+>', ' ', t)):
        try:
            x = dt.date(int(y), int(mo), int(d))
        except ValueError:
            continue
        if x <= today:
            ds.append(x)
    return max(ds) if ds else None


def team_of(pid, cache, crests, fetch):
    k = str(pid)
    if k in cache:
        return cache[k]
    h = fetch('https://www.ysscores.com/ar/player/%s/x' % pid)
    if h is None:
        return None
    m = re.search(r'ysscores\.com/ar/team/(\d+)/', h)
    cache[k] = {'ys_team_id': int(m.group(1)) if m else None}
    return cache[k]


def build(now, fetch, cache, crests, budget_end=None):
    today = now.date()
    rows = []
    for lid, slug, name_ar, name_en in COMPS:
        row = {'competition_ar': name_ar, 'competition_en': name_en, 'fotmob_league_id': lid, 'slug': None,
               'scorers': [], 'assists': [], 'status': 'no_source', 'source': None, 'updated': None}
        url = 'https://www.ysscores.com/ar/championship/%s-goals' % slug
        h = fetch(url)
        if h is None:
            row['refresh_note'] = 'page not reachable at %s' % now.strftime('%Y-%m-%dT%H:%M:%SZ')
            rows.append(row)
            continue
        sc, asst = parse_table(h)
        newest = newest_played(h, today)
        row['source'] = url
        row['newest_played_match'] = newest.isoformat() if newest else None
        row['updated'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        if not sc:
            row['refresh_note'] = 'the source prints no scorers table for this competition'
            rows.append(row)
            continue
        for key, src in (('scorers', sc[:15]), ('assists', asst[:15])):
            for r in src:
                o = {'rank': r['rank'], 'player_ar': r['name'], 'ys_player_id': r['ys_player_id'], 'photo': r['photo'],
                     'ys_team_id': None, 'team_ar': None, 'value': r['nums'][0]}
                if key == 'scorers':
                    o['penalties'] = r['nums'][1]
                    o['penalties_missed'] = r['nums'][2] if len(r['nums']) > 2 else None
                row[key].append(o)
        row['status'] = 'ok' if row['scorers'] and row['assists'] else 'partial'
        if newest is None or (today - newest).days > 120:
            row['status'] = 'previous_season'
            row['refresh_note'] = 'newest played match is %s: this is last season, hide until a new edition starts' % newest
        rows.append(row)
    # team per player (one GET each, cached), clubs only; scorers first, then assists
    for row in rows:
        if row['fotmob_league_id'] in NATIONAL or row['status'] not in ('ok', 'partial'):
            continue
        for key in ('scorers', 'assists'):
            for o in row[key]:
                t = cache.get(str(o['ys_player_id']))
                if t is None and (budget_end is None or time.time() < budget_end):
                    t = team_of(o['ys_player_id'], cache, crests, fetch)
                if t and t.get('ys_team_id'):
                    o['ys_team_id'] = t['ys_team_id']
                    o['team_ar'] = crests.get(t['ys_team_id'])
    return rows


def main(argv=None, fetch=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--pace', type=float, default=62)
    ap.add_argument('--budget', type=float, default=2700)
    a = ap.parse_args(argv)
    now = dt.datetime.now(dt.timezone.utc)
    crests = {}
    for t in json.load(open(os.path.join(ROOT, 'team_crests.json')))['teams']:
        if t.get('ys_team_id') and t.get('name_ar'):
            crests[int(t['ys_team_id'])] = t['name_ar']
    try:
        cache = json.load(open(CACHE))
    except Exception:
        cache = {}
    try:
        prev = json.load(open(OUT))
    except Exception:
        prev = {}
    f = fetch or (lambda u: get(u, pace=a.pace))
    stopped = None
    try:
        rows = build(now, f, cache, crests, time.time() + a.budget)
    except Stop as e:
        stopped = str(e)
        rows = prev.get('competitions') or []
    # a competition that could not be reached keeps its previous row
    old = {c['fotmob_league_id']: c for c in prev.get('competitions') or []}
    rows = [(old[r['fotmob_league_id']] if r.get('refresh_note', '').startswith('page not reachable') and r['fotmob_league_id'] in old else r) for r in rows]
    doc = {'schema': 1, 'updated': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'note': ('Top scorers and assists for the competitions league_scorers.json has no FotMob source for, from the public ysscores '
                    'championship goals page. Names are Arabic as the site prints them. value=goals, penalties=penalty goals, '
                    'penalties_missed=penalties missed. team_ar from the player page club joined to team_crests.json on ys_team_id '
                    '(null when unknown; national-team competitions carry no team). status: ok | partial | no_source | previous_season '
                    '(hide). Nothing guessed.'),
           'competitions': rows}
    print(json.dumps([(r['competition_en'], r['status'], len(r['scorers']), len(r['assists']),
                       sum(1 for o in r['scorers'] if o['team_ar'])) for r in rows], ensure_ascii=False), 'stopped=%s' % stopped)
    if a.write:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        json.dump(cache, open(CACHE, 'w'), ensure_ascii=False, indent=1, sort_keys=True)
        json.dump(doc, open(OUT, 'w'), ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
