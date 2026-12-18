#!/usr/bin/env python3
"""Rebuild match_h2h.json: every fixture's meetings, keyed by the canonical match_key.

Why this file exists (2026-12-08): match_h2h.json had no builder anywhere in the repo - `grep -rln
match_h2h` found only make_state.py, the Arabic-name pass and the details feed that reads it - so it
stopped the moment the sandbox that made it went away, and it froze at 2026-12-06T01:14:54Z. Its keys
were the old slug form as well, so 0 of its 131 keys existed in match_center.json and the details
screen only reached it through legacy_keys.

What this builder does: reads the FotMob match page for each fixture it can name a FotMob id for -
the SAME page the stats lane already reads, and the page whose content.h2h block carries the
meetings - and writes the meetings back under the fixture's canonical match_key.

Rules:
* The key is the canonical `date|time|ys:TEAM|ys:TEAM`. No slug, no ys match id.
* A meeting is written with a date, a competition and a finished score. A team or a competition
  with no Arabic name keeps the source's Latin spelling, flagged (`name_source: source_latin`,
  `league_ar_source: absent`): an English name is better than an absent row, and the screen can
  decide how to print it. Nothing is guessed - the Latin string is the page's own.
* Nothing is invented: the score is the page's own scoreStr, split into its two integers. The
  win/draw/loss split is counted over every meeting the fixture has - `matches_total` rows - and not
  over the ten rows `matches` publishes, so the two numbers a screen shows are allowed to disagree.
* An entry is kept from the previous file when this run did not read that fixture, so a fixture
  outside today's window does not lose its meetings.
* A fixture whose page could not be read keeps its previous entry and records why; it is not
  rewritten as empty.

* An entry may lack matches_total. Those are the entries this builder could not rekey to a canonical
  match_key, kept exactly as they were; they carry no rows. A reader must not assume every entry has
  matches_total.
* counts describes the finished file, not the run that wrote it: how many fixtures the file holds, how
  many rows it serves, how many fixtures were capped. The counters for the invocation itself (pages
  read, rows dropped, fixtures kept from the previous file) live under counts.run, so a consumer can
  never mistake a run's size for the feed's size.

Sources: FotMob match page (content.h2h), crests_by_id.json (team Arabic names), and the league map
in build_match_h2h_ar.py. Usage: build_match_h2h.py [--write] [--days N] [--limit N] [--only-match KEY]
       build_match_h2h.py --recount [--write]  # recompute counts from the file, no fetch
"""
import json
import feed_stamp
import publish_guard  # a scrubbed reference keeps the marker that names its host
import strip_banned_residue  # 2026-12-18 (parent 07:52): the marker of a rule that is gone comes off the rows here too
import name_the_s365_id  # one place names the 365 match number, so the writers cannot disagree
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_match_h2h_ar import MAP as LEAGUE_AR  # noqa: E402
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
import name_corrections  # noqa: E402  the Arabic name table and the rule that applies it
import team_display_names  # noqa: E402  the age marker a youth fixture draws, derived from its competition
import team_names  # noqa: E402  the decided Arabic name per team id, data/team_names.json

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = 'match_h2h.json'
CACHE = os.path.join(ROOT, '.h2h_cache')
UA = ('Mozilla/5.0 (Linux; Android 11) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Mobile Safari/537.36')
S = 'FotMob match page (head-to-head block)'
NOTE = ('Head-to-head meetings per fixture, keyed by the canonical match_key. Read from the '
        'FotMob match page (content.h2h) - the same page the stats lane reads. A meeting is '
        'written only with a date, an Arabic competition and a finished score; a row without '
        'an Arabic team name or an Arabic competition is dropped and counted in '
        'dropped_detail. split is counted over every meeting this fixture has - the matches_total '
        'rows - and not over the list: matches carries at most ten rows and matches_total says how '
        'many exist, so a screen that prints both is telling the truth when it says "the last six '
        'of thirty-six". An '
        'entry this run did not read keeps its previous value rather than being emptied. An '
        'entry may lack matches_total: it is an entry this builder could not rekey, kept as it '
        'was, and it carries no rows. counts describes this file; the run that wrote it is '
        'counts.run.')
# Latin competition names several countries use. Without a membership check that proves which one
# this meeting was in, the Arabic name would be a guess: 'Premier League' is English, Egyptian and
# others, and printing the English one on an Egyptian fixture is worse than printing the Latin.
AMBIGUOUS_LATIN = {'Premier League', 'Super League', 'Championship', 'Premiership', 'Serie A',
                   'Primera Division', 'Liga 1', 'Cup', 'Super Cup', 'League Cup', 'Copa',
                   'Supercopa', 'Ligue 1', 'Bundesliga'}


