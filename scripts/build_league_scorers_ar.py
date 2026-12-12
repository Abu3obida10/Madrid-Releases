#!/usr/bin/env python3
"""Refresh league_scorers_ar.json (Arabic scorer and assist tables) from 365scores.

Why 365scores: one GET per competition returns every athlete table with Arabic player and team
names. Verified 2026-12-06 01:00Z on competitions=78 (الدوري التركي): tables "الأهداف" (id 1) and
"صناعة" (id 3), 20 rows each, first scorer "جيفت أوربان" / "آمد سبور" / 12.

Rules:
  * a competition keeps its previous rows when the fetch fails or returns no table - the build never
    empties a competition;
  * the Arabic name comes from 365scores or the previously published spelling; any explicit
    display decision is restricted to this leaderboard and tied to its 365 athlete ID;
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
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import team_names  # noqa: E402  the decided Arabic name per team id, through the crosswalk
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, 'league_scorers_ar.json')
TEAMS_CACHE = os.path.join(ROOT, 'pipeline', 'league_scorers_ar_teams.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
INDEX = 'https://webws.365scores.com/web/competitions/?' + P
SEARCH = 'https://webws.365scores.com/web/search/?' + P + '&query=%s'
STATS = 'https://webws.365scores.com/web/stats/?' + P + '&competitions=%s'
# 791 of the 825 scorers rows on the served file had no photo, and the reason was here - the
# row carried the athlete id and never carried the image. 365's own athlete image is one GET away per id:
# /v1/Athletes/65760 answers 200 image/png. The photo is set from the entity id this fetch already reads.
ATHLETE_365 = 'https://imagecache.365scores.com/image/upload/f_png,w_96,h_96,c_limit,q_auto:eco,dpr_2/v1/Athletes/%s'
# Owner 2026-12-11 (parent): the goals table carries two stats on the same row - typeId 1 (goals) and typeId 10
# (penalties scored) - and this build read only the goals one, so every competition that reached the published file
# through this pipeline wrote `penalties: null`. Measured on the live response for c365:552 (دوري ORA) at 01:16Z:
# 20 of 20 goals rows carry typeId 10, and صلاح محسن is 5 goals / 4 penalties. The assists table carries no typeId 10,
# so the read is only made on the goals table. A row the source prints as 0 is 0: it is known, and null would say we
# do not know. Null is only for a row the source sent no penalties stat for.
PENALTY_STAT_TYPE_ID = 10
GOALS_TABLE, ASSISTS_TABLE = 'الأهداف', 'صناعة'


# Display-only decisions for this leaderboard. Keys are 365scores athlete IDs, not names or YS IDs.
# 2026-12-12: Saudi scorers and assists use إيفان توني; the same ID in AFC Elite uses ايفان توني.
# The Arabic spelling already protected in the Saudi rows is the chosen display across these tables.
SCORER_DISPLAY_AR = {'38192': 'إيفان توني'}


def apply_scorer_display_names(doc):
    """Apply only recorded spelling decisions, including to competitions carried this run."""
    changed = 0
    for comp in doc.get('competitions') or []:
        for kind in ('scorers', 'assists'):
            for row in comp.get(kind) or []:
                chosen = SCORER_DISPLAY_AR.get(str(row.get('player_365_id')))
                source_name = row.get('player_ar')
                # A source that starts sending a materially different name is not a spelling update.
                if chosen and source_name and source_name != chosen and loose(source_name) == loose(chosen):
                    row['player_ar'] = chosen
                    changed += 1
    return changed


def get(url):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def norm(s):
    return ar.fold(s, marks=ar.MARKS_WIDE, letters=ar.LETTERS_WIDE,
                   strip_after=r'\b(الدوري|دوري|كأس|بطولة|المحترفين|المحترفة|الممتاز|الممتازة)\b'
                              r'|للمحترفين|للمحترفة|للممتاز')


def loose(s):
    return ar.fold(s, marks=ar.MARKS_WIDE, letters=ar.LETTERS_WASLA)


def spelling_only(a, b):
    """Two club names that fold to the same string are one club printed two ways.

    2026-12-10: `team_ar_previous` is a change notice - it says the club on screen is not the club the
    last build published - so a spelling-only difference must not raise it. «الإتحاد» and «الاتحاد» are
    the same club, and a row that moves between those two spellings has not changed club. Measured on
    the file of 2026-12-10: 0 of 838 rows carry `team_ar_previous`, and the player->club cache holds
    exactly one pair that folds equal, out of 280 entries. So this is a guard for a build that has not
    happened yet, not a fix for a row on screen today."""
    return bool(a) and bool(b) and loose(a) == loose(b)


def note_previous_club(row, old):
    """Record the club the previous build published, when the club really changed.

    Same rule as `spelling_only`: a moved space, a hamza form or a ta marbuta is the same club, and the
    screen is not told the club changed."""
    old = old or {}
    if row.get('team_ar') and old.get('team_ar') and old['team_ar'] != row['team_ar'] \
            and not spelling_only(old['team_ar'], row['team_ar']):
        row['team_ar_previous'] = old['team_ar']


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


def _short_queries(name):
    """The search backend does not answer our full Arabic labels - "الدوري المصري الممتاز" and
    "الدوري السعودي للمحترفين" both come back with zero competitions - and it is fussy about which shorter
    phrase it does answer: "الدوري السعودي" returns nothing while the single word "السعودي" returns the
    league. So try the full label, then every shorter run of words, then the single words. The exact-name
    match below still decides which competition wins."""
    words = (name or '').split()
    out = [' '.join(words)] if words else []
    for size in range(len(words) - 1, 1, -1):
        for i in range(0, len(words) - size + 1):
            out.append(' '.join(words[i:i + size]))
    for w in sorted(set(words), key=len, reverse=True):
        out.append(w)
    seen, uniq = set(), []
    for q in out:
        if q and q not in seen:
            seen.add(q)
            uniq.append(q)
    return uniq[:6]


# The 365 id of a competition is carried under two names in league_scorers_ar.json: competition_id_365 on the four
# entries that were given an id by hand, and source_365_competition_id on the eighteen that record where the rows
# came from. Only the first was read, so fifteen entries held their id and searched by name on every run - the
# name path is what produced the "الأهلي" collision in the first place, and a path that stays open for no reason is
# the defect. Both are read here, and which one answered is printed: a fetch that returns an odd shape has to be
# traceable to the field it came from.
ID_FIELDS = ('competition_id_365', 'source_365_competition_id')


def given_id(comp):
    """(id, field) from the entry itself, or (None, None) when it carries no id under either name.

    competition_id_365 wins when both are present: it is the field the hand-verified entries use, so a disagreement
    is settled by the one a person wrote.
    """
    for field in ID_FIELDS:
        value = comp.get(field)
        if value:
            return str(value), field
    return None, None


def resolve(name, index):
    k = norm(name)
    if not k:
        return None, None
    if k in index and len(index[k]) == 1:
        return index[k][0]
    # No containment matching: "دوري البطولة الإنجليزي" (the Championship) normalises to a substring
    # of the Premier League's key and would have been served the wrong table. Exact, or the search
    # endpoint, or nothing.

    for q in _short_queries(name):
        try:
            d = get(SEARCH % urllib.parse.quote(q))
        except Exception:
            continue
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


def rows_of(table, teams, prefer=None, penalties=False):
    """A row's value is the table's own primary stat, not one fixed typeId: 365 puts goals in typeId 1 and
    assists in typeId 2, so reading typeId 1 everywhere published every assist count as null (2026-12-06).
    prefer names the expected typeId; the first stat that carries a value is the fallback.

    `penalties` asks for the second stat the goals table carries: typeId 10, penalties scored. The assists table has
    no such stat, so this is only asked for on the goals table and the field is only written there. A source that
    prints 0 gives 0 - a known zero, not a missing one.
    """
    out = []
    for r in table.get('rows') or []:
        ent = r.get('entity') or {}
        val = None
        stats = [s for s in (r.get('stats') or []) if s.get('value') is not None]
        if prefer is not None:
            for st in stats:
                if str(st.get('typeId')) == str(prefer):
                    val = st.get('value')
                    break
        if val is None and stats:
            val = stats[0].get('value')
        try:
            val = int(float(val))
        except (TypeError, ValueError):
            pass
        pen = None
        if penalties:
            for st in (r.get('stats') or []):
                if str(st.get('typeId')) == str(PENALTY_STAT_TYPE_ID):
                    try:
                        pen = int(float(st.get('value')))
                    except (TypeError, ValueError):
                        pen = None
                    break
        pname = re.sub(r'\s+', ' ', (ent.get('name') or '')).strip()
        # The decided spelling, where the row still holds the club's own id. `team_ar` above comes from the crests
        # file, which carries whatever spelling the crest source used; data/team_names.json has the decision and the
        # crosswalk turns the competitor id into the team id it is keyed by. Measured 2026-12-11: 13 scorer and
        # assist rows printed a spelling the table had decided against, because nothing in this lane read the table.
        _cid = str(ent.get('competitorId') or '')
        _team = teams.get(str(ent.get('competitorId')))
        _decided = team_names.decided_for_competitor(_cid, _team)
        row = {'rank': (r.get('position') or 0) + 1, 'player_ar': pname,
               'player_365_id': str(ent.get('id')), 'team_ar': _decided or _team,
               'photo': (ATHLETE_365 % ent['id']) if ent.get('id') else None,
               'value': val}
        if penalties:
            row['penalties'] = pen
        out.append(row)
    return out


def refill_club(row, cache):
    """A row with no club, or a club the player->club cache gave it, is re-read from the cache every
    build; a club the fetch named is left alone. Returns True when the value moved."""
    src = row.get('team_ar_source')
    if row.get('team_ar') and src != 'teams_cache':
        return False
    t = cache.get(norm(row.get('player_ar')))
    if not t or t == row.get('team_ar'):
        return False
    if row.get('team_ar') and not spelling_only(row['team_ar'], t):
        row['team_ar_previous'] = row['team_ar']
    row['team_ar'] = t
    row['team_ar_source'] = 'teams_cache'
    return True


def resolve_club(row, old, cache):
    """Which club a scorer row carries, and where it came from.

    Only the club this build's fetch named is current: it is read from this build's stats response.
    Everything else is a fallback, ordered so that a corrected fallback can still reach a row that
    already has a value:

      1. the club this build's fetch named                 -> team_ar_source '365scores'
      2. the club an earlier build's fetch named            -> 'carried_forward' (a full name from the
         source, better than the cache's short form; the fetch is only silent today)
      3. the player->club cache, asked again every build     -> 'teams_cache'
      4. whatever else the previous build carried           -> its own source, or 'carried_forward'

    2026-12-07 (parent): before this, the previous club was carried before the cache was asked, so a
    cache entry that had been corrected (a transfer, a fixed spelling) could never reach a row the
    cache had already filled: it kept the club of the build that first filled it, and nothing in the
    file said the value came from the cache rather than from 365scores."""
    if row.get('team_ar'):
        row['team_ar_source'] = '365scores'
        return
    old = old or {}
    if old.get('team_ar') and old.get('team_ar_source') == '365scores':
        row['team_ar'] = old['team_ar']
        row['team_ar_source'] = 'carried_forward'
        return
    if refill_club(row, cache):
        note_previous_club(row, old)
        return
    if old.get('team_ar'):
        row['team_ar'] = old['team_ar']
        row['team_ar_source'] = old.get('team_ar_source') or 'carried_forward'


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
    refreshed_names = set()
    for comp in doc['competitions']:
        name = comp.get('competition_ar')
        if only and name not in only:
            continue
        # 2026-12-08: four competitions are spelled differently by 365 (السوداني, الكرواتي - الدرجة الأولى,
        # الدنماركي الممتاز), so a name search would carry them empty forever. When the entry carries an id, the id
        # wins and no search runs. 2026-12-10: "carries an id" now means either field - see given_id above.
        given, id_field = given_id(comp)
        if given:
            cid, cname = given, comp.get('competition_ar')
            print('  id   %s: %s from %s' % (name, given, id_field))
        else:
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
        sc = rows_of(goals, teams, prefer=1, penalties=True) if goals else []
        asst = rows_of(assists, teams, prefer=2) if assists else []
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
                # 2026-12-06 (parent): a spelling difference that is only hamza, tashkeel or an alef form
                # keeps OUR name - "إيفان توني" must not become 365's "ايفان توني" on screen. Any other
                # difference is a different name, and 365's wins.
                if old.get('player_ar') and row.get('player_ar') and old['player_ar'] != row['player_ar'] \
                        and loose(old['player_ar']) == loose(row['player_ar']):
                    row['player_ar'] = old['player_ar']
        filled = 0
        for row in sc + asst:
            old = prev_by_id.get(str(row.get('player_365_id'))) or prev_rows.get(norm(row.get('player_ar')))
            note_previous_club(row, old)
            resolve_club(row, old, teams_cache)
            if row.get('team_ar_source') == 'teams_cache':
                filled += 1
        comp.update({'competition_ar_365': cname, 'source_365_competition_id': str(cid),
                     'source': '365scores', 'fetched_at': stamp(), 'scorers': sc, 'assists': asst,
                     'has_team_column': any(r.get('team_ar') for r in sc + asst),
                     'rows_without_team': sum(1 for r in sc + asst if not r.get('team_ar'))})
        # A competition whose source sent no penalties stat at all says so once, on the record, with the reason -
        # not on every row. A row the source printed as 0 is 0 and never reaches this branch.
        if sc and not any(r.get('penalties') is not None for r in sc):
            comp['penalties_absent'] = ('365 answered the goals table for %s with no typeId %d on any of its %d rows, '
                                        'so this list carries no penalties rather than a zero it was not given'
                                        % (cid, PENALTY_STAT_TYPE_ID, len(sc)))
        else:
            comp.pop('penalties_absent', None)
        if filled:
            print('  %s: %d clubs filled from the team cache' % (name, filled))
        stats['refreshed'] += 1
        refreshed_names.add(name)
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
                refill_club(row, teams_cache)
                # team_ar_source names the lane that supplied the club IN THIS BUILD. A competition
                # this build carried had no lane today, so its clubs are carried_forward - even when
                # an earlier build read them from 365scores. Without that, a stale club would keep a
                # label claiming this build had confirmed it.
                if row.get('team_ar') and comp.get('competition_ar') not in refreshed_names:
                    row['team_ar_source'] = 'carried_forward'
        comp['has_team_column'] = any(r.get('team_ar') for k in ('scorers', 'assists') for r in (comp.get(k) or []))
        comp['rows_without_team'] = sum(1 for k in ('scorers', 'assists') for r in (comp.get(k) or []) if not r.get('team_ar'))
    doc['rows_without_team'] = sum(1 for c in doc['competitions'] for k in ('scorers', 'assists')
                                  for r in (c.get(k) or []) if not r.get('team_ar'))
    doc['team_rule'] = ('a row without a club keeps its place with team_ar null; the column is never removed. '
                        'A missing club is filled from pipeline/league_scorers_ar_teams.json (player name -> Arabic club). '
                        'team_ar_source says where the club came from: 365scores (this build\'s fetch), teams_cache '
                        '(the player->club cache, asked again every build), carried_forward (an earlier build\'s value). '
                        'A row with no team_ar_source was built before the field existed.')
    print('rows_without_team=%d' % doc['rows_without_team'])
    print('scorer display spelling corrections=%d' % apply_scorer_display_names(doc))
    if write:
        doc['updated_at'] = stamp()
        doc['note'] = {'source': '365scores athlete tables (web/stats), with recorded display spelling decisions by athlete ID',
                       'rule': 'a competition keeps its previous rows when the fetch fails or has no goals table; nothing is emptied',
                       'team_rule': 'a row without a club stays in the table with team_ar null; the column is never dropped. '
                                    'team_ar_source names the lane: 365scores, teams_cache or carried_forward'}
        tmp = FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, FILE)
        print('written', FILE)
    return 0


if __name__ == '__main__':
    sys.exit(main())
