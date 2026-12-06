#!/usr/bin/env python3
"""Refresh league_scorers_ar.json (Arabic scorer and assist tables) from 365scores.

Why 365scores: one GET per competition returns every athlete table with Arabic player and team
names. Verified 2026-12-06 01:00Z on competitions=78 (الدوري التركي): tables "الأهداف" (id 1) and
"صناعة" (id 3), 20 rows each, first scorer "جيفت أوربان" / "آمد سبور" / 12.

Rules:
  * a competition keeps its previous rows when the fetch fails or returns no table - the build never
    empties a competition;
  * the Arabic name is copied from 365scores verbatim; nothing is transliterated;
  * the build refuses to write a file that would carry fewer non-null source values (player, id, rank,
    value, club) than the one it replaces; the carried ys_player_id enrichment is reported, not guarded
  * one GET per competition, one second apart, honest UA.

Usage: build_league_scorers_ar.py [--write] [--only NAME ...]
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, 'league_scorers_ar.json')
TEAMS_CACHE = os.path.join(ROOT, 'pipeline', 'league_scorers_ar_teams.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
INDEX = 'https://webws.365scores.com/web/competitions/?' + P
SEARCH = 'https://webws.365scores.com/web/search/?' + P + '&query=%s'
STATS = 'https://webws.365scores.com/web/stats/?' + P + '&competitions=%s'
GOALS_TABLE, ASSISTS_TABLE = 'الأهداف', 'صناعة'


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def norm(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    s = re.sub(r'\b(الدوري|دوري|كأس|بطولة|المحترفين|المحترفة|الممتاز|الممتازة)\b', ' ', s)
    return re.sub(r'[^\w]+', '', s.lower())


def load_teams():
    """Player -> Arabic club, by normalised name. The 365scores stats feed names a club for most rows but leaves
    cup rows without a competitor; this cache (built from the ysscores player pages) fills those. A row that stays
    without a club keeps its place in the table with team_ar null - the column is never removed."""
    try:
        with open(TEAMS_CACHE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def resolve(name, index):
    k = norm(name)
    if k and k in index and len(index[k]) == 1:
        return index[k][0]
    # No containment matching: "دوري البطولة الإنجليزي" (the Championship) normalises to a substring
    # of the Premier League's key and would have been served the wrong table. Exact, or the search
    # endpoint, or nothing.

    try:
        d = get(SEARCH % urllib.parse.quote(name))
        for c in d.get('competitions') or []:
            # 2026-12-06: only football. The search answers with every sport, and the same Arabic name is
            # also a volleyball league (الدوري المصري id 8935) and a basketball cup (كأس إيطاليا id 24) - a
            # match there would fill a football table with another sport's rows. Adding &sports=1 to the
            # query filters those, but it also makes كأس ملك إسبانيا (id 13, the right competition) vanish
            # from the answer entirely, so the filter is applied to what comes back instead.
            if str(c.get('sportId')) != '1':
                continue
            if norm(c.get('name')) == k and c.get('id'):
                return c.get('id'), c.get('name')
    except Exception:
        pass
    return None, None


def _tables_from(a):
    """athletesStats arrives as an object on some competitions and as a list on others."""
    if isinstance(a, dict):
        return a.get('tables') or []
    if isinstance(a, list):
        for x in a:
            if isinstance(x, dict) and x.get('tables'):
                return x['tables']
    return []


def athlete_tables(d):
    """365scores sends stats as an object or a one-element list depending on the competition;
    both shapes carry athletesStats.tables."""
    st = d.get('stats')
    for cand in ([st] if isinstance(st, dict) else (st or [])):
        if isinstance(cand, dict):
            tabs = _tables_from(cand.get('athletesStats'))
            if tabs:
                return tabs
    return []


def rows_of(table, teams):
    out = []
    for r in table.get('rows') or []:
        ent = r.get('entity') or {}
        val = None
        for st in r.get('stats') or []:
            if str(st.get('typeId')) == '1':
                val = st.get('value')
                break
        try:
            val = int(float(val))
        except (TypeError, ValueError):
            pass
        pname = re.sub(r'\s+', ' ', (ent.get('name') or '')).strip()
        out.append({'rank': (r.get('position') or 0) + 1, 'player_ar': pname,
                    'player_365_id': str(ent.get('id')), 'team_ar': teams.get(str(ent.get('competitorId'))),
                    'value': val})
    return out


def main():
    write = '--write' in sys.argv
    only = sys.argv[sys.argv.index('--only') + 1:] if '--only' in sys.argv else []
    doc = json.load(open(FILE, encoding='utf-8'))
    idx = {}
    for c in get(INDEX).get('competitions') or []:
        if c.get('hasStats') or c.get('hasStandings'):
            idx.setdefault(norm(c.get('name')), []).append((c.get('id'), c.get('name')))
    teams_cache = load_teams()
    stats = {'refreshed': 0, 'carried': 0, 'scorer_rows': 0, 'assist_rows': 0}
    for comp in doc['competitions']:
        name = comp.get('competition_ar')
        if only and name not in only:
            continue
        cid, cname = resolve(name, idx)
        if not cid:
            stats['carried'] += 1
            print('  no 365 competition for %s - carried as it is' % name)
            continue
        try:
            d = get(STATS % cid)
            time.sleep(1)
        except Exception as e:
            stats['carried'] += 1
            print('  stats GET failed for %s: %s - carried' % (name, e))
            continue
        teams = {str(c.get('id')): c.get('name') for c in d.get('competitors') or []}
        tables = athlete_tables(d)
        goals = next((t for t in tables if t.get('name') == GOALS_TABLE), None)
        assists = next((t for t in tables if t.get('name') == ASSISTS_TABLE), None)
        sc = rows_of(goals, teams) if goals else []
        asst = rows_of(assists, teams) if assists else []
        if not sc:
            stats['carried'] += 1
            print('  %s: no goals table - carried' % name)
            continue
        # carry the ids the previous build had for the same player, so a refresh never thins the row.
        # 2026-12-06: match on player_365_id first - 365scores rewrites Arabic names between fetches, and
        # a name-only carry dropped the ys id on exactly the rows it was meant to keep (الدوري الفرنسي
        # lost 7 and regained 5, a net -2 that made the regression guard refuse the whole file). The name
        # stays as the fallback for a row whose previous build had no 365 id.
        prev_list = (comp.get('scorers') or []) + (comp.get('assists') or [])
        prev_by_id = {str(r.get('player_365_id')): r for r in prev_list if r.get('player_365_id')}
        prev_rows = {norm(r.get('player_ar')): r for r in prev_list}
        for row in sc + asst:
            old = prev_by_id.get(str(row.get('player_365_id'))) or prev_rows.get(norm(row.get('player_ar')))
            if old:
                if old.get('ys_player_id') and not row.get('ys_player_id'):
                    row['ys_player_id'] = old['ys_player_id']
                if old.get('team_ar') and not row.get('team_ar'):
                    row['team_ar'] = old['team_ar']
        filled = 0
        for row in sc + asst:
            if not row.get('team_ar'):
                t = teams_cache.get(norm(row.get('player_ar')))
                if t:
                    row['team_ar'] = t
                    filled += 1
        comp.update({'competition_ar_365': cname, 'source_365_competition_id': str(cid),
                     'source': '365scores', 'fetched_at': stamp(), 'scorers': sc, 'assists': asst,
                     'has_team_column': any(r.get('team_ar') for r in sc + asst),
                     'rows_without_team': sum(1 for r in sc + asst if not r.get('team_ar'))})
        if filled:
            print('  %s: %d clubs filled from the team cache' % (name, filled))
        stats['refreshed'] += 1
        stats['scorer_rows'] += len(sc)
        stats['assist_rows'] += len(asst)
        print('  %-34s id=%-6s scorers=%d assists=%d first=%s (%s)' % (name[:34], cid, len(sc), len(asst), (sc[0]['player_ar'] or '')[:20], sc[0]['value']))

    # The regression guard counts the values 365scores itself supplies. ys_player_id is enrichment carried
    # from earlier builds: it is null for any player who has just entered the table, so it falls on its own
    # whenever a top-20 turns over. Counting it made the guard refuse a file whose only change was three
    # players leaving the Ligue 1 assists table and three entering (2026-12-06 20:35Z, net -2). Its coverage
    # is printed instead, so a real loss of enrichment still shows up in the log.
    GUARD_FIELDS = ('rank', 'player_ar', 'player_365_id', 'value', 'team_ar')

    def nonnull(o, key=None):
        if isinstance(o, dict):
            return sum(nonnull(v, k) for k, v in o.items())
        if isinstance(o, list):
            return sum(nonnull(v, key) for v in o)
        if key is not None and key not in GUARD_FIELDS:
            return 0
        return 0 if o is None else 1

    def ys_ids(d):
        return sum(1 for c in d.get('competitions') or [] for k in ('scorers', 'assists')
                   for r in (c.get(k) or []) if r.get('ys_player_id'))

    prev_doc = json.load(open(FILE, encoding='utf-8'))
    before = nonnull(prev_doc)
    after = nonnull(doc)
    print('refreshed=%(refreshed)d carried=%(carried)d scorers=%(scorer_rows)d assists=%(assist_rows)d' % stats)
    print('non-null source values: %d -> %d (%+d)' % (before, after, after - before))
    print('ys ids (carried enrichment, not guarded): %d -> %d (%+d)' % (ys_ids(prev_doc), ys_ids(doc), ys_ids(doc) - ys_ids(prev_doc)))
    if after < before:
        print('REFUSING to write: this build would thin the file')
        return 1
    # fill clubs for every competition, including the ones carried this run
    for comp in doc['competitions']:
        for k in ('scorers', 'assists'):
            for row in comp.get(k) or []:
                if not row.get('team_ar'):
                    t = teams_cache.get(norm(row.get('player_ar')))
                    if t:
                        row['team_ar'] = t
        comp['has_team_column'] = any(r.get('team_ar') for k in ('scorers', 'assists') for r in (comp.get(k) or []))
        comp['rows_without_team'] = sum(1 for k in ('scorers', 'assists') for r in (comp.get(k) or []) if not r.get('team_ar'))
    doc['rows_without_team'] = sum(1 for c in doc['competitions'] for k in ('scorers', 'assists')
                                  for r in (c.get(k) or []) if not r.get('team_ar'))
    doc['team_rule'] = ('a row without a club keeps its place with team_ar null; the column is never removed. '
                        'A missing club is filled from pipeline/league_scorers_ar_teams.json (player name -> Arabic club)')
    print('rows_without_team=%d' % doc['rows_without_team'])
    if write:
        doc['updated_at'] = stamp()
        doc['note'] = {'source': '365scores athlete tables (web/stats), Arabic names exactly as 365scores writes them',
                       'rule': 'a competition keeps its previous rows when the fetch fails or has no goals table; nothing is emptied',
                       'team_rule': 'a row without a club stays in the table with team_ar null; the column is never dropped'}
        tmp = FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, FILE)
        print('written', FILE)
    return 0


if __name__ == '__main__':
    sys.exit(main())
