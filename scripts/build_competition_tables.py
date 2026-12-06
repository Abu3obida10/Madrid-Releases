#!/usr/bin/env python3
"""competition_standings.json + competition_scorers.json.

Two root files the app can read per competition, keyed by the competition string the
feed itself uses (match_channels[].competition), so a screen never has to know a league id:

  competition_standings.json  - one table per group for group competitions, one table for
                                league formats, or an explicit no_table/unreachable entry
                                with the reason. Source: 365scores web/standings, one GET
                                per competition, Arabic team names copied verbatim.
  competition_scorers.json    - top scorers and assists per competition, Arabic names
                                wherever a source prints them, with the FotMob list kept
                                beside them as a cross-check.

Rules this builder keeps (parent, 2026-12-06):
  * every 365 competition id is verified against the name 365 returns for it before a
    single row is used. A containment match is not enough: "الدوري السعودي" matched
    "دوري الدرجة الأولى السعودي" once and published the second division as the Pro League
    (match_table.json table 536). The LINK table below carries the name each id must
    answer with, and a mismatch publishes nothing but the reason.
  * no row is dropped for a missing display field. A row without a crest keeps the row
    with crest null.
  * group rows are grouped, never flattened: only rows carrying a groupNum belong to a
    group table; the qualifier rows 365 keeps in the same stage are counted in
    excluded_rows with the reason, not published as group members.
  * a competition the source has no table for is published as no_table with the reason,
    so the app can show an empty state that names the competition instead of nothing.
  * nothing is invented: every row is a row 365 returned, every name is the name it
    printed, and every file carries the URL it came from and the time it was fetched.

Usage: build_competition_tables.py [--write] [--only NAME ...]   (default: report only)
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_match_table import norm  # same normaliser the table lane uses

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
STANDINGS = 'https://webws.365scores.com/web/standings/?' + P + '&competitions=%s'
STATS = 'https://webws.365scores.com/web/stats/?' + P + '&competitions=%s'

OUT_STANDINGS = os.path.join(ROOT, 'competition_standings.json')
LOG = os.path.join(ROOT, 'pipeline', 'competition_tables_log.json')
OUT_SCORERS = os.path.join(ROOT, 'competition_scorers.json')

# feed competition string -> (365 competition id, the name 365 must answer with, why this id)
LINK = [
    ('الدوري الإنجليزي', '7', 'الدوري الإنجليزي', 'verified 2026-12-06: 20 rows, أرسنال first'),
    ('الدوري الإسباني', '11', 'الدوري الإسباني', 'verified: 20 rows, برشلونة first'),
    ('الدوري الإيطالي', '17', 'الدوري الإيطالي', 'verified: 20 rows'),
    ('الدوري الألماني', '25', 'الدوري الألماني', 'verified: 18 rows'),
    ('الدوري الفرنسي', '35', 'الدوري الفرنسي', 'verified: 18 rows'),
    ('الدوري المصري', '552', 'الدوري المصري', 'verified: 20 rows, بيراميدز first'),
    ('الدوري السعودي', '649', 'الدوري السعودي', 'verified 2026-12-06: 18 rows, الهلال 36 - NOT 5502, which is the First Division'),
    ('دوري روشن السعودي', '649', 'الدوري السعودي', 'same competition, the other spelling the feed uses'),
    ('دوري أبطال أوروبا', '572', 'دوري أبطال اوروبا', 'verified: 36 rows, league phase'),
    ('الدوري الأوروبي', '573', 'الدوري الأوروبي', 'verified: 36 rows, league phase'),
    ('دوري المؤتمر الأوروبي', '7685', 'دوري المؤتمر الأوروبي', 'verified: 36 rows, one league-phase table'),
    ('دوري أبطال أفريقيا', '624', 'دوري أبطال أفريقيا', 'verified: 4 groups x 4'),
    ('دوري أبطال إفريقيا', '624', 'دوري أبطال أفريقيا', 'same competition, the other spelling the feed uses'),
    ('كأس الكونفدرالية', '627', 'الكونفدرالية الافريقية', 'verified: 4 groups x 4 (365 spells it without كأس)'),
    ('كأس الكونفيدرالية', '627', 'الكونفدرالية الافريقية', 'same competition, the other spelling the feed uses'),
    ('CAF Confederation Cup', '627', 'الكونفدرالية الافريقية', 'same competition, the Latin spelling the feed uses'),
    ('دوري أبطال آسيا للنخبة', '623', 'دوري أبطال آسيا للنخبة', 'verified: 2 zones x 16'),
    ('دوري أبطال آسيا 2', '568', 'دوري أبطال آسيا 2', 'verified: 8 groups x 4'),
    ('كأس الرابطة المصرية', '7808', 'كأس الرابطة المصرية', 'verified: 4 groups x 5'),
    ('كأس العالم', '5930', 'كأس العالم', 'verified: 12 groups x 4'),
    ('كأس آسيا', '6196', 'كأس آسيا', 'verified: 6 groups x 4'),
    ('كأس العالم تحت 17 سنة', '5582', 'كأس العالم تحت 17', 'verified 2026-12-06'),
    ('كأس العالم تحت 17', '5582', 'كأس العالم تحت 17', 'same competition, the other spelling the feed uses'),
    ('الدوري الهولندي', '57', 'الدوري الهولندي', 'verified: 18 rows'),
    ('الدوري البرتغالي', '73', 'الدوري البرتغالي', 'verified: 18 rows'),
    ('الدوري التركي', '78', 'الدوري التركي', 'verified: 18 rows'),
    ('الدوري اليوناني', '84', 'الدوري اليوناني الممتاز', 'verified: 14 rows'),
    ('الدوري الإسكتلندي الممتاز', '61', 'الدوري الأسكتلندي الممتاز', 'verified: 12 rows'),
    ('الدوري النمساوي', '111', 'الدوري النمساوي الممتاز', 'verified: 12 rows'),
    ('الدوري النرويجي الممتاز', '131', 'الدوري النرويجي الممتاز', 'verified: 16 rows'),
    ('الدوري السويسري', '95', 'الدوري السويسري - الدرجة الممتازة', 'verified 2026-12-06 via search'),
    ('الدوري الأرجنتيني', '5078', 'الدوري الأرجنتيني', 'verified: 4 stage groups'),
    ('الدوري الأمريكي لكرة القدم', '104', 'الدوري الأمريكي الممتاز', 'verified: شرق/غرب 15+15'),
    ('الرابطة التونسية المحترفة', '554', 'الرابطة التونسية المحترفة الأولى', 'verified: 16 rows'),
    ('البطولة المغربية الاحترافية إنوي', '557', 'الدوري المغربي', 'verified: 16 rows'),
    ('الدوري الكويتي', '5473', 'الدوري الكويتي', 'verified: 12 rows'),
    ('الدوري العراقي', '6822', 'الدوري العراقي', 'verified: 20 rows'),
    ('الدوري القطري', '8435', 'الدوري القطري', 'verified: 10 rows'),
    ('الدوري البرازيلي', '113', 'الدوري البرازيلي الدرجة الأولى', 'verified 2026-12-06 via search'),
    ('دوري الدرجة الأولى الإنجليزي', '1', 'تشامبيونشيب', 'verified: 24 rows'),
    ('تشامبيونز شيب', '1', 'تشامبيونشيب', 'same competition, the spelling his favourites list uses'),
    ('دوري الدرجة الأولى السعودي', '5502', 'دوري الدرجة الأولى السعودي', 'verified: 18 rows, the second tier'),
    ('تصفيات أمم أوروبا', '6071', 'تصفيات أمم أوروبا', 'verified 2026-12-06 via search'),
    ('كأس السوبر المصري', '5595', 'كأس السوبر المصري', 'verified 2026-12-06 via search'),
    # cups 365 carries no table for: published as no_table with the reason, never guessed
    ('كأس مصر', '553', 'كأس مصر', 'knockout'),
    ('كأس ملك إسبانيا', '13', 'كأس ملك إسبانيا', 'knockout'),
    ('كأس إيطاليا', '20', 'كأس إيطاليا', 'knockout'),
    ('كأس السوبر الإسباني', '15', 'كأس السوبر الإسباني', 'knockout'),
    ('كأس خادم الحرمين الشريفين', '5501', 'كأس الملك', 'knockout; 365 names it كأس الملك'),
    ('كأس السوبر السعودي', '6164', 'كأس السوبر السعودي', 'knockout'),
]

# competitions with no 365 competition we could verify: published as unreachable, not guessed
UNREACHABLE = {
    'كأس ألمانيا': '365 has no men\'s DFB-Pokal competition with standings (only the women\'s cup)',
    'كأس الاتحاد الإنجليزي': '365 carries no standings table for the FA Cup (only the women\'s and preliminary rounds)',
    'كأس الرابطة الإنجليزية': 'no 365 competition found by that name',
    'كأس السوبر الأوروبي': 'no 365 competition found by that name',
    'كأس السوبر الإيطالي': 'no 365 competition found by that name',
    'كأس السوبر الألماني': 'no 365 competition found by that name',
    'كأس السوبر الإنجليزي': 'no 365 competition found by that name',
    'كأس السوبر التركي': 'no 365 competition found by that name',
    'كأس الأمم الأوروبية': 'no 365 competition found by that name',
    'كأس السوبر الأفريقي': 'no 365 competition found by that name',
    'كأس الأرجنتين': 'no 365 competition found by that name',
    'كأس البرازيل': '365 has the competition but publishes no standings for it',
    'دوري جنوب إفريقيا الممتاز': 'no 365 competition found by that name',
    'دوري الدرجة الثانية المصري': 'no 365 competition found by that name',
    'الدوري الإماراتي': 'no 365 competition found by that name',
    'الدوري البحريني': 'no 365 competition found by that name',
    'الرابطة الجزائرية المحترفة لكرة القدم': 'no 365 competition found by that name',
}

# scorers file competition names -> the feed's competition string
SCORERS_ALIAS = {
    'الدوري الإنجليزي الممتاز': 'الدوري الإنجليزي',
    'الدوري المصري الممتاز': 'الدوري المصري',
    'الدوري السعودي للمحترفين': 'الدوري السعودي',
    'كأس الكونفدرالية الأفريقية': 'كأس الكونفدرالية',
    'دوري البطولة الإنجليزي': 'دوري الدرجة الأولى الإنجليزي',
    'كأس السوبر الأفريقي': 'كأس السوبر الأفريقي',
}


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar',
                                                       'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode('utf-8', 'replace'))
        except Exception as e:
            last = e
            time.sleep(2 + 2 * i)
    raise last


def num(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def load(name):
    p = os.path.join(ROOT, name)
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def crest_map():
    """name -> crest, from what the published table file already carries. Display only."""
    m = {}
    try:
        for t in load('match_table.json').get('tables') or []:
            for r in t.get('rows') or []:
                if r.get('crest') and r.get('name_ar'):
                    m.setdefault(norm(r['name_ar']), r['crest'])
    except Exception:
        pass
    return m


def row_of(r, crests):
    c = r.get('competitor') or {}
    name = c.get('name')
    return {
        'rank': r.get('position'),
        'name_ar': name,
        'played': num(r.get('gamePlayed')),
        'won': num(r.get('gamesWon')),
        'drawn': num(r.get('gamesEven')),
        'lost': num(r.get('gamesLost')),
        'goals_for': num(r.get('for')),
        'goals_against': num(r.get('against')),
        'points': num(r.get('points')),
        'crest': crests.get(norm(name)) if name else None,
        'status': 'single_source',
    }


def tables_of(d, crests):
    """(tables, status, reason, excluded_rows) from one 365 standings response."""
    stages = d.get('standings') or []
    if not stages:
        return [], 'no_table', '365 returns no standings for this competition', 0
    stage = next((s for s in stages if s.get('isCurrentStage')), stages[-1])
    rows = stage.get('rows') or []
    groups = stage.get('groups') or []
    ing = [r for r in rows if r.get('groupNum') is not None]
    if not rows:
        return [], 'no_table', 'the standings response carries no rows', 0
    if groups and ing:
        tables = []
        for g in groups:
            n = g.get('num')
            grows = sorted([r for r in ing if r.get('groupNum') == n],
                           key=lambda r: (r.get('position') if isinstance(r.get('position'), int) else 999))
            if not grows:
                continue
            tables.append({'kind': 'group', 'name_ar': g.get('name'), 'group_num': n,
                           'row_count': len(grows), 'status': 'single_source',
                           'rows': [row_of(r, crests) for r in grows]})
        if len(tables) == 1 and len(ing) == len(rows):
            t = tables[0]
            t['kind'] = 'league'
            t['phase_ar'] = t.pop('name_ar')
        return tables, ('groups' if len(tables) > 1 else 'league'), None, len(rows) - len(ing)
    out = sorted(rows, key=lambda r: (r.get('position') if isinstance(r.get('position'), int) else 999))
    return ([{'kind': 'league', 'name_ar': None, 'group_num': None, 'row_count': len(out),
              'status': 'single_source', 'rows': [row_of(r, crests) for r in out]}],
            'league', None, 0)


def compare_published(name, tables, published_by_name, published_by_league, lmap):
    """How this competition's tables compare with what match_table.json already publishes."""
    cand = None
    info = lmap.get(name) or {}
    lid = info.get('league_id')
    if lid and lid in published_by_league:
        cand = published_by_league[lid]
    elif name in published_by_name:
        cand = published_by_name[name]
    if not cand:
        return {'league_id': lid, 'published': False,
                'note': 'no table for this competition in match_table.json'}
    pub_rows = {norm(r.get('name_ar')): r for r in cand.get('rows') or []}
    mine = [r for t in tables for r in t['rows']]
    diffs = []
    for r in mine:
        p = pub_rows.get(norm(r['name_ar']))
        if not p:
            diffs.append('%s: not in the published table' % r['name_ar'])
            continue
        for k in ('points', 'played', 'won', 'drawn', 'lost', 'goals_for', 'goals_against'):
            if p.get(k) is not None and r.get(k) is not None and p.get(k) != r.get(k):
                diffs.append('%s: %s published %s, 365 now %s' % (r['name_ar'], k, p.get(k), r.get(k)))
    agrees = (len(pub_rows) == len(mine) and not diffs)
    return {'league_id': cand.get('league_id'), 'published': True, 'published_rows': len(cand.get('rows') or []),
            'agrees': agrees, 'diff_n': len(diffs), 'diff': diffs[:8]}


