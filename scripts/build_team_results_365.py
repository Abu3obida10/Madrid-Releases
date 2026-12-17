#!/usr/bin/env python3
"""The past results the centre does not hold, read from 365scores once per cycle.

Why this exists (parent 2026-12-11 06:31): the centre starts at 2026-11-29, so a club whose fixture is in the
first week of the window has at most three finished matches behind it and `form` can never reach five. The
results are not missing from the source - 365scores answers them for a competition and for a club - they were
only never asked for outside the live window. This script asks, and writes the answer as a file the details
feed reads, so `form` counts matches the centre does not carry.

Two paths, both measured 2026-12-11 (network live, 307 requests, zero 429):
  competitions  /web/games/results/?...&competitions=<id>  - page one plus paging.previousPage. 51 requests for
                the 25 competitions the centre serves, and every one of them reached back past 2026-11-21.
  clubs         /web/games/results/?...&competitors=<id>   - one request per club still short of five matches.
                256 requests covered the 276 clubs that were short; a club that already has five is not asked.

What it will not do:
  * write a row without its source_url and read_at_utc - a match with no read time behind it is a claim;
  * store the same match twice: one row per game_id_365, and each club keeps the ids it appears in;
  * turn a missing score into a zero - an absent score is left out, and the row says what it does carry;
  * ask for a club that already has five matches: the request is spent on what is missing.

A partial file says so. When the source refuses (HTTP 403/429, or any failure after a request), the file is still
written, with `partial: true`, `requests_refused`, and one entry per refusal carrying its URL, its status and when
it was refused. A file that stopped at half its requests and looks complete is worse than no file: the reader takes
a short window for the whole one. The exit code is 2 in that case, so the step that would commit the file stops.

Exit 0 when the file was written whole, 2 when it was written partial.
Usage: build_team_results_365.py [--centre FILE|URL] [--out FILE] [--cache DIR] [--max-requests N]
                                 [--pace S] [--now ISO]
"""
import argparse
import collections
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

import fixture_match          # the repo's own club matcher: the alias table first, then words and characters
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
PUBLISHED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'team_results_365.json')
CENTRE_FILE = os.path.join(ROOT, 'match_center.json')
CANON = os.path.join(ROOT, 'data', 'competition_canonical.json')
OUT = os.path.join(ROOT, 'data', 'team_results_365.json')
Q = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sportTypeId=1'
BASE = 'https://webws.365scores.com/web/games/results/?'
FINISHED = 'انتهت'
FORM_TARGET = 5
# A name becomes a club on a fixture, never on a score. Measured 2026-12-11: similarity alone at 0.80 handed
# ساحل العاج (the Ivory Coast national team) to العلا at 0.92 and ماخاداهوندا to إستريلا دا أمادورا at 0.92 - two
# wrong clubs' form in one file, which is worse than none. So a pair is taken from the fixture both files describe:
# the same competition, a kickoff inside KICK_WINDOW_MIN, and both names on that one game. That is the rule the
# alias table itself was built with. A name no fixture confirms is listed in `unmatched` and its block is left out.
KICK_WINDOW_MIN = 45
WINDOW_START = '2026-11-29'      # the centre's own first day: everything before it is what this file adds


def get(url, cache=None, pace=1.2):
    """(payload, read_at) - one request, or the cached answer when --cache holds it."""
    key = None
    if cache:
        key = os.path.join(cache, ''.join(c if c.isalnum() else '_' for c in url)[-160:] + '.json')
        if os.path.exists(key):
            with open(key, encoding='utf-8') as fh:
                d = json.load(fh)
            return d.get('_payload'), d.get('_read_at_utc')
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=25) as r:
        body = r.read().decode('utf-8')
    payload = json.loads(body)
    read_at = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    if cache:
        with open(key, 'w', encoding='utf-8') as fh:
            json.dump({'_payload': payload, '_read_at_utc': read_at, '_url': url}, fh, ensure_ascii=False)
    if pace:
        time.sleep(pace)
    return payload, read_at


def games_of(payload):
    return (payload or {}).get('games') or []


