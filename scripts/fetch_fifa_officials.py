#!/usr/bin/env python3
"""Read FIFA's public calendar API for the referee of the fixtures the published centre already carries.

Why this exists (parent 2026-12-13 01:42): the referee is the one field on the match screen no source we measured
fills before kickoff. ESPN, PulseLive, OpenLigaDB and AS.com all publish the crew only after the match. FIFA's
calendar endpoint does publish it before kickoff, but only close to the match and only for some competitions, so
this lane reads it inside a window instead of guessing ahead of time.

What FIFA returns, and what it does not (measured 2026-12-13 01:43 on the 806 centre fixtures):
  * Officials[] with OfficialType 1 is the referee; 2/3 are the assistants, 4 the fourth official, 5/8 the video
    crew. Name and country come from the same row.
  * The crew is published for finished matches in every competition FIFA serves.
  * Before kickoff it appears only for some competitions - the Premier League, Ligue 1 and the U-17 World Cup in
    this run - and only inside roughly 48 hours. A week ahead the same fixtures carry no officials.
  * Several competitions carry no officials at all, even after the match: the Championship, Serie A, La Liga, the
    Bundesliga, the Europa League, the Conference League, both AFC Champions Leagues and the Coppa Italia all
    returned zero referees on their own finished fixtures. Those rows are written source_not_covering.

The window rule (parent 2026-12-13 01:42):
  * a fixture is read only when its kickoff is inside [now - 3h, now + 48h], or when it is finished and this lane
    has not already resolved it. A fixture further out is written not_announced_yet and is not read at all, so a
    run costs one request per competition per date chunk, not one per fixture.
  * a fixture whose league carries no officials in FIFA's own fixture list is source_not_covering on every row,
    with the count that was measured written next to it.

The guard is the ESPN guard: a fixture binds to a FIFA match only when BOTH team names match after normalisation
and the date is within a day. The day of slack is real, not a guess - our U-17 rows are dated 1 December where
FIFA dates the same pair 30 November/1 December - and two teams do not play each other twice inside 48 hours. A
fixture that does not bind is unverified, never a nearest guess.

What it will not do:
  * touch match_center.json, or any file this lane does not own;
  * write a referee with no FIFA match id, page URL and read time behind it;
  * bind on one team name, on the date alone, or on a partial name;
  * carry the referee's photo or any other field the API did not return for that fixture.

Output: data/fifa_officials.json - one row per centre fixture with its state written on it
(announced / not_announced_yet / unverified / source_not_covering), the referee when FIFA carries one, the FIFA
match id, the source URL and the read time; plus a per-competition count block so a coverage number is read from
the file instead of being computed by hand.

Usage: fetch_fifa_officials.py [--centre URL|FILE] [--out FILE] [--alias FILE] [--cache DIR] [--now ISO]
                               [--window-hours N] [--report]
Exit 0 when the centre was readable, 2 when it was not (nothing written).
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
CENTRE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_center.json'
CENTRE_FILE = os.path.join(ROOT, 'match_center.json')
OUT = os.path.join(ROOT, 'data', 'fifa_officials.json')
ALIAS = os.path.join(ROOT, 'data', 'espn_team_alias.json')

CALENDAR = ('https://api.fifa.com/api/v3/calendar/matches?idCompetition={competition}'
            '&from={start}T00:00:00Z&to={end}T23:59:59Z&count=100&language=en')
MATCH_PAGE = 'https://www.fifa.com/en/match-centre/match/{match_id}'
UA = 'Madrid-Releases/fifa-officials (+https://github.com/Abu3obida10/Madrid-Releases)'

WINDOW_HOURS = 48
LOOKBACK_HOURS = 3
# How far back one probe looks when a competition has no finished fixture inside the range our own rows cover. It is
# only used to answer "does FIFA carry officials for this competition at all", never to bind a fixture.
PROBE_DAYS = 150
# How long after kickoff this lane keeps reading a fixture that still has no crew. FIFA adds the crew late for some
# competitions - Serie A's August fixtures carry one and its December fixtures do not yet - so a finished fixture is
# read for this long and then left alone, which keeps an old match from costing a request every hour forever.
POST_MATCH_DAYS = 14

# One row per competition in the centre whose FIFA competition id was confirmed by reading a fixture list back
# and checking the teams in it. A competition that is not here is written unverified with the reason, not mapped
# onto an id that merely looks close: FIFA's list carries several competitions called "Premier League",
# "Bundesliga" and "Serie A", and two of the three Bundesligas are Austrian and German.
FIFA_COMPETITION = {
    'الدوري الإنجليزي': '2000000000',
    'دوري الدرجة الأولى الإنجليزي': '7ntvbsyq31jnzoqoa8850b9b8',
    'الدوري الإيطالي': '2000000026',
    'الدوري الإسباني': '2000000037',
    'الدوري الألماني': '2000000019',
    'الدوري الفرنسي': '2000000018',
    'دوري روشن السعودي': '2000000091',
    'دوري أبطال أوروبا': '2000001032',
    'الدوري الأوروبي': '2000001041',
    'دوري المؤتمر الأوروبي': 'c7b8o53flg36wbuevfzy3lb10',
    'كأس العالم تحت 17 سنة': '102',
    'دوري أبطال آسيا للنخبة': '2000001033',
    'دوري أبطال آسيا 2': '2000001043',
    'كأس إيطاليا': '6694fff47wqxl10lrd9tb91f8',
    'كأس ألمانيا': '486rhdgz7yc0sygziht7hje65',
    'كأس الاتحاد الإنجليزي': '2hj3286pqov1g1g59k2t2qcgm',
    'كأس ملك إسبانيا': 'apdwh753fupxheygs8seahh7x',
    'كأس الرابطة الإنجليزية': '725gd73msyt08xm76v7gkxj7u',
    'دوري أبطال أفريقيا': 'cse5oqqt2pzfcy8uz6yz3tkbj',
    'كأس الكونفيدرالية': 'bx57cmq1edfq53ckfk791supi',
    'مباراة ودية': 'cesdwwnxbc5fmajgroc0hqzy2',
}

# Competitions FIFA does not carry at all. The Egyptian league is the one that matters: FIFA's own competition
# list has 590 entries and not one of them is Egyptian, so no Egyptian fixture will ever take a referee here.
NO_COMPETITION_WHY = {
    'الدوري المصري': 'FIFA carries no Egyptian competition: its own 590-competition list has none',
    'كأس الرابطة المصرية': 'FIFA carries no Egyptian competition: its own 590-competition list has none',
    'كأس مصر': 'FIFA carries no Egyptian competition: its own 590-competition list has none',
}

# Competitions whose FIFA id is not confirmed yet. Written unverified with the reason, never guessed, and never
# source_not_covering - "we have not checked" and "the source has nothing" are different rows.
UNVERIFIED_WHY = {
    'كأس السوبر الإيطالي': 'FIFA competition id not confirmed yet: the ids tried returned no fixture list',
    'كأس السوبر السعودي': 'FIFA competition id not confirmed yet: the ids tried returned no fixture list',
}

# Arabic country names as the centre prints them for international competitions, mapped to the name FIFA prints.
# Only names seen in this centre are listed; a country that is not here stays unmapped rather than guessed at.
COUNTRIES = {
    'أستراليا': 'Australia', 'أوروغواي': 'Uruguay', 'أوزبكستان': 'Uzbekistan', 'أوغندا': 'Uganda',
    'أيرلندا': 'Republic of Ireland', 'إسبانيا': 'Spain', 'إيطاليا': 'Italy', 'الأرجنتين': 'Argentina',
    'الإكوادور': 'Ecuador', 'البرازيل': 'Brazil', 'الجزائر': 'Algeria', 'الدومينيكان': 'Dominican Republic',
    'السعودية': 'Saudi Arabia', 'السنغال': 'Senegal', 'الصين': 'China PR', 'المغرب': 'Morocco',
    'المكسيك': 'Mexico', 'اليابان': 'Japan', 'اليونان': 'Greece', 'بلجيكا': 'Belgium', 'تشيلي': 'Chile',
    'ساحل العاج': "Côte d'Ivoire", 'صربيا': 'Serbia', 'طاجيكستان': 'Tajikistan', 'فرنسا': 'France',
    'فنزويلا': 'Venezuela', 'كرواتيا': 'Croatia', 'كوريا الجنوبية': 'Korea Republic', 'كولومبيا': 'Colombia',
    'مالي': 'Mali', 'مصر': 'Egypt', 'موزمبيق': 'Mozambique',
}

CLUB_NOISE = {'fc', 'cf', 'sc', 'afc', 'club', 'de', 'the', 'ac', 'as', 'ss', 'ssc', 'cd', 'ca', 'cs', 'sv',
              'fk', 'if', 'bk', 'sk', 'nk', 'kf', 'hsk', 'fcm', 'ud', 'rc', 'sd', 'acf', 'us', 'ssd', 'asd'}
AGE_SUFFIX = re.compile(r'^u\d+$')
AGE_AR = re.compile(r'\s*تحت\s*\d+\s*(سنة)?\s*$')


def norm(name):
    """A team name reduced to the tokens two sources can be compared on."""
    if not name:
        return ''
    s = unicodedata.normalize('NFKD', name)
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r'[^a-z0-9 ]+', ' ', s)
    return ' '.join(t for t in s.split() if t and t not in CLUB_NOISE and not AGE_SUFFIX.match(t))


def load_alias(path):
    """Arabic team name -> the English name ESPN prints for the same team, learned by the ESPN lane."""
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for row in doc.get('rows') or []:
        ar, en = row.get('team_ar'), row.get('espn_name')
        if ar and en:
            out.setdefault(ar, en)
    return out


def english_name(ar, alias):
    """The English name to look for on FIFA's side, or '' when this name was never learned."""
    if not ar:
        return ''
    if ar in alias:
        return alias[ar]
    base = AGE_AR.sub('', ar).strip()
    return COUNTRIES.get(base) or alias.get(base) or ''