def build_standings(only):
    crests = crest_map()
    published = load('match_table.json')
    by_league = {t['league_id']: t for t in published.get('tables') or []}
    by_name = {}
    for t in published.get('tables') or []:
        if t.get('league_name_ar'):
            by_name.setdefault(t['league_name_ar'], t)
    lmap = load('league_table_map.json').get('competitions') or {}
    doc = {'schema': 1, 'block': 'competition_standings', 'updated_at': stamp(),
           'source': '365scores web/standings, one GET per competition, Arabic names verbatim',
           'rule': ('keyed by the competition string match_channels uses; a competition whose 365 id did not '
                    'answer with the expected name publishes no rows, only the reason; group rows are grouped, '
                    'never flattened; rows are never dropped for a missing display field'),
           'competitions': {}}
    for name, cid, expect, why in LINK:
        if only and name not in only:
            continue
        rec = {'status': None, 'competition_id': cid, 'link_note': why,
               'source_url': STANDINGS % cid, 'fetched_at': None, 'tables': []}
        try:
            d = get(STANDINGS % cid)
        except Exception as e:
            rec.update({'status': 'unreachable', 'reason': 'GET failed: %r' % (e,)})
            doc['competitions'][name] = rec
            print('  %-32s GET FAILED %r' % (name, e))
            continue
        got = ((d.get('competitions') or [{}])[0].get('name') or '')
        rec['source_name'] = got
        if not got and not (d.get('standings') or []):
            # 365 answers an id it knows with no competition block and no standings: a knockout
            # competition. Nothing to publish, and nothing guessed.
            rec.update({'status': 'no_table',
                        'reason': '365 answered id %s with no standings block (knockout competition)' % cid})
            doc['competitions'][name] = rec
            print('  %-32s no_table (empty response)' % name)
            time.sleep(1)
            continue
        if norm(got) != norm(expect):
            rec.update({'status': 'unreachable',
                        'reason': '365 answered id %s with %r, expected %r - nothing published' % (cid, got, expect)})
            doc['competitions'][name] = rec
            print('  %-32s NAME MISMATCH got %r' % (name, got))
            time.sleep(1)
            continue
        tables, status, reason, excluded = tables_of(d, crests)
        rec['status'] = status
        rec['tables'] = tables
        rec['row_count'] = sum(t['row_count'] for t in tables)
        rec['fetched_at'] = stamp()
        if reason:
            rec['reason'] = reason
        if excluded:
            rec['excluded_rows'] = excluded
            rec['excluded_reason'] = 'rows in the same stage with no groupNum (qualifier rows) - not group members'
        rec['published_table'] = compare_published(name, tables, by_name, by_league, lmap)
        doc['competitions'][name] = rec
        print('  %-32s %-9s tables=%-2d rows=%-3d excluded=%-3d published_agrees=%s' % (
            name, status, len(tables), rec['row_count'], excluded,
            rec['published_table'].get('agrees')))
        time.sleep(1)
    for name, reason in UNREACHABLE.items():
        if only and name not in only:
            continue
        doc['competitions'].setdefault(name, {'status': 'unreachable', 'reason': reason,
                                              'source_url': None, 'tables': []})
    return doc


