#!/usr/bin/env python3
"""Read ESPN's public Summary API for the fixtures the published centre already carries.

Why this exists (parent 2026-12-13 00:27): the launcher shows a stadium and, for some fixtures, a lineup, and
neither has a second source it can be checked against. ESPN answers 200 with a venue (name, city, country) and,
once a match is under way, both XIs with formation, shirt number, position and substitutions. The hard part is
not the read: it is knowing which ESPN event is our fixture, because ESPN keys fixtures by its own event id and
prints team names in Latin while the centre prints them in Arabic.

How a fixture is bound to an ESPN event - two steps, both refused when they are not exact:
  1. learn names. For every competition whose ESPN league code is known, take the fixtures whose kickoff matches
     exactly one ESPN event in that league (same UTC date, kickoff within KICKOFF_TOLERANCE_MIN, and the same
     score when both sides say the match is over). A pair of team names is learned only when that event is the
     only candidate for the fixture AND the fixture is the only candidate for the event. A name that would map
     to two ESPN teams is dropped, not decided between.
  2. match by name. A fixture is bound only when both of its teams resolve to the ESPN team ids of the same
     event, and that event is within the kickoff tolerance. An event claimed by two fixtures is dropped from
     both: the guard is a fixture that refused, never a fixture that guessed.

What it writes (five files, all under data/, all rebuilt from scratch each run):
  data/espn_event_map.json    match_key -> espn_event_id, with the evidence that bound it, the ESPN page URL
                              and the read time.
  data/espn_match_source.json the venue and the two lineups for every bound fixture, each row with its ESPN
                              page URL and read time. A field ESPN did not return is null, never filled.
  data/espn_team_alias.json   the name pairs learned in step 1, one row per team, with the fixture that taught
                              it. This file is the input to the next run and is extended, never recomputed:
                              a learned name that a later run contradicts is reported and kept out.
  data/espn_coverage.json     every centre fixture this source does not serve, with its state written on the row:
                              source_not_covering (ESPN has no league for that competition, so no read here will
                              ever fill it and another source has to) or mapping_gap (ESPN lists the competition
                              and our binding did not prove both team names). The Egyptian league is the first
                              case: ESPN's 220-league list carries no egy.* code at all.
  data/espn_pending_bindings.json  fixtures bound only through a pattern-learned name with no played fixture to
                              confirm them, kept out of the main map until a name check confirms them.

What it will not do:
  * touch match_center.json, or any file this lane does not own;
  * bind a fixture on one team name, on a kickoff alone, or on a score alone;
  * write a venue or a lineup with no page URL and read time behind it;
  * carry ESPN's broadcasts[] - those are the American rights holders (Paramount+, ESPN+, ESPN Deportes), and
    the channel column on the match screen is the Arabic one; adding them would put the wrong channel on screen;
  * fill a referee from here: ESPN's soccer officials are empty (see docs/sources-and-consumers.md), and this
    lane writes officials only when ESPN returns them;
  * overwrite a score the centre carries when the two sources disagree - the disagreement is written onto the
    row as score_conflict with both values and both read times, and our row is left exactly as it was.

Writer: scripts/fetch_espn_summary.py. Reader: none in the launcher yet (state internal until a screen reads it).
Usage: fetch_espn_summary.py [--centre URL|FILE] [--cache DIR] [--out-map FILE] [--out-source FILE]
                             [--alias FILE] [--now ISO] [--max-summaries N]
Exit 0 when the centre was readable, 2 when it was not (nothing written).
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
CENTRE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_center.json'
CENTRE_FILE = os.path.join(ROOT, 'match_center.json')
OUT_MAP = os.path.join(ROOT, 'data', 'espn_event_map.json')
OUT_SOURCE = os.path.join(ROOT, 'data', 'espn_match_source.json')
OUT_PENDING = os.path.join(ROOT, 'data', 'espn_pending_bindings.json')
OUT_COVERAGE = os.path.join(ROOT, 'data', 'espn_coverage.json')
ALIAS = os.path.join(ROOT, 'data', 'espn_team_alias.json')

SCOREBOARD = 'https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard?dates={month}'
SUMMARY = 'https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/summary?event={event}'
UA = 'Madrid-Releases/espn-summary (+https://github.com/Abu3obida10/Madrid-Releases)'

# One row per competition in the centre. A competition missing here is one ESPN does not carry under a code we
# have verified, and it is reported as uncovered rather than mapped onto a league that merely looks close.
# The Egyptian league is not in ESPN's 220-league list at all (no egy.* slug), so it is absent on purpose.
LEAGUE_BY_COMPETITION = {
    'الدوري الإنجليزي': 'eng.1',
    'دوري الدرجة الأولى الإنجليزي': 'eng.2',
    'كأس الرابطة الإنجليزية': 'eng.league_cup',
    'كأس الاتحاد الإنجليزي': 'eng.fa',
    'الدوري الإيطالي': 'ita.1',
    'كأس إيطاليا': 'ita.coppa_italia',
    'كأس السوبر الإيطالي': 'ita.super_cup',
    'الدوري الإسباني': 'esp.1',
    'كأس ملك إسبانيا': 'esp.copa_del_rey',
    'الدوري الألماني': 'ger.1',
    'كأس ألمانيا': 'ger.dfb_pokal',
    'الدوري الفرنسي': 'fra.1',
    'دوري روشن السعودي': 'ksa.1',
    'دوري أبطال أوروبا': 'uefa.champions',
    'الدوري الأوروبي': 'uefa.europa',
    'دوري المؤتمر الأوروبي': 'uefa.europa.conf',
    'دوري أبطال أفريقيا': 'caf.champions',
    'كأس الكونفيدرالية': 'caf.confed',
    'دوري أبطال آسيا للنخبة': 'afc.champions',
    'دوري أبطال آسيا 2': 'afc.cup',
    'كأس العالم تحت 17 سنة': 'fifa.world.u17',
    # a friendly is not one league on ESPN: an international friendly sits in fifa.friendly and a club friendly in
    # club.friendly, and our centre prints both as مباراة ودية. Both codes are tried, and a fixture binds only when
    # both team names match inside one of them.
    'مباراة ودية': ('fifa.friendly', 'club.friendly'),
}

# Why a competition has no ESPN league at all, written on the row so a card can say the source does not cover this
# competition instead of looking like a read that failed. The Egyptian line is the one that matters: ESPN's own
# league list carries 220 competitions and not one of them is Egyptian, so no Egyptian fixture will ever take a
# lineup from this source.
NO_LEAGUE_WHY = {
    'الدوري المصري': 'ESPN carries no Egyptian league: its own league list has 220 competitions and no egy.* code',
    'كأس الرابطة المصرية': 'ESPN carries no Egyptian league or Egyptian cup: no egy.* code in its 220-league list',
    'كأس مصر': 'ESPN carries no Egyptian league or Egyptian cup: no egy.* code in its 220-league list',
    'كأس السوبر السعودي': 'ESPN carries no Saudi Super Cup, and lists no event for this fixture under any league',
}

KICKOFF_TOLERANCE_MIN = 180


def leagues_for(competition_ar):
    """The ESPN league codes a competition may sit under, as a tuple."""
    value = LEAGUE_BY_COMPETITION.get(competition_ar)
    if not value:
        return ()
    return tuple(value) if isinstance(value, (list, tuple)) else (value,)


def now_utc(explicit=None):
    if explicit:
        return dt.datetime.fromisoformat(explicit.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_ts(text):
    if not text:
        return None
    return dt.datetime.fromisoformat(text.replace('Z', '+00:00'))


def fetch_json(url, cache_dir, label):
    """One GET, cached by label so a second run over the same window costs nothing."""
    path = os.path.join(cache_dir, label + '.json')
    if os.path.exists(path) and os.path.getsize(path) > 2:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=40) as r:
        body = r.read()
    with open(path, 'wb') as f:
        f.write(body)
    return json.loads(body)


def load_centre(centre):
    if centre and os.path.exists(centre):
        with open(centre, encoding='utf-8') as f:
            return json.load(f), os.path.abspath(centre)
    url = centre or CENTRE_URL
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read()), url


def months_between(first_date, last_date):
    a = dt.date.fromisoformat(first_date)
    b = dt.date.fromisoformat(last_date)
    out = []
    while a <= b:
        out.append('%04d%02d' % (a.year, a.month))
        a = (a.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    return out


def espn_events(centre, cache_dir, now):
    """Every event ESPN lists for the centre's date window, one row per event, with its read time."""
    matches = centre.get('matches') or []
    dates = sorted(m['date'] for m in matches if m.get('date'))
    if not dates:
        return [], {}
    months = months_between(dates[0], dates[-1])
    leagues = sorted({code for comp in LEAGUE_BY_COMPETITION.values()
                      for code in (comp if isinstance(comp, (list, tuple)) else (comp,))})
    events = []
    read_at = {}
    jobs = [(league, month) for league in leagues for month in months]
    def read_one(job):
        league, month = job
        url = SCOREBOARD.format(league=league, month=month)
        try:
            return job, url, fetch_json(url, cache_dir, 'sb_%s_%s' % (league, month))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            print('scoreboard %s %s failed: %s' % (league, month, exc))
            return job, url, None
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        fetched = list(pool.map(read_one, jobs))
    for (league, month), url, data in fetched:
        if data is None:
            continue
        label = 'sb_%s_%s' % (league, month)
        read_at[label] = iso(now)
        for e in data.get('events') or []:
            comp = (e.get('competitions') or [{}])[0]
            sides = {c.get('homeAway'): c for c in comp.get('competitors') or []}
            if 'home' not in sides or 'away' not in sides:
                continue
            events.append({
                'id': str(e.get('id')),
                'league': league,
                'date': e.get('date'),
                'completed': bool(((e.get('status') or {}).get('type') or {}).get('completed')),
                'home_id': str(sides['home']['team']['id']),
                'home': sides['home']['team'].get('displayName'),
                'away_id': str(sides['away']['team']['id']),
                'away': sides['away']['team'].get('displayName'),
                'home_score': sides['home'].get('score'),
                'away_score': sides['away'].get('score'),
                'read_at_utc': read_at[label],
                'source_url': url,
            })
    # the same event can be listed under two league codes; keep the first row per id
    seen = {}
    for e in events:
        seen.setdefault(e['id'], e)
    return list(seen.values()), read_at


