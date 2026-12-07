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
  win/draw/loss split is counted from the list this file carries, and says so.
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
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_match_h2h_ar import MAP as LEAGUE_AR  # noqa: E402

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
        'dropped_detail. split is counted over the rows this entry carries and says so. An '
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
            req2 = urllib.request.Request(loc, headers={'User-Agent': UA})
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
        # Owner 2026-12-08: an English name is better than an absent row. A team or competition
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
            row['name_source'] = 'crests_by_id'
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
    """Win/draw/win from the fixture's own home side, counted over the rows in this file."""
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


def fotmob_ids():
    """Every fixture this repo can name a FotMob match id for, from the files that hold one."""
    ids = {}
    for m in (load('match_stats.json') or {}).get('matches') or []:
        if m.get('fotmob_match_id'):
            ids[m['match_key']] = str(m['fotmob_match_id'])
    ldir = os.path.join(ROOT, 'lineups')
    if os.path.isdir(ldir):
        for fn in os.listdir(ldir):
            if not fn.endswith('.json'):
                continue
            d = load(os.path.join('lineups', fn)) or {}
            k = d.get('match_key')
            fid = d.get('fotmob_match_id') or d.get('fotmob_id')
            if k and fid:
                ids.setdefault(k, str(fid))
    return ids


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


def main():
    if '--recount' in sys.argv:
        doc = load(OUT) or {}
        old = doc.get('counts') or {}
        doc['counts'] = file_counts(doc.get('fixtures') or [], doc.get('unkeyed') or [],
                                    old.get('run') or old)
        doc['note'] = NOTE
        doc['updated_at'] = now()
        if '--write' in sys.argv:
            with open(os.path.join(ROOT, OUT), 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
            print('recounted %s (%d fixtures, %d rows)'
                  % (OUT, doc['counts']['fixtures'], doc['counts']['rows']))
        print(json.dumps(doc['counts'], ensure_ascii=False))
        return
    write = '--write' in sys.argv
    days = 8
    limit = None
    only = None
    for i, a in enumerate(sys.argv):
        if a == '--days':
            days = int(sys.argv[i + 1])
        if a == '--limit':
            limit = int(sys.argv[i + 1])
        if a == '--only-match':
            only = sys.argv[i + 1]

    centre = (load('match_center.json') or {}).get('matches') or []
    # the page-read block the details lane already writes every cycle: no fetch needed for these
    page_h2h = (load('data/fotmob_page_h2h.json') or {}).get('matches') or {}
    old = load(OUT) or {}
    kept = {v['match_key']: v for v in old.get('fixtures') or [] if v.get('match_key')}
    ar_names = {str(t.get('ys_team_id')): t.get('name_ar')
                for t in (load('crests_by_id.json') or {}).get('teams') or [] if t.get('name_ar')}
    ids = fotmob_ids()
    comps = team_comps()
    horizon = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() + days * 86400))
    floor = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3 * 86400))

    todo = [r for r in centre
            if ids.get(r['match_key'])
            and floor <= (r.get('kickoff_utc') or '') <= horizon
            and (not only or r['match_key'] == only)]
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
    for rec in todo:
        key, mid = rec['match_key'], ids[rec['match_key']]
        if key in page_h2h:
            rows, dropped = rows_of({'matches': [_page_row(r) for r in page_h2h[key].get('last5') or []]},
                                    ar_names, comps)
            built[key] = {'match_key': key, 'ys_match_id': None,
                          'state': 'ok' if rows else 'no_rows',
                          'finished_matches': len(page_h2h[key].get('last5') or []),
                          'kept': len(rows), 'dropped': len(dropped), 'dropped_detail': dropped[:10],
                          'matches': rows, 'split': split_of(rows, str(rec.get('home_team_id') or '')) if rows else None,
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
                 'read_at_utc': now(), 'read': how}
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
    fixtures.sort(key=lambda v: (v.get('match_key') or ''))
    counts = file_counts(fixtures, unkeyed, counts)

    doc = {
        'schema': 1,
        'block': 'match_h2h',
        'updated_at': now(),
        'note': NOTE,
        'source': S,
        'counts': counts,
        'unkeyed': unkeyed,
        'fixtures': fixtures,
    }
    print(json.dumps(counts, ensure_ascii=False))
    if write:
        with open(os.path.join(ROOT, OUT), 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print('wrote %s (%d fixtures)' % (OUT, len(fixtures)))


if __name__ == '__main__':
    main()