def scorers_rows(rows, source, arabic=True):
    out = []
    for r in rows or []:
        out.append({
            'rank': r.get('rank'),
            'player_ar': r.get('player_ar') if arabic else r.get('player_en'),
            'player_en': r.get('player_en'),
            'team_ar': r.get('team_ar'),
            'value': r.get('value'),
            'penalties': r.get('penalties'),
            'matches': r.get('matches'),
            'photo': r.get('photo'),
            'source': source,
            'status': 'single_source',
        })
    return out


def build_scorers(only):
    ls = load('league_scorers.json')
    ar = load('league_scorers_ar.json')
    eg = load('league_scorers_eg.json')

    def index(d):
        out = {}
        for c in d.get('competitions') or []:
            k = c.get('competition_ar')
            if k:
                out[k] = c
        return out

    A, AR, EG = index(ls), index(ar), index(eg)
    names = []
    for k in list(A) + list(AR) + list(EG):
        feed = SCORERS_ALIAS.get(k, k)
        if feed not in names:
            names.append(feed)
    doc = {'schema': 1, 'block': 'competition_scorers', 'updated_at': stamp(),
           'rule': ('keyed by the competition string match_channels uses; Arabic names are used wherever a source '
                    'prints them, the FotMob list is kept as a cross-check; a row is single_source unless a second '
                    'Arabic source lists the same player with the same value; nothing is guessed and no row is '
                    'dropped'),
           'sources': {
               '365scores': 'https://webws.365scores.com/web/stats/?%s&competitions=<id>' % P,
               'fotmob': 'https://data.fotmob.com/stats/<league>/season/<season>/goals.json (via fotmob.com/leagues/<id>/stats/x/players)',
               'ysscores': 'https://www.ysscores.com/ar/championship/<slug>-goals'},
           'competitions': {}}
    for feed in names:
        if only and feed not in only:
            continue
        # find the source entries that map onto this feed competition
        src = {}
        for k, table in list(A.items()):
            if SCORERS_ALIAS.get(k, k) == feed:
                src['fotmob'] = (k, table)
        for k, table in list(AR.items()):
            if SCORERS_ALIAS.get(k, k) == feed:
                src['365'] = (k, table)
        for k, table in list(EG.items()):
            if SCORERS_ALIAS.get(k, k) == feed:
                src['ys'] = (k, table)
        rec = {'status': 'no_source', 'scorers': [], 'assists': [], 'sources': []}
        # Arabic first: 365, then ysscores, then the FotMob list (English names)
        primary = None
        if '365' in src:
            k, t = src['365']
            rec['scorers'] = scorers_rows(t.get('scorers'), '365scores')
            rec['assists'] = scorers_rows(t.get('assists'), '365scores')
            rec['sources'].append({'name': '365scores', 'competition': k,
                                   'url': STATS % (t.get('source_365_competition_id') or ''),
                                   'fetched_at': t.get('fetched_at'), 'names_ar': True})
            primary = '365scores'
        elif 'ys' in src:
            k, t = src['ys']
            rec['scorers'] = scorers_rows(t.get('scorers'), 'ysscores')
            rec['assists'] = scorers_rows(t.get('assists'), 'ysscores')
            rec['sources'].append({'name': 'ysscores', 'competition': k,
                                   'url': 'https://www.ysscores.com/ar/championship/%s-goals' % (
                                       (t.get('ys_championship_slug') or '')), 'names_ar': True})
            primary = 'ysscores'
        if 'fotmob' in src:
            k, t = src['fotmob']
            rec['sources'].append({'name': 'fotmob', 'competition': k,
                                   'url': 'https://www.fotmob.com/leagues/%s/stats/x/players' % (t.get('fotmob_league_id')),
                                   'updated': t.get('updated'), 'names_ar': False})
            if not rec['scorers'] and t.get('scorers'):
                rec['scorers'] = scorers_rows(t.get('scorers'), 'fotmob', arabic=False)
                rec['assists'] = scorers_rows(t.get('assists'), 'fotmob', arabic=False)
                primary = 'fotmob'
            # cross-check the leader against the primary table
            fm = t.get('scorers') or []
            mine = rec['scorers']
            if fm and mine:
                rec['cross_check'] = {
                    'against': 'fotmob',
                    'fotmob_rows': len(fm),
                    'leader_value': {'primary': mine[0].get('value'), 'fotmob': fm[0].get('value')},
                    'agrees': mine[0].get('value') == fm[0].get('value'),
                    'note': 'FotMob lists English names; the two lists are compared on the leader value only, '
                            'not row by row, because there is no player crosswalk between the sources'}
        # a second Arabic source agreeing on the same player and value makes the row verified
        if '365' in src and 'ys' in src:
            other = {r.get('player_ar'): r.get('value') for r in (src['ys'][1].get('scorers') or [])}
            for r in rec['scorers']:
                if r.get('player_ar') in other and other[r['player_ar']] == r.get('value'):
                    r['status'] = 'verified'
        n_sc = len(rec['scorers'])
        n_as = len(rec['assists'])
        if n_sc:
            rec['status'] = 'ok' if n_as else 'partial'
        rec['row_counts'] = {'scorers': n_sc, 'assists': n_as}
        rec['names_ar'] = bool(primary in ('365scores', 'ysscores'))
        rec['primary_source'] = primary
        doc['competitions'][feed] = rec
        print('  %-32s %-8s scorers=%-2d assists=%-2d names_ar=%s primary=%s' % (
            feed, rec['status'], n_sc, n_as, rec['names_ar'], primary))
    return doc