def kickoff_utc(start_time):
    """The kickoff in UTC. 365 answers `startTime` in the requested timezone with its offset ("...+02:00"), so the
    offset is applied, never dropped: measured 2026-12-11, `startTime[:19]+'Z'` put every Cairo kickoff two hours
    late and no centre fixture could ever be paired with its game."""
    if not start_time:
        return None
    try:
        t = dt.datetime.fromisoformat(start_time)
    except ValueError:
        return None
    if t.tzinfo is None:
        return None                      # no offset is not a UTC time; the row is left without a kickoff
    return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def row_of(g, comp_id=None):
    home = g.get('homeCompetitor') or {}
    away = g.get('awayCompetitor') or {}
    rec = {'game_id_365': g.get('id')}
    if kickoff_utc(g.get('startTime')):
        rec['kickoff_utc'] = kickoff_utc(g.get('startTime'))
    if g.get('roundNum') is not None:
        rec['round_num'] = g['roundNum']
    if g.get('statusText'):
        rec['status_text'] = g['statusText']
    if comp_id is not None:
        rec['c365_id'] = int(comp_id)
    rec['home'] = {k: v for k, v in {'id_365': home.get('id'), 'name_ar': home.get('name')}.items() if v is not None}
    rec['away'] = {k: v for k, v in {'id_365': away.get('id'), 'name_ar': away.get('name')}.items() if v is not None}
    if home.get('score') is not None:
        rec['score_home'] = home.get('score')
    if away.get('score') is not None:
        rec['score_away'] = away.get('score')
    return {k: v for k, v in rec.items() if v is not None}


def competitions_of(centre, canon):
    """[(c365_id, [names the centre uses])] - every competition the centre serves that has an id."""
    names = collections.Counter()
    for r in centre.get('matches') or []:
        nm = r.get('competition_full_ar') or r.get('competition_ar')
        if nm:
            names[nm] += 1
    by_name = {}
    for e in canon.get('competitions') or []:
        if not e.get('c365_id'):
            continue
        by_name[e['name_ar']] = e['c365_id']
        for a in e.get('aliases') or []:
            by_name[a] = e['c365_id']
    out = collections.OrderedDict()
    for nm, _n in names.most_common():
        cid = by_name.get(nm)
        if cid:
            out.setdefault(str(cid), []).append(nm)
    return list(out.items())


def pairs_from_fixtures(centre, games, comp_ids):
    """{the centre's name: the 365 name} from the fixture both files describe - never from a name score.

    One game, one competition, a kickoff inside KICK_WINDOW_MIN, and both names on that same game: that is the
    evidence. A fixture two games could explain is left alone, and a name already documented is never overwritten.
    """
    def when(r):
        v = r.get('kickoff_utc') or ''
        try:
            return dt.datetime.strptime(v[:16], '%Y-%m-%dT%H:%M')
        except ValueError:
            return None

    by_comp = collections.defaultdict(list)
    for r in games.values():
        t = when(r)
        if t is not None:
            by_comp[r.get('c365_id')].append((t, r))
    out = {}
    for row in centre.get('matches') or []:
        comp = comp_ids.get(row.get('competition_full_ar') or row.get('competition_ar'))
        t = when(row)
        if not comp or t is None:
            continue
        ours_h, ours_a = row.get('home_ar'), row.get('away_ar')
        if not ours_h or not ours_a:
            continue
        hits = []
        for t2, g in by_comp.get(int(comp), []):
            if abs((t2 - t).total_seconds()) > KICK_WINDOW_MIN * 60:
                continue
            h = (g.get('home') or {}).get('name_ar')
            aw = (g.get('away') or {}).get('name_ar')
            if not h or not aw:
                continue
            straight = fixture_match.team_sim(ours_h, h) >= 0.80 and fixture_match.team_sim(ours_a, aw) >= 0.80
            crossed = fixture_match.team_sim(ours_h, aw) >= 0.80 and fixture_match.team_sim(ours_a, h) >= 0.80
            if straight:
                hits.append((ours_h, h, ours_a, aw))
            elif crossed:
                hits.append((ours_h, aw, ours_a, h))
        if len(hits) == 1:
            for ours, theirs in ((hits[0][0], hits[0][1]), (hits[0][2], hits[0][3])):
                out.setdefault(ours, theirs)
    return out


def have_form(centre, games, target=FORM_TARGET):
    """{club name: finished matches available before the centre's first day} - the centre's own rows count too."""
    by_id = collections.defaultdict(set)
    for gid, r in games.items():
        if r.get('status_text') != FINISHED or (r.get('kickoff_utc') or '')[:10] >= WINDOW_START:
            continue
        for side in ('home', 'away'):
            tid = (r.get(side) or {}).get('id_365')
            if tid:
                by_id[tid].add(gid)
    centre_rows = collections.Counter()
    for r in centre.get('matches') or []:
        if r.get('state') == 'finished' or (r.get('status') or '') in ('finished', FINISHED):
            for k in ('home_ar', 'away_ar'):
                if r.get(k):
                    centre_rows[r[k]] += 1
    return by_id, centre_rows