def score_of(match):
    if match.get('status') == 'finished' and match.get('score_home') is not None:
        return (match.get('score_home'), match.get('score_away'))
    return None


def espn_score(event):
    try:
        return (int(event['home_score']), int(event['away_score']))
    except (TypeError, ValueError, KeyError):
        return None


def load_alias(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    return {row['team_ar']: row for row in data.get('rows') or []}


def learn_aliases(matches, by_league, known):
    """Bind names only where the kickoff, and the score when both say the match is over, leave one candidate."""
    learned = {}
    claims = {}
    for match in matches:
        codes = leagues_for(match.get('competition_ar'))
        kickoff = parse_ts(match.get('kickoff_utc'))
        if not codes or not kickoff:
            continue
        candidates = []
        for e in [x for code in codes for x in by_league.get(code, [])]:
            when = parse_ts(e['date'])
            if not when or abs((when - kickoff).total_seconds()) > KICKOFF_TOLERANCE_MIN * 60:
                continue
            mine = score_of(match)
            if mine is not None and e['completed'] and espn_score(e) != mine:
                continue
            candidates.append(e)
        if len(candidates) != 1:
            continue
        event = candidates[0]
        claims.setdefault(event['id'], []).append(match['match_key'])
        learned.setdefault(match['match_key'], event)
    out = {}
    for match_key, event in learned.items():
        if len(claims.get(event['id'], [])) != 1:
            continue  # two of our fixtures wanted the same event: neither is evidence
        match = next(m for m in matches if m['match_key'] == match_key)
        for side_ar, side_espn, side_id in (('home_ar', 'home', 'home_id'), ('away_ar', 'away', 'away_id')):
            name = match.get(side_ar)
            if not name:
                continue
            row = {'team_ar': name, 'espn_team_id': event[side_id], 'espn_name': event[side_espn],
                   'league': event['league'], 'learned_from': match_key,
                   'method': 'kickoff+score' if score_of(match) is not None else 'kickoff',
                   'read_at_utc': event['read_at_utc'], 'source_url': event['source_url']}
            prev = known.get(name)
            if prev and str(prev['espn_team_id']) != str(row['espn_team_id']):
                print('alias conflict for %s: kept %s, refused %s' % (name, prev['espn_team_id'], row['espn_team_id']))
                continue
            out[name] = row
    return out


def learn_by_pattern(matches, by_league, alias):
    """Last resort for a team the kickoff rule could not teach: its own fixture pattern.

    A round that kicks off all at once leaves no unique kickoff, but a team's own season is still a shape: the
    dates it played and whether it was home or away. A team is learned here only when that shape is contained in
    exactly one ESPN team's shape in the same league, that ESPN team has no other candidate on our side, and the
    team has at least two fixtures to have a shape at all. Every binding this rule produces is then re-checked
    against the score, and the name is dropped when a finished fixture disagrees - the rule proposes, the score
    decides.
    """
    candidates = {}
    for league in sorted({code for m in matches for code in leagues_for(m.get('competition_ar'))}):
        ours = [m for m in matches if league in leagues_for(m.get('competition_ar'))]
        if not ours:
            continue
        our_shape = {}
        espn_shape = {}
        for m in ours:
            day = (m.get('kickoff_utc') or m.get('date') or '')[:10]
            our_shape.setdefault(m.get('home_ar'), []).append((day, 'H'))
            our_shape.setdefault(m.get('away_ar'), []).append((day, 'A'))
        for e in by_league.get(league, []):
            day = (e.get('date') or '')[:10]
            espn_shape.setdefault((e['home_id'], e['home']), []).append((day, 'H'))
            espn_shape.setdefault((e['away_id'], e['away']), []).append((day, 'A'))
        hits = {}
        for name, shape in our_shape.items():
            if name in alias or len(shape) < 2:
                continue
            want = {}
            for key in shape:
                want[key] = want.get(key, 0) + 1
            found = []
            for team_key, espn in espn_shape.items():
                have = {}
                for key in espn:
                    have[key] = have.get(key, 0) + 1
                if all(have.get(k, 0) >= v for k, v in want.items()):
                    found.append(team_key)
            if len(found) == 1:
                hits[name] = found[0]
        reverse = {}
        for name, team_key in hits.items():
            reverse.setdefault(team_key, []).append(name)
        for name, team_key in hits.items():
            if len(reverse[team_key]) != 1:
                continue
            candidates[name] = {'team_ar': name, 'espn_team_id': team_key[0], 'espn_name': team_key[1],
                                'league': league, 'learned_from': 'fixture pattern in %s' % league,
                                'method': 'date+home/away pattern', 'read_at_utc': None, 'source_url': None}
    return candidates


def bind_fixtures(matches, by_league, alias):
    """Bind a fixture only when both teams resolve and exactly one event carries both, inside the tolerance."""
    bound = {}
    for match in matches:
        codes = leagues_for(match.get('competition_ar'))
        if not codes:
            continue
        home = alias.get(match.get('home_ar'))
        away = alias.get(match.get('away_ar'))
        if not home or not away:
            continue
        kickoff = parse_ts(match.get('kickoff_utc'))
        hits = []
        for e in [x for code in codes for x in by_league.get(code, [])]:
            if str(e['home_id']) != str(home['espn_team_id']) or str(e['away_id']) != str(away['espn_team_id']):
                continue
            when = parse_ts(e['date'])
            if kickoff:
                if not when or abs((when - kickoff).total_seconds()) > KICKOFF_TOLERANCE_MIN * 60:
                    continue
            elif when and when.date().isoformat() != match.get('date'):
                continue
            hits.append(e)
        if len(hits) == 1:
            bound[match['match_key']] = hits[0]
    counts = {}
    for event in bound.values():
        counts[event['id']] = counts.get(event['id'], 0) + 1
    return {k: v for k, v in bound.items() if counts[v['id']] == 1}


def venue_of(summary):
    info = summary.get('gameInfo') or {}
    venue = info.get('venue') or {}
    if not venue.get('fullName'):
        return None
    addr = venue.get('address') or {}
    city = addr.get('city')
    # ESPN's city field is not always a city: 15 rows carry a stadium name there ("King Fahd International
    # Stadium" next to venues called Al-Awwal Park and Kingdom Arena), and one carries a town the ground is not
    # in (Signal Iduna Park, Dortmund, printed as Aue). The value is kept as ESPN's own claim and marked, so a
    # reader can tell a city from a field that is not one.
    suspect = bool(city and re.search(r'\b(Stadium|Arena|Park|Stadion|Stade|Estadio|Field|Ground|Pitch)\b',
                                      city, re.I))
    return {
        'name_latin': venue.get('fullName'),
        'city_latin': city,
        'city_suspect': suspect,
        'country_latin': addr.get('country'),
        'espn_venue_id': str(venue.get('id')) if venue.get('id') else None,
    }


def side_of(roster):
    players = roster.get('roster') or []
    starters = [p for p in players if p.get('starter')]
    if len(starters) != 11:
        return None
    def row(p):
        pos = p.get('position') or {}
        athlete = p.get('athlete') or {}
        return {
            'name_latin': athlete.get('displayName') or athlete.get('fullName'),
            'athlete_id': str(athlete.get('id')) if athlete.get('id') else None,
            'jersey': p.get('jersey'),
            'position': pos.get('abbreviation'),
            'starter': True,
            'subbed_in': bool(p.get('subbedIn')),
            'subbed_out': bool(p.get('subbedOut')),
        }
    bench = [row(p) for p in players if not p.get('starter')]
    return {'formation': roster.get('formation'), 'starters': [row(p) for p in starters],
            'bench_count': len(bench), 'bench': bench}


def lineups_of(summary):
    rosters = summary.get('rosters') or []
    if len(rosters) < 2:
        return None
    sides = {}
    for r in rosters:
        home_away = r.get('homeAway')
        if home_away not in ('home', 'away'):
            continue
        side = side_of(r)
        if side:
            sides[home_away] = side
    if 'home' not in sides or 'away' not in sides:
        return None
    return sides


def officials_of(summary):
    """ESPN returns no soccer officials today: 14 events over 10 leagues answered 200 with count 0, while the same
    endpoint on an NFL event returned 7. The field is read and written anyway, so the day ESPN starts carrying a
    referee this lane carries it too without a second change."""
    info = summary.get('gameInfo') or {}
    rows = []
    for o in info.get('officials') or summary.get('officials') or []:
        name = o.get('displayName') or o.get('fullName')
        if not name:
            continue
        position = o.get('position')
        role = position.get('name') if isinstance(position, dict) else (position or o.get('role'))
        rows.append({'name_latin': name, 'role': role})
    return rows or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=None, help='centre JSON: a local file or a URL (default: the served centre)')
    ap.add_argument('--cache', default=os.path.join(os.environ.get('TMPDIR', '/tmp'), 'espn_cache'))
    ap.add_argument('--out-map', default=OUT_MAP)
    ap.add_argument('--out-source', default=OUT_SOURCE)
    ap.add_argument('--out-pending', default=OUT_PENDING)
    ap.add_argument('--out-coverage', default=OUT_COVERAGE)
    ap.add_argument('--alias', default=ALIAS)
    ap.add_argument('--now', default=None, help='read time to stamp (default: now)')
    ap.add_argument('--max-summaries', type=int, default=None, help='cap the summaries read in one run')
    args = ap.parse_args()

    os.makedirs(args.cache, exist_ok=True)
    now = now_utc(args.now)
    try:
        centre, centre_from = load_centre(args.centre)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        print('centre unreadable: %s' % exc)
        return 2
    matches = centre.get('matches') or []
    if not matches:
        print('centre carried no matches; nothing written')
        return 2

    events, _ = espn_events(centre, args.cache, now)
    by_league = {}
    for e in events:
        by_league.setdefault(e['league'], []).append(e)

    known = load_alias(args.alias)
    fresh = learn_aliases(matches, by_league, known)
    alias = dict(known)
    alias.update(fresh)
    bound = bind_fixtures(matches, by_league, alias)

    # The pattern rule proposes, the score decides. A team learned from the shape of its own season enters the
    # main map only when at least one of its fixtures is confirmed by the score; its other fixtures then inherit a
    # name that has been confirmed somewhere. A team with no score confirmation at all - a single fixture that has
    # not been played - goes to the pending file instead. Owner 2026-12-13 (parent): a bigger number on an
    # unconfirmed row is not worth it.
    proposed = learn_by_pattern(matches, by_league, alias)
    confirmed, unconfirmed, pending_rows = {}, {}, []
    if proposed:
        trial_alias = dict(alias)
        trial_alias.update(proposed)
        trial = bind_fixtures(matches, by_league, trial_alias)
        for name, row in proposed.items():
            used_by = [k for k, e in trial.items()
                       if str(e['home_id']) == str(row['espn_team_id']) or str(e['away_id']) == str(row['espn_team_id'])]
            if not used_by:
                continue
            row['read_at_utc'] = iso(now)
            row['source_url'] = 'derived from the ESPN scoreboards read this run'
            agrees = False
            disagrees = False
            for match_key in used_by:
                match = next(m for m in matches if m['match_key'] == match_key)
                mine, theirs = score_of(match), espn_score(trial[match_key])
                if mine is not None and trial[match_key]['completed'] and theirs is not None:
                    if mine == theirs:
                        agrees = True
                    else:
                        disagrees = True
            if disagrees:
                print('pattern name %s refused: a finished fixture disagrees on the score' % name)
            elif agrees:
                confirmed[name] = row
                print('pattern name %s confirmed by the score (%s)' % (name, row['league']))
            else:
                unconfirmed[name] = row
    if confirmed:
        alias.update(confirmed)
        fresh.update(confirmed)
        bound = bind_fixtures(matches, by_league, alias)
    if unconfirmed:
        pending_alias = dict(alias)
        pending_alias.update(unconfirmed)
        for match_key, event in sorted(bind_fixtures(matches, by_league, pending_alias).items()):
            if match_key in bound:
                continue
            match = next(m for m in matches if m['match_key'] == match_key)
            mine, theirs = score_of(match), espn_score(event)
            pending_rows.append({
                'match_key': match_key,
                'espn_event_id': event['id'],
                'league': event['league'],
                'competition_ar': match.get('competition_ar'),
                'espn_home': event['home'],
                'espn_away': event['away'],
                'espn_kickoff_utc': event['date'],
                'our_score': list(mine) if mine else None,
                'espn_score': list(theirs) if theirs else None,
                'score_verified': False,
                'learned_team_ar': [name for name, row in unconfirmed.items()
                                    if str(row['espn_team_id']) in (str(event['home_id']), str(event['away_id']))],
                'why_pending': ('bound from a team learned by its fixture pattern, with no fixture yet played to '
                                'confirm it; kept out of the main map until a name check confirms it'),
                'source_url': SUMMARY.format(league=event['league'], event=event['id']),
                'read_at_utc': iso(now),
            })
        for name, row in unconfirmed.items():
            print('pending: %s -> %s (%s)' % (name, row['espn_name'], row['league']))

    map_rows = []
    source_rows = []
    conflicts = []
    by_key = {m['match_key']: m for m in matches}
    todo = sorted(bound.items())
    if args.max_summaries is not None:
        todo = todo[:args.max_summaries]
    def read_summary(item):
        match_key, event = item
        url = SUMMARY.format(league=event['league'], event=event['id'])
        try:
            return match_key, event, url, fetch_json(url, args.cache, 'sum_%s' % event['id'])
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            print('summary %s failed: %s' % (event['id'], exc))
            return match_key, event, url, None
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        read_rows = list(pool.map(read_summary, todo))
    for match_key, event, url, summary in read_rows:
        if summary is None:
            continue
        match = by_key[match_key]
        read_at = iso(now)
        mine, theirs = score_of(match), espn_score(event)
        conflict = None
        if mine is not None and event['completed'] and theirs is not None and mine != theirs:
            conflict = {
                'centre': {'score': list(mine), 'source': match.get('source_url') or 'match_center.json',
                           'read_at_utc': match.get('read_at_utc')},
                'espn': {'score': list(theirs), 'source_url': url, 'read_at_utc': read_at},
                'note': 'two sources disagree; our row is left as it was and neither value is picked',
            }
            conflicts.append(match_key)
        map_rows.append({
            'match_key': match_key,
            'espn_event_id': event['id'],
            'league': event['league'],
            'espn_home': event['home'],
            'espn_away': event['away'],
            'espn_home_id': event['home_id'],
            'espn_away_id': event['away_id'],
            'espn_kickoff_utc': event['date'],
            'matched_by': 'both team names + kickoff' if match.get('kickoff_utc') else 'both team names + date',
            'source_url': url,
            'read_at_utc': read_at,
        })
        source_rows.append({
            'match_key': match_key,
            'espn_event_id': event['id'],
            'competition_ar': match.get('competition_ar'),
            'league': event['league'],
            'venue': venue_of(summary),
            'lineups': lineups_of(summary),
            'officials': officials_of(summary),
            'score_conflict': conflict,
            'source_url': url,
            'read_at_utc': read_at,
        })

    # Every centre fixture this source does not serve gets a written state, so a card can say why instead of
    # looking like a read that failed. Two states, and they mean different things:
    #   source_not_covering - ESPN has no league for this competition (or no event for this fixture at all), so no
    #                         read here will ever fill it and another source has to;
    #   mapping_gap         - ESPN does list this competition, and our binding did not prove both team names.
    coverage_rows = []
    for match in matches:
        if match['match_key'] in bound:
            continue
        competition = match.get('competition_ar')
        codes = leagues_for(competition)
        if not codes:
            state = 'source_not_covering'
            why = NO_LEAGUE_WHY.get(competition, 'ESPN carries no league for this competition')
        else:
            state = 'mapping_gap'
            why = ('ESPN lists %s but no event matched both team names inside the kickoff tolerance'
                   % '/'.join(codes))
        coverage_rows.append({
            'match_key': match['match_key'],
            'competition_ar': competition,
            'league': '/'.join(codes) if codes else None,
            'state': state,
            'source': 'espn',
            'why': why,
            'checked_at': iso(now),
        })

    alias_rows = sorted(alias.values(), key=lambda r: (r['league'], r['team_ar']))
    payloads = [
        (args.out_map, {
            'schema': 'espn-event-map/1',
            'note': ('One row per centre fixture bound to an ESPN event. Bound only when both team names resolve to '
                     'the ESPN team ids of the same event inside the kickoff tolerance; an event claimed twice is '
                     'dropped from both. source_url is the ESPN page the row was read from and read_at_utc is when.'),
            'centre': centre_from,
            'centre_updated_at': centre.get('updated_at'),
            'built_at': iso(now),
            'counts': {'centre_matches': len(matches), 'bound': len(map_rows),
                       'unbound': len(matches) - len(map_rows)},
            'rows': map_rows,
        }),
        (args.out_source, {
            'schema': 'espn-match-source/1',
            'note': ('ESPN Summary read for every bound fixture: venue (Latin name, city, country), both lineups '
                     'when ESPN carries them, officials only when ESPN returns them. A field ESPN did not return is '
                     'null. ESPN broadcasts[] is deliberately not carried: those are the American rights holders and '
                     'the channel column on the match screen is the Arabic one.'),
            'centre': centre_from,
            'built_at': iso(now),
            'counts': {
                'rows': len(source_rows),
                'with_venue': sum(1 for r in source_rows if r['venue']),
                'with_city_suspect': sum(1 for r in source_rows if r['venue'] and r['venue'].get('city_suspect')),
                'with_both_lineups': sum(1 for r in source_rows if r['lineups']),
                'with_officials': sum(1 for r in source_rows if r['officials']),
                'score_conflicts': len(conflicts),
            },
            'score_conflict_keys': conflicts,
            'rows': source_rows,
        }),
        (args.out_coverage, {
            'schema': 'espn-coverage/1',
            'note': ('One row per centre fixture ESPN does not serve, with the state written on it. '
                     'source_not_covering means ESPN has no league for that competition (or no event for that '
                     'fixture at all) and no read here will ever fill it; mapping_gap means ESPN lists the '
                     'competition and our binding did not prove both team names. A fixture that is bound appears '
                     'in espn_event_map.json and not here.'),
            'source': 'espn',
            'built_at': iso(now),
            'counts': {
                'centre_matches': len(matches),
                'covered': len(bound),
                'rows': len(coverage_rows),
                'source_not_covering': sum(1 for r in coverage_rows if r['state'] == 'source_not_covering'),
                'mapping_gap': sum(1 for r in coverage_rows if r['state'] == 'mapping_gap'),
            },
            'by_competition': {
                comp: {'total': sum(1 for m in matches if m.get('competition_ar') == comp),
                       'covered': sum(1 for m in matches if m.get('competition_ar') == comp
                                      and m['match_key'] in bound),
                       'state': ('covered' if all(m['match_key'] in bound for m in matches
                                                  if m.get('competition_ar') == comp)
                                 else ('source_not_covering' if not leagues_for(comp) else 'mapping_gap'))}
                for comp in sorted({m.get('competition_ar') for m in matches})
            },
            'rows': coverage_rows,
        }),
        (args.out_pending, {
            'schema': 'espn-pending-bindings/1',
            'note': ('Fixtures a pattern-learned team name binds, kept out of the main map. A pattern name is learned '
                     'from the shape of a team\'s own season (which days it played, home or away) when a round kicks '
                     'off all at once, so no unique kickoff proves the binding. Each row says whether the score '
                     'confirmed it; a row that is not score-verified waits for a name check and is not read by '
                     'anything else.'),
            'built_at': iso(now),
            'counts': {'rows': len(pending_rows),
                       'score_verified': sum(1 for r in pending_rows if r['score_verified'])},
            'rows': pending_rows,
        }),
        (args.alias, {
            'schema': 'espn-team-alias/1',
            'note': ('Arabic team name -> ESPN team id, learned only from a fixture whose kickoff (and score, when '
                     'both sides say the match is over) left exactly one ESPN event, and where no second fixture of '
                     'ours wanted the same event. A name that would map to two ESPN teams is left out and printed, '
                     'never decided between. Extended, never recomputed.'),
            'built_at': iso(now),
            'counts': {'rows': len(alias_rows), 'learned_this_run': len(fresh)},
            'rows': alias_rows,
        }),
    ]
    # A run that read less than half of what the last run bound is a bad read, not a smaller window: the old files
    # stay exactly as they were, so a failed hour never empties a published source.
    previous = 0
    if os.path.exists(args.out_map):
        try:
            with open(args.out_map, encoding='utf-8') as f:
                previous = len(json.load(f).get('rows') or [])
        except (OSError, ValueError):
            previous = 0
    if map_rows and previous and len(map_rows) < previous // 2:
        print('refused: %d bindings against %d in the file already there; nothing written' % (len(map_rows), previous))
        return 3
    if not map_rows:
        print('refused: no fixture bound this run; nothing written')
        return 3

    for path, payload in payloads:
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=False)
            f.write('\n')
        print('wrote %s (%d rows)' % (path, len(payload.get('rows') or [])))
    print('bound %d of %d centre fixtures; %d score conflicts' % (len(map_rows), len(matches), len(conflicts)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