def nonnull(o):
    if isinstance(o, dict):
        return sum(nonnull(v) for v in o.values())
    if isinstance(o, list):
        return sum(nonnull(v) for v in o)
    return 0 if o is None else 1


def guard_nonnull(o, path=()):
    """Non-null count for the thinning guard.

    Owner 2026-12-07: it skips the published_table.diff list - a comparison against match_table.json that
    empties when the two sources agree, so counting it made an unchanged table look thinner and refused the
    publish - and it skips the raw crest cell, because a crest is compared by team name instead (crest_teams
    below): when a table is re-sorted the crests swap positions, and a count cannot tell that from a crest
    disappearing. Everything else counts, including the rest of published_table (agrees, diff_n,
    published_rows, league_id), so a real loss inside it is still caught.
    """
    if isinstance(o, dict):
        return sum(guard_nonnull(v, path + (k,)) for k, v in o.items()
                   if k != 'crest' and not (k == 'diff' and path and path[-1] == 'published_table'))
    if isinstance(o, list):
        return sum(guard_nonnull(v, path) for v in o)
    return 0 if o is None else 1


def crest_teams(doc):
    """The teams that carry a crest, by name. A crest that moves with its team is not a lost crest.

    Owner 2026-12-07: the count comparison flagged a re-sorted table (crests swapping rows) as thinning.
    Comparing the set of team names that have a crest keeps the guard honest - a crest that really disappears
    takes its team name out of the set and is refused - without reacting to the order.
    """
    out = set()
    for rec in (doc.get('competitions') or {}).values():
        for t in rec.get('tables') or []:
            for r in t.get('rows') or []:
                if r.get('crest') and r.get('name_ar'):
                    out.add(norm(r.get('name_ar')))
    return out