def carry_teams_the_centre_no_longer_has(teams, published_path):
    """A team the centre no longer carries keeps the row it was published with. Returns how many were carried.

    Owner 2026-12-17 (parent 08:58 EET). Measured on refresh-match-details #639: 283 team rows on origin/main, 238 in
    the build, 45 gone - every one a team whose fixtures had left the centre's window. A finished result is history;
    the centre's window moving past it does not make it stop existing, and a screen that shows the last five meetings
    goes blank for a fixture whose team lost its row. A team the centre does carry is rebuilt from the centre.
    """
    try:
        with open(published_path, encoding='utf-8') as fh:
            published = json.load(fh).get('teams') or []
    except (OSError, ValueError):
        return 0
    built = {t.get('id_365') for t in teams}
    carried = 0
    for row in published:
        tid = row.get('id_365') if isinstance(row, dict) else None
        if tid and tid not in built:
            teams.append(row)
            carried += 1
    return carried


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=CENTRE_FILE)
    # The default is a scratch path, not the repository: an output that lands in the tree by default
    # dirties it for every caller who does not name one, and a run that writes where it was not asked
    # looks exactly like a run that published (parent 2026-12-13). The lane names the path it publishes.
    ap.add_argument('--out', default=os.path.join(tempfile.gettempdir(), 'team_results_365.json'))
    # Owner 2026-12-17 (parent 08:58 EET): a finished match is history and does not stop existing when the centre's
    # window moves past it. Measured on refresh-match-details #639: 283 team rows on origin/main, 238 in the build,
    # 45 gone - every one a team whose fixtures had left the centre. The published file is read first and a team the
    # centre no longer carries keeps its row exactly as written; a team the centre does carry is rebuilt (centre wins).
    ap.add_argument('--published', default=PUBLISHED_FILE,
                    help='the file this build starts from: a team the centre no longer carries keeps its row')
    ap.add_argument('--cache', default=None, help='directory of cached responses; a request already there is not made again')
    ap.add_argument('--max-requests', type=int, default=400)
    ap.add_argument('--pace', type=float, default=1.2, help='seconds between requests')
    ap.add_argument('--now', default=None)
    a = ap.parse_args(argv)

    with open(a.centre, encoding='utf-8') as fh:
        centre = json.load(fh)
    with open(CANON, encoding='utf-8') as fh:
        canon = json.load(fh)

    requests_made = 0
    refused = None
    refusals = []
    games = {}
    comps = []
    comp_ids = {}
    team_files = {}
    for cid, names in competitions_of(centre, canon):
        for nm in names:
            comp_ids[nm] = cid
        entry = {'c365_id': int(cid), 'competition_ar': names[0], 'names_ar': names,
                 'source_url': BASE + Q + '&competitions=' + cid, 'pages_read': 0}
        url = entry['source_url']
        try:
            payload, read_at = get(url, a.cache, a.pace)
            requests_made += 1
        except urllib.error.HTTPError as e:
            refusals.append({'url': url, 'http_status': e.code,
                             'at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             'scope': 'competition', 'c365_id': int(cid)})
            break
        except Exception as e:                                    # a timeout is a refusal too, and it is named
            refusals.append({'url': url, 'error': type(e).__name__,
                             'at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             'scope': 'competition', 'c365_id': int(cid)})
            break
        entry['read_at_utc'] = read_at
        entry['pages_read'] = 1
        got = games_of(payload)
        prev = ((payload or {}).get('paging') or {}).get('previousPage')
        if prev and requests_made < a.max_requests:
            prev_url = prev if prev.startswith('http') else 'https://webws.365scores.com' + prev
            try:
                payload2, _ = get(prev_url, a.cache, a.pace)
                requests_made += 1
                entry['pages_read'] = 2
                got += games_of(payload2)
            except urllib.error.HTTPError as e:
                refusals.append({'url': prev_url, 'http_status': e.code,
                                 'at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                                 'scope': 'competition_page', 'c365_id': int(cid)})
                break
        for g in got:
            gid = g.get('id')
            if gid is None or str(gid) in games:
                continue
            games[str(gid)] = row_of(g, cid)
        entry['games_returned'] = sum(1 for g in got if g.get('id') is not None)
        if not got:
            entry['absence_reason_ar'] = ('365 رجّع صفر ماتش لهذه المسابقة؛ الملف يسجّل الصفر ولا يخترع صفوفًا')
        comps.append(entry)
    # who is still short, by the centre's own count plus what the competition pages already brought
    by_id, centre_rows = have_form(centre, games)
    name_to_id = {}
    for gid, r in games.items():
        for side in ('home', 'away'):
            s = r.get(side) or {}
            if s.get('name_ar') and s.get('id_365'):
                name_to_id.setdefault(s['name_ar'], s['id_365'])
    centre_names = []
    for r in centre.get('matches') or []:
        for k in ('home_ar', 'away_ar'):
            nm = r.get(k)
            if nm and nm not in centre_names:
                centre_names.append(nm)
    pairs = pairs_from_fixtures(centre, games, comp_ids)
    for ours, theirs in pairs.items():
        if ours not in name_to_id and theirs in name_to_id:
            name_to_id[ours] = name_to_id[theirs]
    unmatched = []
    for nm in centre_names:
        if nm in name_to_id:
            continue
        best, score = None, 0.0
        for cand in name_to_id:
            sc = fixture_match.team_sim(nm, cand)
            if sc > score:
                best, score = cand, sc
        unmatched.append({'team_ar': nm, 'best_365': best, 'similarity': round(score, 2)})
    short = []
    for r in centre.get('matches') or []:
        for k in ('home_ar', 'away_ar'):
            nm = r.get(k)
            if not nm or nm in [s['team_ar'] for s in short]:
                continue
            tid = name_to_id.get(nm)
            if tid is None:
                continue
            if len(by_id.get(tid, ())) + centre_rows.get(nm, 0) < FORM_TARGET:
                short.append({'team_ar': nm, 'id_365': tid})

    teams = []
    for t in short:
        if requests_made >= a.max_requests:
            break
        url = BASE + Q + '&competitors=' + str(t['id_365'])
        try:
            payload, read_at = get(url, a.cache, a.pace)
            requests_made += 1
        except urllib.error.HTTPError as e:
            refusals.append({'url': url, 'http_status': e.code,
                             'at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             'scope': 'team', 'team_ar': t['team_ar'], 'id_365': t['id_365']})
            break
        except Exception as e:
            refusals.append({'url': url, 'error': type(e).__name__,
                             'at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             'scope': 'team', 'team_ar': t['team_ar'], 'id_365': t['id_365']})
            break
        got = games_of(payload)
        ids = []
        for g in got:
            gid = g.get('id')
            if gid is None:
                continue
            ids.append(gid)
            if str(gid) not in games:
                games[str(gid)] = row_of(g)
        teams.append({'id_365': t['id_365'], 'team_ar': t['team_ar'], 'source_url': url,
                      'read_at_utc': read_at, 'game_ids': list(dict.fromkeys(ids))})
    kicks = sorted((r.get('kickoff_utc') or '')[:10] for r in games.values() if r.get('kickoff_utc'))
    teams_carried = carry_teams_the_centre_no_longer_has(teams, a.published)
    doc = {
        'schema': 'team-results-365/2',
        'note': ('نتايج 365 السابقة: مسار المسابقات (صفحة أولى + previousPage) لكل مسابقة في المركز، ومسار الفرق '
                 'لكل فريق ناقص عن خمس نتايج. الماتش الواحد بيتخزن مرة واحدة بـgame_id_365، وكل فريق بيسجّل ids '
                 'ماتشاته. الغياب بيتسجّل بسبب، والسكور الغايب بيتشال مش بيتصفّر.'),
        'read_at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'network': 'live',
        'partial': bool(refusals),
        'requests_refused': len(refusals),
        'refusals': refusals,
        'teams_requested': len(short),
        'teams_skipped_no_365_id': [u['team_ar'] for u in unmatched],
        'unmatched': unmatched,
        'request_count': {'competitions': sum(c['pages_read'] for c in comps), 'teams': len(teams),
                          'total': requests_made},
        'sources': {'competitions': BASE + Q + '&competitions=<id>',
                    'teams': BASE + Q + '&competitors=<id_365>'},
        'window': {'from': kicks[0] if kicks else None, 'to': kicks[-1] if kicks else None},
        'counts': {'competitions': len(comps),
                   'competitions_with_games': sum(1 for c in comps if c.get('games_returned')),
                   'teams': len(teams),
                   'games': len(games),
                   'finished': sum(1 for r in games.values() if r.get('status_text') == FINISHED)},
        'competitions': comps,
        'teams': sorted(teams, key=lambda t: -len(t.get('game_ids') or [])),
        'games': games,
    }
    doc['counts']['teams_carried'] = teams_carried
    with open(a.out, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, separators=(',', ':'))
    print('wrote %s | %d bytes | requests %d | games %d | finished %d | teams %d | partial %s'
          % (a.out, os.path.getsize(a.out), requests_made, len(games),
             doc['counts']['finished'], len(teams), bool(refusals)))
    if refusals:
        sys.stderr.write('build_team_results_365: %d request(s) refused, the file says partial - do not publish it '
                         'as a whole day\n' % len(refusals))
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