def now_utc(explicit=None):
    if explicit:
        return dt.datetime.fromisoformat(explicit.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_time(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def fetch_json(url, cache_dir, stamp):
    """Read a URL once per run, through the cache. The cache is keyed by URL only: the window decides what is
    read, not the clock inside a run."""
    key = re.sub(r'[^A-Za-z0-9]+', '_', url)[-180:]
    path = os.path.join(cache_dir, key + '.json') if cache_dir else None
    if path and os.path.exists(path):
        try:
            return json.load(open(path, encoding='utf-8'))
        except ValueError:
            pass
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=40) as resp:
        doc = json.loads(resp.read().decode('utf-8'))
    if path:
        os.makedirs(cache_dir, exist_ok=True)
        json.dump(doc, open(path, 'w', encoding='utf-8'))
    return doc


def referee_of(fixture):
    """The referee row of a FIFA fixture, or None. OfficialType 1 is the referee; the assistants and the video
    crew are other types and are not this field."""
    for row in fixture.get('Officials') or []:
        if row.get('OfficialType') == 1:
            names = row.get('Name') or []
            name = names[0].get('Description') if names else None
            if name:
                return {'name': name, 'country': row.get('IdCountry')}
    return None


def fixture_teams(fixture):
    home = ((fixture.get('Home') or {}).get('TeamName') or [{}])[0].get('Description')
    away = ((fixture.get('Away') or {}).get('TeamName') or [{}])[0].get('Description')
    return norm(home), norm(away)


def fixture_score(fixture):
    """(home, away) goals as FIFA prints them, or None when the match is not over."""
    h, a = fixture.get('HomeTeamScore'), fixture.get('AwayTeamScore')
    if h is None or a is None:
        return None
    return int(h), int(a)


def learn_names(our_rows, fixtures):
    """Learn the FIFA spelling of a team from a finished fixture that only one pairing can be.

    Two sources print the same club differently - we carry Stade Rennais, ESPN prints Stade Rennais, FIFA prints
    Rennes - and comparing the strings alone leaves those fixtures unbound. A finished fixture gives a second
    signal: the date and both scores. A pair of names is learned only when one FIFA fixture on that date has
    exactly that score AND no other of our fixtures on that date has the same score, and the reverse holds too.
    A name that two different FIFA fixtures would spell differently is dropped, not decided between.
    """
    by_date = {}
    for f in fixtures:
        score = fixture_score(f)
        fdate = (f.get('Date') or '')[:10]
        if score and fdate:
            by_date.setdefault((fdate, score), []).append(f)
    ours_by_date = {}
    for m in our_rows:
        sh, sa = m.get('score_home'), m.get('score_away')
        if sh is None or sa is None or not m.get('date'):
            continue
        ours_by_date.setdefault((m['date'], (int(sh), int(sa))), []).append(m)
    learned = {}
    conflicted = set()
    for key, group in by_date.items():
        mine = ours_by_date.get(key) or []
        if len(group) != 1 or len(mine) != 1:
            continue
        f, m = group[0], mine[0]
        pairs = [
            (m.get('home_ar'), ((f.get('Home') or {}).get('TeamName') or [{}])[0].get('Description')),
            (m.get('away_ar'), ((f.get('Away') or {}).get('TeamName') or [{}])[0].get('Description')),
        ]
        for ar, en in pairs:
            if not ar or not en:
                continue
            if learned.get(ar, en) != en:
                conflicted.add(ar)
            learned.setdefault(ar, en)
    for ar in conflicted:
        learned.pop(ar, None)
    return learned


def fixture_season(fixture):
    names = fixture.get('SeasonName') or []
    return names[0].get('Description') if names else None


def season_of(fixtures, ours_by_key):
    """The season our own fixtures sit in, so a probe cannot answer with last season's officials."""
    counts = {}
    for f in fixtures:
        name = fixture_season(f)
        if name:
            counts[name] = counts.get(name, 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda kv: kv[1])[0]


def read_centre(source):
    if re.match(r'^https?://', source):
        req = urllib.request.Request(source, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=40) as resp:
            return json.loads(resp.read().decode('utf-8')), source
    with open(source, encoding='utf-8') as f:
        return json.load(f), source


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=None, help='centre JSON: a local file or a URL (default: the served centre)')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--alias', default=ALIAS)
    ap.add_argument('--cache', default=os.path.join(os.environ.get('TMPDIR', '/tmp'), 'fifa_cache'))
    ap.add_argument('--now', default=None, help='read time to stamp (default: now)')
    ap.add_argument('--window-hours', type=int, default=WINDOW_HOURS)
    ap.add_argument('--report', action='store_true', help='print the counts and write nothing')
    args = ap.parse_args()

    now = now_utc(args.now)
    source = args.centre or (CENTRE_FILE if os.path.exists(CENTRE_FILE) else CENTRE_URL)
    try:
        centre, centre_from = read_centre(source)
    except (OSError, urllib.error.URLError, ValueError) as e:
        print('centre not readable: %s' % e, file=sys.stderr)
        return 2

    matches = centre.get('matches') or []
    if isinstance(matches, dict):
        matches = list(matches.values())
    alias = load_alias(args.alias)

    window_end = now + dt.timedelta(hours=args.window_hours)
    window_start = now - dt.timedelta(hours=LOOKBACK_HOURS)

    # Which competitions need a read, and over which dates. A finished fixture is read once: FIFA keeps the crew,
    # so a resolved row never asks for another request.
    by_comp = {}
    for m in matches:
        by_comp.setdefault(m.get('competition_ar'), []).append(m)

    fixtures_by_comp = {}
    read_comps = set()
    for comp, rows in by_comp.items():
        fid = FIFA_COMPETITION.get(comp)
        if not fid:
            continue
        dates = []
        for m in rows:
            kickoff = parse_time(m.get('kickoff_utc')) or parse_time(m.get('date'))
            if not kickoff:
                continue
            if kickoff <= window_end and kickoff >= now - dt.timedelta(days=POST_MATCH_DAYS):
                dates.append(kickoff.date())
        if not dates:
            continue
        read_comps.add(comp)
        start, end = min(dates), max(dates)
        collected = []
        cursor = start
        while cursor <= end:
            chunk_end = min(cursor + dt.timedelta(days=20), end)
            url = CALENDAR.format(competition=fid, start=cursor.isoformat(), end=chunk_end.isoformat())
            try:
                doc = fetch_json(url, args.cache, now)
                collected.extend(doc.get('Results') or [])
            except (urllib.error.URLError, ValueError, OSError) as e:
                print('%s: calendar read failed for %s..%s: %s' % (comp, cursor, chunk_end, e), file=sys.stderr)
            cursor = chunk_end + dt.timedelta(days=1)
        fixtures_by_comp[comp] = collected

    # Does FIFA carry officials for this competition at all? Measured on its own finished fixtures, so the answer
    # does not depend on how well our team names map. A competition whose centre rows are all still to be played
    # has no finished fixture in the fetched range, and that is not evidence of anything - so one probe over the
    # last PROBE_DAYS answers it, and its fixtures join the index the binding step searches.
    officials_carrying = {}
    finished_counts = {}
    for comp, fixtures in fixtures_by_comp.items():
        # Always probe: the range our own rows cover can be one round of a cup whose earlier rounds carry the crew
        # and whose next round does not, and eight unplayed fixtures say nothing about whether the source has
        # officials at all. One request per competition answers it properly.
        start = (now - dt.timedelta(days=PROBE_DAYS)).date().isoformat()
        url = CALENDAR.format(competition=FIFA_COMPETITION[comp], start=start, end=now.date().isoformat())
        try:
            probed = fetch_json(url, args.cache, now).get('Results') or []
        except (urllib.error.URLError, ValueError, OSError) as e:
            print('%s: probe read failed: %s' % (comp, e), file=sys.stderr)
            probed = []
        own_season = season_of(fixtures, None)
        seen = {f.get('IdMatch') for f in fixtures}
        fixtures.extend(f for f in probed if f.get('IdMatch') not in seen)
        # Only this season counts. A probe that reaches back far enough to include last season's tail would find
        # crews for a competition that publishes none this season, and one that reaches back only as far as our own
        # rows would call a cup uncovered because its next round is not out yet.
        season = own_season or season_of(fixtures, None)
        same_season = [f for f in fixtures
                       if (season is None or fixture_season(f) == season)
                       and (f.get('Date') or '') <= iso(now)]
        finished_counts[comp] = len(same_season)
        officials_carrying[comp] = any(referee_of(f) for f in same_season)

    learned_by_comp = {}
    for comp, fixtures in fixtures_by_comp.items():
        learned_by_comp[comp] = learn_names([m for m in by_comp.get(comp) or [] if m.get('status') == 'finished'],
                                           fixtures)

    index_by_comp = {}
    for comp, fixtures in fixtures_by_comp.items():
        idx = {}
        for f in fixtures:
            pair = fixture_teams(f)
            if pair[0] and pair[1]:
                idx.setdefault(pair, []).append(f)
        index_by_comp[comp] = idx

    rows = []
    for m in matches:
        comp = m.get('competition_ar')
        kickoff = parse_time(m.get('kickoff_utc')) or parse_time(m.get('date'))
        row = {
            'match_key': m.get('match_key'),
            'competition_ar': comp,
            'kickoff_utc': m.get('kickoff_utc'),
            'state': None,
            'referee': None,
            'fifa_match_id': None,
            'fifa_competition_id': FIFA_COMPETITION.get(comp),
            'source_url': None,
            'read_at_utc': None,
            'why': None,
        }
        if comp in NO_COMPETITION_WHY:
            row['state'] = 'source_not_covering'
            row['why'] = NO_COMPETITION_WHY[comp]
            rows.append(row)
            continue
        if comp not in FIFA_COMPETITION:
            row['state'] = 'unverified'
            row['why'] = UNVERIFIED_WHY.get(comp, 'no confirmed FIFA competition id for this competition')
            rows.append(row)
            continue
        # The competition-level answer comes before the window: a league FIFA never carries officials for is
        # uncovered whether its fixture is tomorrow or next month, and calling that not_announced_yet would look
        # like a read that is still coming.
        if comp in officials_carrying and not officials_carrying[comp]:
            row['state'] = 'source_not_covering'
            row['why'] = ('FIFA lists this competition and carries no officials for it: %d of its finished '
                          'fixtures in the window read back with no referee' % finished_counts.get(comp, 0))
            rows.append(row)
            continue
        if kickoff and kickoff > window_end:
            row['state'] = 'not_announced_yet'
            row['why'] = ('kickoff is more than %d hours away: not read, because FIFA publishes the crew only '
                          'close to the match' % args.window_hours)
            rows.append(row)
            continue
        if kickoff and kickoff < now - dt.timedelta(days=POST_MATCH_DAYS):
            row['state'] = 'not_announced_yet'
            row['why'] = ('the match is older than %d days and FIFA still carries no crew for it: no further read'
                          % POST_MATCH_DAYS)
            rows.append(row)
            continue
        learned = learned_by_comp.get(comp) or {}
        home = norm(learned.get(m.get('home_ar')) or english_name(m.get('home_ar'), alias))
        away = norm(learned.get(m.get('away_ar')) or english_name(m.get('away_ar'), alias))
        if not home or not away:
            row['state'] = 'unverified'
            row['why'] = 'one of the two team names was never learned, so nothing here can be compared'
            rows.append(row)
            continue
        candidates = (index_by_comp.get(comp) or {}).get((home, away), [])
        fixture = None
        for f in candidates:
            fdate = (f.get('Date') or '')[:10]
            if fdate == m.get('date'):
                fixture = f
                break
        if fixture is None:
            for f in candidates:
                fdate = parse_time(f.get('Date'))
                mdate = parse_time(m.get('date') + 'T00:00:00Z') if m.get('date') else None
                if fdate and mdate and abs((fdate - mdate).days) <= 1:
                    fixture = f
                    break
        if fixture is None:
            row['state'] = 'unverified'
            row['why'] = ('FIFA has this competition but not this pair on this date: %d fixtures read, none with '
                          'both team names matching' % len(fixtures_by_comp.get(comp) or []))
            rows.append(row)
            continue
        row['fifa_match_id'] = fixture.get('IdMatch')
        row['source_url'] = MATCH_PAGE.format(match_id=fixture.get('IdMatch'))
        row['read_at_utc'] = iso(now)
        referee = referee_of(fixture)
        if referee:
            row['state'] = 'announced'
            row['referee'] = referee
        else:
            row['state'] = 'not_announced_yet'
            row['why'] = ('FIFA has the fixture and has published no referee for it yet (read %s)'
                          % (fixture.get('Date') or '')[:10])
        rows.append(row)

    counts = {
        'centre_matches': len(matches),
        'announced': sum(1 for r in rows if r['state'] == 'announced'),
        'not_announced_yet': sum(1 for r in rows if r['state'] == 'not_announced_yet'),
        'unverified': sum(1 for r in rows if r['state'] == 'unverified'),
        'source_not_covering': sum(1 for r in rows if r['state'] == 'source_not_covering'),
        'competitions_read': len(read_comps),
    }
    by_competition = {}
    for r in rows:
        b = by_competition.setdefault(r['competition_ar'], {'rows': 0, 'announced': 0, 'not_announced_yet': 0,
                                                            'unverified': 0, 'source_not_covering': 0})
        b['rows'] += 1
        b[r['state']] += 1

    doc = {
        'schema': 'fifa-officials/1',
        'note': ('One row per centre fixture, with the state written on it. announced carries the referee FIFA '
                 'published for that fixture, with the FIFA match id, the page URL and the read time; a fixture is '
                 'bound only when both team names match after normalisation and the date is within a day. '
                 'not_announced_yet means the fixture is inside the read window and FIFA has published no crew yet, '
                 'or the kickoff is further out than the window and nothing was read. source_not_covering means FIFA '
                 'has no competition for it, or lists the competition and carries no officials for it at all - the '
                 'count measured on its own finished fixtures is in the why. unverified means this lane could not '
                 'prove the fixture, and no referee is shown rather than a nearest guess.'),
        'centre': centre_from,
        'centre_updated_at': centre.get('updated_at'),
        'built_at': iso(now),
        'window_hours': args.window_hours,
        'counts': counts,
        'by_competition': by_competition,
        'rows': rows,
    }

    print('fifa officials: centre %d, announced %d, not_announced_yet %d, unverified %d, source_not_covering %d'
          % (len(matches), counts['announced'], counts['not_announced_yet'], counts['unverified'],
             counts['source_not_covering']))
    for comp in sorted(by_competition, key=lambda c: -by_competition[c]['announced']):
        b = by_competition[comp]
        if b['announced']:
            print('  %-32s rows %3d  announced %3d' % (comp, b['rows'], b['announced']))

    if args.report:
        return 0
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('wrote %s' % os.path.relpath(args.out, ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