def row_cells(rec):
    """Every scalar cell of a competition record, keyed by (table, team, column)."""
    out = {}
    for t in rec.get('tables') or []:
        key = (t.get('group_num'), t.get('name_ar'))
        for r in t.get('rows') or []:
            for k, v in r.items():
                if not isinstance(v, (dict, list)):
                    out[(key, r.get('name_ar'), k)] = v
    return out


def log_changes(path, old, new):
    """The cells this run changed to a new value from the source, so an update is visible as an update.

    Owner 2026-12-07: a value the source moved (a goal added, a played count up) is not a loss, and it must
    leave a line. The served file stays clean - this goes to pipeline/competition_tables_log.json.
    """
    try:
        entries = []
        for name, rec in (new.get('competitions') or {}).items():
            o = (old.get('competitions') or {}).get(name)
            if not o:
                continue
            oc, nc = row_cells(o), row_cells(rec)
            for k, v in oc.items():
                w = nc.get(k)
                if k in nc and v != w and v is not None and w is not None:
                    entries.append({'competition': name, 'table': k[0], 'team': k[1], 'column': k[2],
                                    'published': v, 'now': w})
        if not entries:
            return
        doc = {'schema': 1, 'block': 'competition-tables-log', 'runs': []}
        if os.path.exists(LOG):
            doc = json.load(open(LOG, encoding='utf-8'))
        doc['runs'] = ([{'at': stamp(), 'file': os.path.basename(path), 'changed_cells': len(entries),
                         'changes': entries}] + (doc.get('runs') or []))[:20]
        doc['updated_at'] = stamp()
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        json.dump(doc, open(LOG, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('change log: %d cell(s) updated from the source in %s' % (len(entries), os.path.basename(path)))
    except Exception as e:  # noqa: BLE001 - a log must never block a publish
        print('change log skipped: %s' % e)


def write(path, doc, guard=True):
    old = None
    if os.path.exists(path):
        old = json.load(open(path, encoding='utf-8'))
    if guard and old is not None:
        before = guard_nonnull(old)
        after = guard_nonnull(doc)
        print('%s non-null %d -> %d (%+d) [published_table.diff not counted]' % (
            os.path.basename(path), before, after, after - before))
        lost_crests = sorted(crest_teams(old) - crest_teams(doc))
        if after < before or lost_crests:
            if after < before:
                print('REFUSING to write %s: this build would thin the file (%d -> %d)' % (path, before, after))
            if lost_crests:
                print('REFUSING to write %s: %d team(s) lost their crest: %s' % (
                    path, len(lost_crests), ', '.join(lost_crests[:8])))
            return False
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=False)
    os.replace(tmp, path)
    print('written', path)
    if old is not None:
        log_changes(path, old, doc)
    return True


def main():
    write_mode = '--write' in sys.argv
    only = []
    if '--only' in sys.argv:
        only = sys.argv[sys.argv.index('--only') + 1:]
    print('== standings')
    st = build_standings(only)
    print('== scorers')
    sc = build_scorers(only)
    ok = True
    if write_mode:
        ok = write(OUT_STANDINGS, st) and ok
        ok = write(OUT_SCORERS, sc) and ok
    else:
        print('report only (pass --write to publish)')
    counts = {}
    for name, r in st['competitions'].items():
        counts[r['status']] = counts.get(r['status'], 0) + 1
    print('standings statuses:', counts, 'rows:', sum(r.get('row_count') or 0 for r in st['competitions'].values()))
    c2 = {}
    for name, r in sc['competitions'].items():
        c2[r['status']] = c2.get(r['status'], 0) + 1
    print('scorers statuses:', c2)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