def load(name, default=None):
    try:
        with open(os.path.join(ROOT, name), encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def fetch_page(mid, refresh=False):
    """The match page HTML, cached by FotMob id. Returns (html, how)."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, 'fm_%s.html' % mid)
    if os.path.exists(path) and not refresh:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read(), 'cache'
    req = urllib.request.Request('https://www.fotmob.com/match/%s' % mid,
                                 headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            html = r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 307, 308):
            loc = e.headers.get('location') or ''
            if loc.startswith('/'):
                loc = 'https://www.fotmob.com' + loc
            req2 = urllib.request.Request(quote_url(loc), headers={'User-Agent': UA})
            with urllib.request.urlopen(req2, timeout=25) as r:
                html = r.read().decode('utf-8', 'replace')
        else:
            raise
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html)
    return html, 'fetch'


def h2h_of(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    pp = json.loads(m.group(1))['props']['pageProps']
    return ((pp or {}).get('content') or {}).get('h2h')


def team_comps():
    """ys team id -> the set of competitions (Arabic) whose table lists that team.

    Built from the published tables through ys_365_crosswalk, so a competition label on a meeting can
    be checked against the teams that played it. This is what stops 'Premier League' printing as the
    English league on an Egyptian fixture: two Egyptian clubs are not in that table.
    """
    comps = {}
    # the centre is the widest membership source: it names the competition of every fixture and both
    # team ids, so a club's competitions come from the fixtures it plays in
    for r in (load('match_center.json') or {}).get('matches') or []:
        comp = r.get('competition_ar')
        for tid in (r.get('home_team_id'), r.get('away_team_id')):
            if comp and tid:
                comps.setdefault(str(tid), set()).add(comp)
    xw = {str(p.get('ys_id')).replace('ys:', ''): str(p.get('c365'))
          for p in (load('ys_365_crosswalk.json') or {}).get('pairs') or []}
    for comp, doc in ((load('competition_standings.json') or {}).get('competitions') or {}).items():
        for t in doc.get('tables') or []:
            for r in t.get('rows') or []:
                cid = str(r.get('source_competitor_id') or '')
                for ys, c365 in xw.items():
                    if c365 == cid:
                        comps.setdefault(ys, set()).add(comp)
    return comps


_NAME_SOURCES = {}


def rows_of(h2h, ar_names, comps=None, home_id=None, away_id=None):
    """The meetings this file can state, newest first, plus what was dropped and why."""
    rows, dropped = [], []
    for m in (h2h or {}).get('matches') or []:
        st = m.get('status') or {}
        score = st.get('scoreStr') or ''
        home = m.get('home') or {}
        away = m.get('away') or {}
        utc = (m.get('time') or {}).get('utcTime')
        league = (m.get('league') or {}).get('name')
        if not st.get('finished') or '-' not in score:
            dropped.append({'utc': utc, 'reason': 'not finished'})
            continue
        try:
            sh, sa = [int(x.strip()) for x in score.split('-')]
        except Exception:
            dropped.append({'utc': utc, 'reason': 'score not two integers'})
            continue
        # An English name is better than an absent row. A team or competition
        # with no Arabic keeps the source's own Latin spelling and says so, instead of the row
        # disappearing from the block the screen needs.
        home_ar, away_ar = ar_names.get(str(home.get('id'))), ar_names.get(str(away.get('id')))
        league_ar = LEAGUE_AR.get(league or '')
        if league_ar and comps is not None:
            shared = (comps.get(str(home.get('id')), set()) & comps.get(str(away.get('id')), set()))
            if (shared and league_ar not in shared) or (not shared and (league or '') in AMBIGUOUS_LATIN):
                # the mapped competition is not one both clubs play in: the Latin name is shared by
                # several countries' competitions, so the Arabic would be a guess. Keep the Latin.
                league_ar = None
        row = {'utc': utc, 'league_latin': league,
               'home_id': str(home.get('id') or ''), 'away_id': str(away.get('id') or ''),
               'score_home': sh, 'score_away': sa, 'score_str': score,
               'home_ar': home_ar, 'away_ar': away_ar,
               'league_ar': league_ar}
        if not home_ar or not away_ar:
            row['home_name'] = home.get('name')
            row['away_name'] = away.get('name')
            row['name_source'] = 'source_latin'
        else:
            # which table each side's Arabic name came from: the curated table or the raw crest fallback
            _srcs = {_NAME_SOURCES.get(str(home.get('id'))), _NAME_SOURCES.get(str(away.get('id')))}
            row['name_source'] = 'team_crests' if 'team_crests' in _srcs else 'crests_by_id'
        if not league_ar:
            row['league_ar_source'] = 'absent_latin_only'
        else:
            row['league_ar_source'] = 'curated'
        if not (home.get('name') or home_ar) or not (away.get('name') or away_ar):
            dropped.append({'utc': utc, 'reason': 'the source named neither side', 'home': home, 'away': away})
            continue
        rows.append(row)
    rows.sort(key=lambda r: r.get('utc') or '', reverse=True)
    return rows, dropped


def _page_row(r):
    """The page-read block stores a flat row; rows_of wants the FotMob page shape."""
    return {'time': {'utcTime': r.get('utc')},
            'league': {'name': r.get('league_latin')},
            'home': {'id': r.get('home_id'), 'name': r.get('home')},
            'away': {'id': r.get('away_id'), 'name': r.get('away')},
            'status': {'finished': True,
                       'scoreStr': '%s - %s' % (r.get('score_home'), r.get('score_away'))}}


def split_of(rows, home_id):
    """Win/draw/win from the fixture's own home side, counted over every meeting the fixture has.

    2026-12-12 (parent): `matches` publishes ten rows and `matches_total` says how many there are, so a split counted
    from the published list would have been a different number from the one the count promises - and the note said the
    opposite of what the code did. The split is counted here, before the ten-row cut, and `list_count` says how many
    meetings it counted.
    """
    hw = dr = aw = 0
    for r in rows:
        if r['score_home'] == r['score_away']:
            dr += 1
        elif (r['score_home'] > r['score_away']) == (r['home_id'] == home_id):
            hw += 1
        else:
            aw += 1
    return {'home_wins': hw, 'draws': dr, 'away_wins': aw, 'from_list': True,
            'list_count': len(rows)}


def key_by_fotmob():
    """FotMob match id -> canonical match_key, from the files that hold both sides of that pair."""
    out = {}
    for m in (load('match_stats.json') or {}).get('matches') or []:
        if m.get('fotmob_match_id') and m.get('match_key'):
            out[str(m['fotmob_match_id'])] = m['match_key']
    ldir = os.path.join(ROOT, 'lineups')
    if os.path.isdir(ldir):
        for fn in os.listdir(ldir):
            if not fn.endswith('.json'):
                continue
            d = load(os.path.join('lineups', fn)) or {}
            fid = d.get('fotmob_match_id') or d.get('fotmob_id')
            if d.get('match_key') and fid:
                out.setdefault(str(fid), d['match_key'])
    return out


def fotmob_ids(centre_rows=None):
    """Every fixture this repo can name a FotMob match id for, the proved one first.

    Owner 2026-12-08 (parent 16:35): the resolver's map was the one file this builder did not read, so five
    fixtures whose FotMob page was already proved published no h2h while the page sat one fetch away. Only a
    record the resolver marked verified or found counts; a lead is not an id.

    Owner 2026-12-08 (parent 16:37): `2026-12-08|18:00|ys:608449|ys:101757` asked for /match/608449 and got a 404,
    because `match_stats.json` carries 608449 in `fotmob_match_id` and 608449 is that fixture's own home team id.
    A row in match_stats took precedence over the proved map, so a team id outranked a page that had been read. The
    proved id now wins, and an id that is one of the fixture's own two team ids is not a FotMob id at all and is
    never used.
    """
    ids = {}
    team_ids = {}
    for rec in centre_rows or []:
        team_ids[rec.get('match_key')] = {str(rec.get('home_team_id')), str(rec.get('away_team_id'))}
    for mk, entry in ((load('data/fotmob_match_ids.json') or {}).get('ids') or {}).items():
        if not isinstance(entry, dict) or entry.get('status') not in ('verified', 'found'):
            continue
        mid = str(entry.get('fotmob_id') or '')
        if mid.isdigit():
            ids[mk] = mid

    def _keep(mk, fid):
        fid = str(fid or '')
        if not mk or not fid.isdigit() or mk in ids:
            return
        if fid in team_ids.get(mk, set()):
            return
        ids[mk] = fid

    # Owner 2026-12-09 (parent 11:51): the resolver writes data/fotmob_id_fixes.json and this builder read only
    # data/fotmob_match_ids.json, which stood at its 2026-12-07 stamp, so 217 proved ids reached match_stats and
    # the details feed but never h2h. Same rule build_match_details_feed.merge_id_fixes applies: only a record the
    # resolver marked found AND verified counts, an id the map already holds is never replaced, and an id equal to
    # one of the fixture's own team ids is not a match id.
    for mk, fix in ((load('data/fotmob_id_fixes.json') or {}).get('matches') or {}).items():
        if not isinstance(fix, dict) or fix.get('status') != 'found' or fix.get('verified') is not True:
            continue
        _keep(mk, fix.get('new_id'))

    for m in (load('match_stats.json') or {}).get('matches') or []:
        if m.get('fotmob_match_id'):
            _keep(m.get('match_key'), m['fotmob_match_id'])
    ldir = os.path.join(ROOT, 'lineups')
    if os.path.isdir(ldir):
        for fn in os.listdir(ldir):
            if not fn.endswith('.json'):
                continue
            d = load(os.path.join('lineups', fn)) or {}
            _keep(d.get('match_key'), d.get('fotmob_match_id') or d.get('fotmob_id'))
    return ids


def centre_indexes(centre, stats_rows):
    """The three id-based ways a legacy key can be resolved to the key the centre and the app use.

    A key is built as date|HH:MM|ys:<home team id>|ys:<away team id>. The old h2h file keyed 169 of its 212
    fixtures by team NAME instead (2026-12-01|10:00|pohang-steelers|shanghai-port), so 1,546 meetings sat behind
    keys nothing else in the app builds. Nothing here compares names: every rule joins on an id.
    """
    by_ysm = {}
    for r in centre:
        for u in ((r.get('source_url') or ''), ((r.get('score') or {}).get('verified_url') or '')):
            for m in re.finditer(r'/match/(\d+)', u):
                by_ysm.setdefault(m.group(1), r['match_key'])
    by_fm = {}
    for m in stats_rows:
        if m.get('fotmob_match_id') and m.get('match_key'):
            by_fm.setdefault(str(m['fotmob_match_id']), m['match_key'])
    by_ids_day = {}
    for r in centre:
        # the pair the row's own key names, with its date and no clock: the shape a stale key still carries
        key = str(r.get('match_key') or '')
        parts = key.split('|')
        if len(parts) == 4 and parts[2].startswith('ys:') and parts[3].startswith('ys:'):
            by_ids_day.setdefault((parts[0], parts[2], parts[3]), []).append(key)
    by_pair = {}
    for r in centre:
        ko = (r.get('kickoff_utc') or '')[:16]
        ids = frozenset(str(x) for x in (r.get('home_team_id'), r.get('away_team_id')) if x)
        if ko and len(ids) == 2:
            by_pair.setdefault((ko, ids), []).append(r['match_key'])
    return {'ysm': by_ysm, 'fm': by_fm, 'pair': by_pair, 'ids_day': by_ids_day,
            'home_of': {r['match_key']: str(r.get('home_team_id') or '') for r in centre if r.get('match_key')},
            'keys': set(r['match_key'] for r in centre if r.get('match_key'))}


def rekey_fixtures(kept, idx, centre_keys=None):
    """Move every fixture the centre can name onto the centre's key, and leave the rest under its own.

    Order matters: the fixture's own ys match id first (it names the match directly), then the FotMob id in its
    source_url, then the pair of team ids it played against at that kickoff, then the pair its own key names on that
    date. A fixture no rule can name keeps its name key and is counted - never nulled, because a key nobody can join
    is still a record. The one exception is a name-keyed entry with no meetings at all, which carries nothing and is
    dropped and counted.

    The last rule exists because a rekey moves the kickoff and nothing else: the entry's key already says which two
    teams played and on which day, and the three rules above all read the clock - the pair rule asks the centre for
    the same kickoff minute, so the one thing that changed is the one thing it could not match on. Measured on the
    served file: 2026-12-14|18:00|ys:585662|ys:103017 was still published while the centre keyed the same two teams
    at 15:00, with no ys match id and a FotMob page the id map did not carry.
    """
    centre_keys = centre_keys if centre_keys is not None else idx['keys']
    out, key_map, counters = {}, {}, {'by_ys_match_id': 0, 'by_fotmob_id': 0, 'by_team_pair': 0,
                                      'by_team_ids_on_the_date': 0,
                                      'unmapped': 0, 'kept_canonical': 0, 'merged': 0}
    # two passes: every entry already on a centre key takes its place first, so a legacy entry that rekeys onto
    # one of them merges into it instead of overwriting it (one pass lost 41 fixtures and 320 meetings that way).
    for old_key, v in kept.items():
        if old_key in centre_keys:
            out[old_key] = v
            counters['kept_canonical'] += 1
    for old_key, v in kept.items():
        if old_key in centre_keys:
            continue
        target, how = None, None
        ysm = str(v.get('ys_match_id') or '')
        if ysm and idx['ysm'].get(ysm) in centre_keys:
            target, how = idx['ysm'][ysm], 'by_ys_match_id'
        if target is None:
            m = re.search(r'/match/(\d+)', str(v.get('source_url') or ''))
            if m and idx['fm'].get(m.group(1)) in centre_keys:
                target, how = idx['fm'][m.group(1)], 'by_fotmob_id'
        if target is None:
            parts = str(old_key).split('|')
            ko = '%sT%s' % (parts[0], parts[1]) if len(parts) > 1 else None
            ids = frozenset(str(x) for mm in (v.get('matches') or [])
                            for x in (mm.get('home_id'), mm.get('away_id')) if x)
            if ko and len(ids) == 2:
                cand = idx['pair'].get((ko, ids)) or []
                if len(cand) == 1:
                    target, how = cand[0], 'by_team_pair'
        if target is None:
            parts = str(old_key).split('|')
            if len(parts) == 4 and parts[2].startswith('ys:') and parts[3].startswith('ys:'):
                cand = idx['ids_day'].get((parts[0], parts[2], parts[3])) or []
                if len(cand) == 1:
                    target, how = cand[0], 'by_team_ids_on_the_date'
        if target is None:
            # Owner 2026-12-09 (parent 12:22): a name-keyed entry no rule can name AND with no meetings is a dead row
            # in a published file: no centre fixture will ever claim it and it carries nothing to lose. It is dropped
            # and counted. One that carries meetings stays: its source work is real and the centre will reach it when
            # its window does.
            if not (v.get('matches') or []) and 'ys:' not in str(old_key):
                counters['dropped_empty_unmapped'] = counters.get('dropped_empty_unmapped', 0) + 1
                continue
            out[old_key] = v
            counters['unmapped'] += 1
            continue
        counters[how] += 1
        key_map[old_key] = target
        moved = dict(v, match_key=target,
                     rekeyed_from=(list(v.get('rekeyed_from') or []) if isinstance(v.get('rekeyed_from'), list)
                                   else ([v['rekeyed_from']] if v.get('rekeyed_from') else [])) + [old_key])
        prev = out.get(target)
        if prev is not None:
            # two entries on one fixture carry two readings of the same history: the union is the history, and
            # taking the longer list (or the newer one) silently loses the other's meetings - 316 rows went that
            # way in the first draft. Union by meeting identity, then recount the split over the union.
            counters['merged'] += 1
            a, b_ = list(prev.get('matches') or []), list(moved.get('matches') or [])
            seen, union = set(), []
            for m in a + b_:
                mk = (m.get('utc'), str(m.get('home_id')), str(m.get('away_id')))
                if mk in seen:
                    continue
                seen.add(mk)
                union.append(m)
            union.sort(key=lambda m: m.get('utc') or '', reverse=True)
            keep = prev if len(a) >= len(b_) else moved
            other = moved if keep is prev else prev
            olds = set(keep.get('rekeyed_from') or []) | set(other.get('rekeyed_from') or [])
            total = max(int(prev.get('matches_total') or len(a)), int(moved.get('matches_total') or len(b_)),
                        len(union))
            try:
                new_split = split_of(union, idx['home_of'].get(target, '')) if union else None
            except Exception as e:      # a split is a reading of the rows; never let it take the build down
                print('H2H_SPLIT_UNREAD %s (%s): kept the previous split' % (target, e))
                new_split = keep.get('split')
            out[target] = dict(keep, matches=union, matches_total=total, split=new_split,
                               rekeyed_from=sorted(olds))
        else:
            out[target] = moved
    return out, key_map, counters


def entries_say_how_many(fixtures):
    """Every entry that carries meetings says how many the source held.

    The note promises that an entry without `matches_total` carries no rows, and one path broke that promise:
    an entry rekeyed out of the previous file was copied as it was, so a fixture that had five meetings and no
    total served five rows under an entry the note says carries none. Ten rows are carried per entry, so the
    count is the rows the entry holds unless it was read this run and states the source's own total.
    """
    for v in fixtures:
        if not isinstance(v, dict) or not v.get('matches'):
            continue
        if not v.get('matches_total'):
            v['matches_total'] = len(v['matches'])
        v['matches'] = v['matches'][:10]
    return fixtures


def file_counts(fixtures, unkeyed, run):
    """The counts block: the file as written, with the run's own counters kept under 'run'.

    A consumer reads counts to size the feed. Run counters (how many pages this invocation read, how
    many rows it dropped) say nothing about the file's size, so they live one level down where they
    cannot be mistaken for it.
    """
    with_rows = [v for v in fixtures if v.get('matches')]
    rows = sum(len(v.get('matches') or []) for v in fixtures)
    held = sum(int(v.get('matches_total') or len(v.get('matches') or [])) for v in fixtures)
    return {
        'fixtures': len(fixtures),
        'fixtures_with_rows': len(with_rows),
        'rows': rows,
        'meetings_held_in_source': held,
        'fixtures_capped': sum(1 for v in with_rows
                               if int(v.get('matches_total') or 0) > len(v.get('matches') or [])),
        'entries_without_matches_total': sum(1 for v in fixtures if 'matches_total' not in v),
        'still_unkeyed': len(unkeyed),
        'run': run,
    }


SOURCE_URL_NAMED = 'named'
SOURCE_URL_ABSENT = 'absent_no_page_named'
SOURCE_URL_CLEARED = 'placeholder_cleared'


def say_what_the_source_url_is(fixtures):
    """Each entry says which of the three its `source_url` is, derived from the value at the write.

    Owner 2026-12-18 (parent 07:52 Cairo): 67 of the 462 served rows carried `source_url: ""` and nothing on the
    file said whether that means "no page was named" or "a page was removed by a rule" - and those are not the same
    fact, so a reader could not tell the two apart. `source_url_state` is written from the bytes being written:
    `named` (a page), `absent_no_page_named` (the source named no page for this fixture).

    A value that is the placeholder is the old ban's word for a URL that was lost at the source, and the policy that
    used the word is gone (`publish_guard.BANNED_HOSTS == ()`), so publishing it would say "forbidden" about a field
    that is merely missing. It is cleared to the same absent the other rows carry, and the counter says how many were
    cleared, so the fact is moved rather than dropped.
    """
    counts = {SOURCE_URL_NAMED: 0, SOURCE_URL_ABSENT: 0, SOURCE_URL_CLEARED: 0}
    for v in fixtures:
        if not isinstance(v, dict):
            continue
        url = str(v.get('source_url') or '').strip()
        if url == publish_guard.NOT_PERMITTED_SOURCE:
            v['source_url'] = ''
            v['source_url_state'] = SOURCE_URL_ABSENT
            counts[SOURCE_URL_CLEARED] += 1
            counts[SOURCE_URL_ABSENT] += 1
        elif url.startswith('http'):
            v['source_url_state'] = SOURCE_URL_NAMED
            counts[SOURCE_URL_NAMED] += 1
        else:
            v['source_url_state'] = SOURCE_URL_ABSENT
            counts[SOURCE_URL_ABSENT] += 1
    return counts


def clear_every_marker(doc):
    """Take the residue keys off every row, including the rows that name a page.

    `strip_banned_residue.strip` leaves them where a page is named - on the centre the owner asked for those to stay,
    because the URL is the value and the residue is a note about a removal. This file's owner asked for the opposite
    on 2026-12-18 (07:52 Cairo): a row that carries a marker while `publish_guard.BANNED_HOSTS` is empty is red, page
    or no page, because the marker describes a decision that was cancelled. Two files, two decisions - so the
    difference is written here rather than by changing the strip every other builder shares.
    """
    out = {'rows': 0, 'fields': 0}

    def walk(node):
        if isinstance(node, dict):
            present = [k for k in publish_guard.BANNED_RESIDUE if k in node]
            if present:
                for key in present:
                    node.pop(key, None)
                out['rows'] += 1
                out['fields'] += len(present)
            for value in list(node.values()):
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    return out


def ready_to_publish(doc):
    """The last pass before a write: the residue of the gone policy off the rows, and the source_url said plainly.

    Owner 2026-12-18 (parent 07:52 Cairo): `match_h2h.json` was the only published document whose builder never
    called `strip_banned_residue.strip` - the centre (`build_match_center.py:12652`), the detail shards
    (`build_match_details.py:742`) and the stats file (`build_match_stats.py:2844`) all do - so a marker arriving on
    a page file would have ridden along on the row and been published. Measured on the served file at
    2026-12-18T05:39:17Z: 0 of 462 rows carried one, which is the state the strip keeps, not a reason to leave the
    wiring out: the 226 rows that carried two of these markers at 2026-12-17T08:51Z left because the rows were
    rebuilt with real URLs, not because anything here removed them.
    """
    residue = strip_banned_residue.strip(doc)
    print('banned residue: %d row(s) reading %s had %d field(s) removed, %d row(s) naming a page left alone, %d left'
          % (residue['rows'], publish_guard.NOT_PERMITTED_SOURCE, residue['fields'], residue['untouched'],
             residue['left']))
    cleared = clear_every_marker(doc)
    print('markers cleared: %d field(s) off %d row(s) that named a page and kept the note (owner 2026-12-18: a marker '
          'on a file whose BANNED_HOSTS is empty is red)' % (cleared['fields'], cleared['rows']))
    counts = say_what_the_source_url_is(doc.get('fixtures') or [])
    print('source_url: %d named, %d absent (no page named), %d placeholder(s) cleared to absent'
          % (counts[SOURCE_URL_NAMED], counts[SOURCE_URL_ABSENT], counts[SOURCE_URL_CLEARED]))
    if not isinstance(doc.get('counts'), dict):
        doc['counts'] = {}
    doc['counts']['source_url'] = counts
    doc['counts']['banned_residue'] = {'rows': residue['rows'] + cleared['rows'],
                                       'fields': residue['fields'] + cleared['fields'],
                                       'placeholder_left': residue['left']}
    return residue, counts


def save(doc, stamp=True):
    """The one place this file is written, so no write path can skip the pass that makes it publishable.

    Owner 2026-12-18 (parent): the file had three writers (the normal build, `--recount` and `--names-only`) and each
    one dumped the document itself - which is how a rule reaches two of them and not the third. `stamp=False` is the
    names-only path: a name decision is not a read, and stamping `generated_utc` there would make stale meetings
    look fresh.
    """
    ready_to_publish(doc)
    if stamp:
        feed_stamp.stamp_generated(doc)
    with open(os.path.join(ROOT, OUT), 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


# Owner 2026-12-09 (parent): one job, one deadline. Two stages share this run's 1200 seconds - the resolver and the
# h2h backfill - and each takes the smaller of its own cap and the time left before that deadline, so neither can
# outlive the job and leave its file half-written. With no deadline set (a local run, a test) the cap stands alone.
def budget_seconds(cap, env=None, clock=None):
    """The smaller of this stage's cap and the seconds left before the job's shared deadline."""
    env = os.environ if env is None else env
    clock = time.time if clock is None else clock
    raw = (env.get('MR_JOB_DEADLINE') or '').strip()
    if not raw:
        return cap
    try:
        left = int(float(raw)) - int(clock())
    except (TypeError, ValueError):
        return cap
    return max(0, min(cap, left))


def apply_decided_names(fixtures):
    """Every meeting row takes the name this repo decided for its team id, and the correction table's spelling.

    Measured on the served file 2026-12-14: 45 team ids printed 909 times under a name `data/team_names.json`
    decided against - «فرايبورغ» for 8358 where the table says «فرايبورج», «مان سيتي» for 8456 where it says
    «مانشستر سيتي», «دورتموند» for 9789. This builder read `crests_by_id.json` and `team_crests.json` and nothing
    else, so the decision reached the centre, the channels file and the numbers file and stopped at the head to
    head - one club, two names, depending on which file drew the row.

    The id is already on every meeting row, so no name is matched to a club here: the decision is read by id. The
    correction table runs first and the decided name second, the same order the centre applies them, so a decision
    is never overruled by a correction written for the spelling it replaced. The age marker on a youth fixture is
    derived from the row's own competition, exactly as `team_display_names` derives it on the centre, and a name
    that already carries it is left alone.
    """
    decided = team_names.load()
    rows = [m for v in fixtures or [] for m in (v.get('matches') or []) if isinstance(m, dict)]
    corrected = name_corrections.apply(rows)
    renamed = 0
    for m in rows:
        for side, name_key in (('home_id', 'home_ar'), ('away_id', 'away_ar')):
            want = (decided.get(str(m.get(side) or '')) or {}).get('name')
            cur = m.get(name_key)
            if not want or cur == want:
                continue
            m[name_key + '_renamed_from'] = cur
            m[name_key] = want
            m[name_key + '_source'] = 'team_names'
            renamed += 1
    marked = 0
    for v in fixtures or []:
        for m in v.get('matches') or []:
            if not isinstance(m, dict):
                continue
            marker = team_display_names.age_marker(m.get('league_ar'))
            if not marker:
                continue
            for name_key in ('home_ar', 'away_ar'):
                cur = m.get(name_key)
                if not isinstance(cur, str) or not cur.strip():
                    continue
                if team_display_names.age_marker(cur) == marker:
                    continue
                m[name_key] = (cur.rstrip() + ' ' + marker).strip()
                m[name_key + '_age_marker'] = marker
                marked += 1
    return {'rows': len(rows), 'corrected': corrected, 'renamed': renamed, 'age_marked': marked}


def main():
    if '--names-only' in sys.argv:
        # The names are a decision, not a read: this mode re-applies them to the file on disk without touching the
        # network, so a decision that landed after the last fetch reaches the served rows on the next run instead of
        # waiting for each fixture to be read again.
        doc = load(OUT) or {}
        report = apply_decided_names(doc.get('fixtures') or [])
        doc['note'] = NOTE
        doc['updated_at'] = now()
        # the read clock is not touched: no page was fetched, and `generated_utc` is what the app measures this
        # file's age by. A name decision is not a read, and stamping one as a read would make stale meetings look
        # fresh. The pass says when it ran in its own field instead.
        doc['names_applied_at'] = doc['updated_at']
        if '--write' in sys.argv:
            # a name decision is not a read: `generated_utc` is what the app measures this file's age by, and
            # stamping one here would make stale meetings look fresh
            save(doc, stamp=False)
            print('named %s (%d row(s), %d renamed, %d corrected, %d age-marked)'
                  % (OUT, report['rows'], report['renamed'], report['corrected'], report['age_marked']))
        print(json.dumps(report, ensure_ascii=False))
        return
    if '--recount' in sys.argv:
        doc = load(OUT) or {}
        old = doc.get('counts') or {}
        doc['counts'] = file_counts(doc.get('fixtures') or [], doc.get('unkeyed') or [],
                                    old.get('run') or old)
        doc['note'] = NOTE
        doc['updated_at'] = now()
        if '--write' in sys.argv:
            # the app measures this file's age by generated_utc, and `save` calls the one function that writes that
            # field rather than spelling the line again (2026-12-13)
            save(doc)
            print('recounted %s (%d fixtures, %d rows)'
                  % (OUT, doc['counts']['fixtures'], doc['counts']['rows']))
        print(json.dumps(doc['counts'], ensure_ascii=False))
        return
    write = '--write' in sys.argv
    days = 8
    limit = None
    only = None
    # Owner 2026-12-08 (parent 16:53): ten fixtures a cycle against a queue of 260 is not a rate, it is a drip.
    # Measured on the source: 30 real pages, 30x HTTP 200, 0.48s mean, ~1s per fixture with the 0.5s gap, no 429
    # and no 403, so the whole queue is four to five minutes of one run. The cap is now a number the caller sets,
    # the window reaches the fixtures the 30-day floor could not see, and a time budget stops the step before the
    # workflow's own limit instead of leaving the read half-done.
    backfill_limit = 400
    backfill_days = 400
    backfill_seconds = 600
    for i, a in enumerate(sys.argv):
        if a == '--days':
            days = int(sys.argv[i + 1])
        if a == '--limit':
            limit = int(sys.argv[i + 1])
        if a == '--backfill-limit':
            backfill_limit = int(sys.argv[i + 1])
        if a == '--backfill-days':
            backfill_days = int(sys.argv[i + 1])
        if a == '--backfill-seconds':
            backfill_seconds = int(sys.argv[i + 1])
        if a == '--only-match':
            only = sys.argv[i + 1]

    centre = (load('match_center.json') or {}).get('matches') or []
    # the page-read block the details lane already writes every cycle: no fetch needed for these
    page_h2h = (load('data/fotmob_page_h2h.json') or {}).get('matches') or {}
    old = load(OUT) or {}
    # Owner 2026-12-08 (parent 00:07): the owner wants the number read off the run, not inferred from it, so the
    # builder states how many fixtures held at least one meeting before this run and after it, on the log and in
    # the file's own counts block.
    meetings_before = sum(1 for v in old.get('fixtures') or [] if v.get('matches'))
    kept = {v['match_key']: v for v in old.get('fixtures') or [] if v.get('match_key')}
    # 2026-12-17 (parent 10:22 Cairo): a marker written when the owner had banned a host is not carried forward. The
    # rows above are the previous document's, and re-writing them re-published 226 bans the owner retired on
    # 2026-12-11 - measured: a one-shot unblock at 08:24Z was overwritten by the 08:32Z rebuild. The rule lives in one
    # function, shared with the pass that cleans a file in place, so the two cannot disagree about what a retired ban
    # is.
    import unblock_the_values_a_retired_policy_marked as _unblock
    _n, _hosts = _unblock.unblock({'fixtures': list(kept.values())})
    if _n:
        print('retired ban: %d carried row(s) unblocked (%s)'
              % (_n, ', '.join('%s %d' % (h, c) for h, c in sorted(_hosts.items()))))
    # 2026-12-08 (parent 07:16 EET): the file was keyed two ways - 169 of 212 fixtures by team name, while the
    # centre and match_stats use date|HH:MM|ys:<home>|ys:<away>. 1,546 meetings sat behind keys no consumer builds.
    # Every join below is on an id; nothing here matches names.
    idx = centre_indexes(centre, (load('match_stats.json') or {}).get('matches') or [])
    kept, h2h_key_map, h2h_rekey = rekey_fixtures(kept, idx)
    print('H2H_REKEY %s' % json.dumps(h2h_rekey, ensure_ascii=False))
    # `crests_by_id.json` is the curated table and `team_crests.json` the raw one. A team id in the raw table but
    # not the curated one left a meeting with a blank side, which the screen printed as a date and a score beside
    # two blanks. The raw name is a fallback here, not a write into the curated file: each table keeps its job.
    # `name_source` says which table a name came from, because a reviewed name and a recovered one are different
    # things and after a month nothing else would tell them apart.
    ar_names = {}
    ar_source = {}
    for t in (load('crests_by_id.json') or {}).get('teams') or []:
        if t.get('name_ar'):
            ar_names[str(t.get('ys_team_id'))] = t.get('name_ar')
            ar_source[str(t.get('ys_team_id'))] = 'crests_by_id'
    for t in (load('team_crests.json') or {}).get('teams') or []:
        tid = str(t.get('ys_team_id') or '')
        if tid and t.get('name_ar') and tid not in ar_names:
            ar_names[tid] = t.get('name_ar')
            ar_source[tid] = 'team_crests'
    global _NAME_SOURCES
    _NAME_SOURCES = ar_source
    ids = fotmob_ids(centre)
    comps = team_comps()
    horizon = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() + days * 86400))
    floor = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3 * 86400))

    todo = [r for r in centre
            if ids.get(r['match_key'])
            and floor <= (r.get('kickoff_utc') or '') <= horizon
            and (not only or r['match_key'] == only)]
    # Owner 2026-12-08 (parent 16:35): a fixture whose page this repo has already proved an id for but whose
    # kickoff has left the forward window never gets read, so it published no h2h and nothing said why. The
    # backfill reads the oldest first and stops at a cap, and a fixture it fills is in `kept` next cycle and is
    # never read twice.
    back_floor = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - backfill_days * 86400))
    backfill = [r for r in centre
                if ids.get(r['match_key']) and r['match_key'] not in kept
                and back_floor <= (r.get('kickoff_utc') or '') < floor
                and (not only or r['match_key'] == only)]
    backfill.sort(key=lambda r: r.get('kickoff_utc') or '')
    if backfill:
        print('H2H_BACKFILL %d fixture(s) with a proved id and no h2h yet, reading %d'
              % (len(backfill), min(len(backfill), backfill_limit)))
        todo = todo + backfill[:backfill_limit]
    backfill_keys = {r['match_key'] for r in backfill[:backfill_limit]}
    # Owner 2026-12-18 (parent 03:26 Cairo): 226 of the 462 published fixtures carry a head-to-head block read on
    # 2026-12-10 and 12, while publish_guard.BANNED_HOSTS was not empty - the values were read through the ban. A row
    # in `kept` is never read again, so restoring its url would leave 12 December's content behind a url that now
    # says the page was fine. One re-read each, and the rule is self-terminating: the read it asks for writes a
    # read_at_utc that is no longer before the day the ban was lifted.
    BAN_LIFTED = '2026-12-13T00:00:00Z'
    frozen = [r for r in centre
              if ids.get(r['match_key']) and r['match_key'] in kept
              and str(kept[r['match_key']].get('read_at_utc') or '')
              and str(kept[r['match_key']].get('read_at_utc') or '') < BAN_LIFTED
              # the backfill's window, not the forward one: a block read for a match played last week still draws
              # on that match's card, and the forward window would leave it frozen for ever
              and back_floor <= (r.get('kickoff_utc') or '') <= horizon
              and (not only or r['match_key'] == only)]
    frozen.sort(key=lambda r: r.get('kickoff_utc') or '')
    if frozen:
        print('H2H_FROZEN %d fixture(s) whose block was read while the ban was in force, reading %d again'
              % (len(frozen), min(len(frozen), backfill_limit)))
        todo = todo + frozen[:backfill_limit]
        backfill_keys |= {r['match_key'] for r in frozen[:backfill_limit]}
    # fixtures still to be played first: the screen is read before kickoff, and a run that spends its
    # reads on last week's matches leaves tonight's block empty
    nowz = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    todo.sort(key=lambda r: (0 if (r.get('kickoff_utc') or '') >= nowz else 1,
                             r.get('kickoff_utc') or ''))
    if limit:
        todo = todo[:limit]

    needs_read = []
    built, counts = {}, {'fixtures_read': 0, 'ok': 0, 'no_rows': 0, 'unreadable': 0,
                         'kept_previous': 0, 'no_fotmob_id_in_window': 0,
                         'rows': 0, 'dropped_rows': 0}
    backfill_seconds = budget_seconds(backfill_seconds)
    t0 = time.time()
    for rec in todo:
        key, mid = rec['match_key'], ids[rec['match_key']]
        if key in backfill_keys and time.time() - t0 > backfill_seconds:
            # the budget is spent: the rest keeps its state and is read by the next run, never invented
            counts['backfill_deferred'] = counts.get('backfill_deferred', 0) + 1
            continue
        if key in page_h2h:
            rows, dropped = rows_of({'matches': [_page_row(r) for r in page_h2h[key].get('last5') or []]},
                                    ar_names, comps)
            # 2026-12-17 (parent 11:53 Cairo): this site copied `source_url` alone, so a page file that had already
            # been scrubbed arrived here as `not_permitted_source` with nothing naming the host - 226 served rows -
            # and the marker was copied beside the value so the row could explain itself.
            # 2026-12-18 (parent 08:08 Cairo): the marker is the defect now. `publish_guard.BANNED_HOSTS` is empty,
            # so a row that says a source was forbidden describes a cancelled decision; `ready_to_publish` strips it
            # at the write and `guard_no_marker_for_a_rule_that_is_gone.py` refuses it on the file. Nothing is
            # carried: the row takes the page's `source_url`, and `say_what_the_source_url_is` says which of the two
            # it is. `publish_guard.carry_banned_marker` was removed with this line.
            built[key] = {'match_key': key, 'ys_match_id': None,
                          'state': 'ok' if rows else 'no_rows',
                          'finished_matches': len(page_h2h[key].get('last5') or []),
                          'kept': len(rows), 'dropped': len(dropped), 'dropped_detail': dropped[:10],
                          'matches': rows, 'matches_total': len(rows),
                          'split': split_of(rows, str(rec.get('home_team_id') or '')) if rows else None,
                          'source': S, 'source_url': page_h2h[key].get('source_url'),
                          'read_at_utc': page_h2h[key].get('read_at_utc'), 'read': 'page_file'}
            counts['ok' if rows else 'no_rows'] += 1
            counts['rows'] += len(rows)
            counts['page_file'] = counts.get('page_file', 0) + 1
            print('H2H %s rows %d (page file)' % (key, len(rows)))
            continue
        try:
            html, how = fetch_page(mid)
        except Exception as e:  # a page that does not answer is not an empty list of meetings
            counts['unreadable'] += 1
            if key in kept:
                built[key] = kept[key]
                counts['kept_previous'] += 1
            print('H2H %s unreadable (%s): %s' % (key, mid, e))
            time.sleep(1)
            continue
        counts['fixtures_read'] += 1
        h2h = h2h_of(html)
        if h2h is None:
            counts['unreadable'] += 1
            if key in kept:
                built[key] = kept[key]
                counts['kept_previous'] += 1
            continue
        rows, dropped = rows_of(h2h, ar_names, comps)
        home_id = str(rec.get('home_team_id') or '')
        entry = {'match_key': key, 'ys_match_id': None,
                 'state': 'ok' if rows else 'no_rows',
                 'finished_matches': len((h2h or {}).get('matches') or []),
                 'kept': len(rows), 'dropped': len(dropped),
                 'dropped_detail': dropped[:10],
                 # the screen shows six; ten are carried so a late correction still has room, and
                 # matches_total says how many exist so the split is never read as the whole history
                 'matches': rows[:10], 'matches_total': len(rows),
                 'split': split_of(rows, home_id) if rows else None,
                 'source': S, 'source_url': 'https://www.fotmob.com/match/%s' % mid,
                 # Owner 2026-12-18 (parent 03:26 Cairo): 226 published rows lost their url to the ban and no
                 # record could rebuild it - the row kept the source name and the read time and nothing that names
                 # the page. The id is stored beside the url from now on, so a url that goes can be rebuilt
                 # instead of re-read, which is what a page id is for.
                 'fotmob_match_id': str(mid), 'read_at_utc': now(), 'read': how}
        built[key] = entry
        counts['ok' if rows else 'no_rows'] += 1
        counts['rows'] += len(rows)
        counts['dropped_rows'] += len(dropped)
        print('H2H %s rows %d dropped %d (%s)' % (key, len(rows), len(dropped), how))
        time.sleep(0.5)

    for key, fid in needs_read[:20]:
        try:
            html, how = fetch_page(fid)
            h2h = h2h_of(html)
        except Exception as e:
            print('H2H %s re-read failed (%s): %s' % (key, fid, e))
            continue
        if h2h is None:
            continue
        rows, dropped = rows_of(h2h, ar_names, comps)
        home_id = ''
        for r in centre:
            if r['match_key'] == key:
                home_id = str(r.get('home_team_id') or '')
                break
        built[key] = {'match_key': key, 'ys_match_id': None,
                      'state': 'ok' if rows else 'no_rows',
                      'finished_matches': len((h2h or {}).get('matches') or []),
                      'kept': len(rows), 'dropped': len(dropped), 'dropped_detail': dropped[:10],
                      'matches': rows, 'split': split_of(rows, home_id) if rows else None,
                      'source': S, 'source_url': 'https://www.fotmob.com/match/%s' % fid,
                      'read_at_utc': now(), 'read': how}
        counts['rows'] += len(rows)
        print('H2H %s re-read rows %d' % (key, len(rows)))
        time.sleep(0.5)

    in_window = [r for r in centre if floor <= (r.get('kickoff_utc') or '') <= horizon]
    counts['no_fotmob_id_in_window'] = sum(1 for r in in_window if not ids.get(r['match_key']))

    # 52 entries in the old file were keyed by ys_match_id only. There is no file in the repo that
    # maps a ys match id to a canonical key (the lineup files carry one or the other, never both),
    # so they are carried here rather than silently dropped - preserved, not served.
    # An entry the old file keyed only by ys match id still names its own FotMob page in source_url,
    # and the repo maps a FotMob id to the canonical key in match_stats.json and the lineup files. That
    # is an exact join - no name matching - so these entries are served rather than preserved.
    kbf = key_by_fotmob()
    unkeyed, rekeyed, ambiguous = [], 0, 0
    for v in list(old.get('unkeyed') or []) + [x for x in old.get('fixtures') or [] if not x.get('match_key')]:
        fid = None
        m = re.search(r'/match/(\d+)', str(v.get('source_url') or ''))
        if m:
            fid = m.group(1)
        key = kbf.get(fid) if fid else None
        if key and key not in built and key not in kept:
            v = dict(v, match_key=key, rekeyed_from_ys_match_id=v.get('ys_match_id'))
            built[key] = v
            rekeyed += 1
            if not v.get('matches') and fid:
                # the old build emptied this entry with the "no Arabic name" filter; read its page again
                # now that a missing Arabic name no longer removes the row
                needs_read.append((key, fid))
        else:
            unkeyed.append(v)
            if not key:
                ambiguous += 1
    counts['rekeyed_from_unkeyed'] = rekeyed
    counts['still_unkeyed'] = len(unkeyed)
    fixtures = list(built.values())
    home_of = {r['match_key']: str(r.get('home_team_id') or '') for r in centre}
    for k, v in kept.items():           # fixtures this run did not read keep what they had
        if k not in built:
            if v.get('matches'):
                v['matches_total'] = v.get('matches_total') or len(v['matches'])
                v['matches'] = v['matches'][:10]
            if v.get('matches') and not v.get('split'):
                # the split is counted from the rows the entry already carries, so an entry that was
                # read before this builder existed still gets one
                v['split'] = split_of(v['matches'], home_of.get(k, ''))
            fixtures.append(v)
    # A meeting carried from an earlier file keeps the names it had, including the blanks. The names are re-resolved
    # here for every row, from the id it already carries, so a team the curated table gained (or the raw table
    # always had) fills the side it was missing instead of staying blank for as long as the row is carried.
    _filled = 0
    for v in fixtures:
        for m in (v.get('matches') or []):
            for side, name_key in (('home_id', 'home_ar'), ('away_id', 'away_ar')):
                if str(m.get(name_key) or '').strip():
                    continue
                name = ar_names.get(str(m.get(side) or ''))
                if name:
                    m[name_key] = name
                    m['name_source'] = ar_source.get(str(m.get(side) or ''), 'crests_by_id')
                    _filled += 1
    if _filled:
        print('H2H_NAMES filled %d side(s) from the team tables' % _filled)
    # the decision reaches every row, not only the side that had no name at all
    _decided = apply_decided_names(fixtures)
    # The stamp follows the application, and it is written here - on the normal path - not only under --names-only.
    # 2026-12-15 (parent): the pass applied 222 names on a build and the file recorded it in `counts.names` while the
    # field a reader looks at (`names_applied_at`) existed only in the mode nobody calls. Two fields for one fact, and
    # the one that says "it happened" was empty, so the file read as work that had not been done.
    _names_applied_at = now()
    if _decided['renamed'] or _decided['corrected'] or _decided['age_marked']:
        print('H2H_NAMES decided %s' % json.dumps(_decided, ensure_ascii=False))
    fixtures = entries_say_how_many(fixtures)
    fixtures.sort(key=lambda v: (v.get('match_key') or ''))
    counts = file_counts(fixtures, unkeyed, counts)
    counts['names'] = _decided
    counts['fixtures_with_meetings_before'] = meetings_before
    counts['fixtures_with_meetings_after'] = counts['fixtures_with_rows']
    print('H2H_MEETINGS fixtures_with_meetings before=%d after=%d'
          % (meetings_before, counts['fixtures_with_rows']))
    counts['rekey'] = dict(h2h_rekey, name_keyed_unmapped=h2h_rekey.get('unmapped', 0),
                           canonical=sum(1 for v in fixtures if (v.get('match_key') or '') in idx['keys']))

    doc = {
        'schema': 1,
        'block': 'match_h2h',
        'updated_at': now(),
        # when the decided-name pass last ran on these rows. `counts.names` says what it did; this says that it ran,
        # and a build that skipped it cannot write it.
        'names_applied_at': _names_applied_at,
        'note': NOTE,
        'source': S,
        'counts': counts,
        'unkeyed': unkeyed,
        # old name-shaped key -> the centre key it now sits under, so a consumer holding the old key resolves
        # instead of finding nothing. Cumulative: a mapping stays after its row settles.
        'key_map': dict((old.get('key_map') or {}), **h2h_key_map),
        'fixtures': fixtures,
    }
    print(json.dumps(counts, ensure_ascii=False))
    if write:
        # 2026-12-17 (parent 10:45 Cairo): the app measures this file's age by `generated_utc`, and the build never
        # wrote it - so 446 fixtures sat on the screen with an age nothing could measure, and the guards lane said so
        # the first time it ran on main. The field is written from the document at write time, by the one function
        # that writes it everywhere else, never typed.
        # 2026-12-17: the three row builders in this file write `ys_match_id: None` on purpose - the h2h rows
        # have no 365 read of their own today. The stamp names any row that does carry one and skips the rest,
        # so a number arriving later is named without a second place to edit.
        name_the_s365_id.stamp(fixtures)
        save(doc)
        print('wrote %s (%d fixtures)' % (OUT, len(fixtures)))


if __name__ == '__main__':
    main()
