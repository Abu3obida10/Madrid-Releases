#!/usr/bin/env python3
"""Put an Arabic name on every h2h row's competition.

The h2h rows carry `league_latin` only (79 distinct competitions, 2704 rows). An Arabic screen cannot
show "Premier League". This adds `league_ar` beside it and never touches `league_latin`.

Nothing is invented: a competition is mapped only when the source name identifies one competition
without doubt. "Super League", "Cup", "Super Cup" and the "League Cup Grp. X" names identify several
competitions, so those rows keep league_ar = null and say why. A row that already has an Arabic name
from an earlier pass keeps it.

The same string is not the same competition, and six entries here were
answering as if it were. "Premier League" is England's top flight, Egypt's and Kuwait's; "Bundesliga"
is Germany's and Austria's; "Serie A" is Italy's and Brazil's; "Ligue 1" is France's and Algeria's;
"FA Cup" and "Super League" are shared the same way. Measured on match_h2h.json: 'Premier League'
carried clubs from England (676 club-sides), Egypt (280) and Kuwait (48) under one Arabic name, and
'Bundesliga' 408 German and 96 Austrian. Those six are out of `MAP` and into `MAP_BY_COUNTRY`, which
names the country the Arabic name belongs to and applies it only when both clubs sit there (a country
its `also_allowed` list covers, read from competition_country.json). A row the name does not fit keeps
no Arabic name and says `country_mismatch`: no name is not a lie, and a name from another country is.

The source token was `curated`, which told a reader that somebody had reviewed the competition on the
row. Nobody had: the value is a table lookup on a Latin string, so it is written `from_name_map`.

Usage: build_match_h2h_ar.py [--write] [--check]
"""
import json
import os
import re
import sys
import unicodedata

import competition_display  # one name per competition, one owner for the rule
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H2H = os.path.join(ROOT, 'match_h2h.json')

# competition name in the source -> Arabic. Only names that pick out one competition.
MAP = {
    'Championship': 'دوري البطولة الإنجليزي',
    'League One': 'الدوري الإنجليزي الدرجة الأولى',
    'League Two': 'الدوري الإنجليزي الدرجة الثانية',
    'National League': 'الدوري الإنجليزي الوطني',
    'EFL Cup': 'كأس رابطة الأندية الإنجليزية',
    'EFL Trophy': 'كأس رابطة الأندية الإنجليزية (EFL Trophy)',
    'EFL Trophy Southern Grp. G': 'كأس رابطة الأندية الإنجليزية (EFL Trophy) - المجموعة الجنوبية G',
    'Johnstones Paint Trophy': 'كأس رابطة الأندية الإنجليزية (EFL Trophy)',
    'LaLiga': 'الدوري الإسباني',
    'LaLiga2': 'الدوري الإسباني الدرجة الثانية',
    'Segunda Division': 'دوري الدرجة الثانية الإسباني',
    'Segunda B Promotion Playoff': 'ملحق الصعود لدوري الدرجة الثانية ب الإسباني',
    'Primera Federacion - Group 1': 'الدوري الإسباني للدرجة الثالثة (المجموعة 1)',
    'Primera Federacion Promotion Playoff': 'ملحق الصعود لدوري الدرجة الثالثة الإسباني',
    'Primera Division RFEF - Group 1': 'الدوري الإسباني للدرجة الثالثة (المجموعة 1)',
    'Copa del Rey': 'كأس ملك إسبانيا',
    '1. Bundesliga': 'الدوري الألماني',
    '2. Bundesliga': 'الدوري الألماني الدرجة الثانية',
    '1. Bundesliga Qualification': 'ملحق الدوري الألماني',
    'DFB Pokal': 'كأس ألمانيا',
    'Serie B': 'الدوري الإيطالي الدرجة الثانية',
    'Serie C1 A': 'الدوري الإيطالي الدرجة الثالثة (المجموعة A)',
    'Lega Pro Grp A': 'الدوري الإيطالي الدرجة الثالثة (المجموعة A)',
    'Coppa Italia': 'كأس إيطاليا',
    'Ligue 2': 'الدوري الفرنسي الدرجة الثانية',
    'Coupe de France': 'كأس فرنسا',
    'Eredivisie': 'الدوري الهولندي',
    'Eerste Divisie': 'دوري الدرجة الأولى الهولندي',
    'Eredivisie Qualification': 'ملحق الدوري الهولندي',
    'KNVB Cup': 'كأس هولندا',
    'Liga Portugal': 'الدوري البرتغالي',
    'Taca de Portugal': 'كأس البرتغال',
    'Premiership': 'الدوري الاسكتلندي الممتاز',
    'William Hill Scottish Cup': 'كأس اسكتلندا',
    'Jupiler League': 'الدوري البلجيكي',
    'Super Lig': 'الدوري التركي الممتاز',
    'Spor Toto Sueper Lig': 'الدوري التركي الممتاز',
    'Spor Toto Super Lig': 'الدوري التركي الممتاز',
    'Eliteserien': 'الدوري النرويجي الممتاز',
    'Saudi Professional League': 'الدوري السعودي للمحترفين',
    'Saudi Pro League': 'الدوري السعودي للمحترفين',
    'Champions League': 'دوري أبطال أوروبا',
    'Europa League': 'الدوري الأوروبي',
    'UEFA Super Cup': 'كأس السوبر الأوروبي',
    'CAF Champions League': 'دوري أبطال أفريقيا',
    'CAF Confederation Cup': 'كأس الكونفدرالية الأفريقية',
    'CAF Confederation Cup Grp. C': 'كأس الكونفدرالية الأفريقية (المجموعة C)',
    'CAF Super Cup': 'كأس السوبر الأفريقي',
    'AFC Champions League Two': 'دوري أبطال آسيا 2',
    'AFC Champions League Elite East': 'دوري أبطال آسيا للنخبة (شرق)',
    'AFC Champions League Grp. E': 'دوري أبطال آسيا (المجموعة E)',
    'Premier League Group 1': 'الدوري المصري الممتاز (المجموعة 1)',
    'Premier League Relegation Group': 'الدوري المصري الممتاز (مجموعة الهبوط)',
    'Premier League Championship Group': 'الدوري المصري الممتاز (مجموعة البطولة)',
    "King's Cup": 'كأس الملك السعودي',
    'Primera Division': 'الدوري الإسباني',
    'Série A': 'الدوري البرازيلي',
    'Club Friendlies': 'ودية الأندية',
    'EURO U17': 'بطولة أوروبا تحت 17',
    'EURO U17 Grp. A': 'بطولة أوروبا تحت 17 (المجموعة A)',
    'EURO U17 Grp. B': 'بطولة أوروبا تحت 17 (المجموعة B)',
    'EURO U17 Semi Finals': 'نصف نهائي بطولة أوروبا تحت 17',
    'World Cup U17': 'كأس العالم تحت 17',
    'World Cup U17 Grp. K': 'كأس العالم تحت 17 (المجموعة K)',
}

# A name that belongs to one country's competition and to another's as well. The entry names the country
# its Arabic name is for, so the clubs on the row decide whether the name applies at all. The country is
# read from team_country.json, which records the country each club's own page states.
MAP_BY_COUNTRY = {
    'Premier League': {'الدوري الإنجليزي الممتاز': ('إنجلترا',)},
    'Bundesliga': {'الدوري الألماني': ('ألمانيا',)},
    'Serie A': {'الدوري الإيطالي': ('إيطاليا',)},
    'Ligue 1': {'الدوري الفرنسي': ('فرنسا',)},
    'FA Cup': {'كأس الاتحاد الإنجليزي': ('إنجلترا',)},
    'Super League': {'الدوري اليوناني الممتاز': ('اليونان',)},
}
# the tokens that mean "this name came off a table", not off a page and not off a review
NAME_MAP_SOURCES = ('from_name_map', 'from_name_map_country', 'curated')

# names that fit more than one competition: no Arabic is written, and the row says so
AMBIGUOUS = {
    'Super Cup', 'Cup', 'League Cup', 'League Cup Grp. A', 'League Cup Grp. B',
    'League Cup Grp. C', 'League Cup Grp. D', 'Champions Cup', 'Champions Cup - North America/Europe',
}


COMP_TAG = {'الدوري البرتغالي': 'pt', 'كأس البرتغال': 'pt', 'الدوري المصري الممتاز': 'eg',
            'الدوري المصري الممتاز (المجموعة 1)': 'eg', 'الدوري المصري الممتاز (مجموعة الهبوط)': 'eg',
            'الدوري المصري الممتاز (مجموعة البطولة)': 'eg'}
GROUP_CUP = {'League Cup Grp. A': 'كأس الرابطة', 'League Cup Grp. B': 'كأس الرابطة',
             'League Cup Grp. C': 'كأس الرابطة', 'League Cup Grp. D': 'كأس الرابطة'}
TAG_AR = {'pt': 'البرتغالي', 'eg': 'المصري'}


def derive_from_teams(fixtures):
    """A group cup whose label is shared by two countries: the clubs in the row name the competition."""
    tag = {}
    for f in fixtures:
        for m in f.get('matches') or []:
            t = COMP_TAG.get(m.get('league_ar'))
            if t:
                for side in ('home_ar', 'away_ar'):
                    if m.get(side):
                        tag.setdefault(m[side], t)
    out = 0
    for f in fixtures:
        for m in f.get('matches') or []:
            base = GROUP_CUP.get(m.get('league_latin'))
            if not base or m.get('league_ar'):
                continue
            tags = {tag.get(m.get('home_ar')), tag.get(m.get('away_ar'))}
            if len(tags) == 1 and None not in tags:
                m['league_ar'] = '%s %s' % (base, TAG_AR[tags.pop()])
                m['league_ar_source'] = 'derived_from_teams'
                out += 1
    return out


# --- league identity: when a name fits two competitions, the clubs on the row decide --------------

# a league is mapped to a competition only when that competition's own table holds most of the
# league's clubs and is about the size of the league. A table is evidence; a name is not.
LEAGUE_MIN_TABLE = 4
LEAGUE_MIN_SHARE = 0.6
LEAGUE_SIZE_LO = 0.6
LEAGUE_SIZE_HI = 1.7
LEAGUE_MARGIN = 0.05

# words that carry no country and no tier: two names sharing only these are different competitions
GENERIC_TOKENS = {'دوري', 'الدوري', 'الممتاز', 'الدرجة', 'الاولي', 'البطولة', 'كاس', 'الكاس',
                  'المحترف', 'المحترفة', 'ال', 'المجموعة', 'المجموعه'}


def _fold(s):
    s = ar.fold(s, form='NFKD', marks='', combining=True, tatweel=False,
                   letters=ar.LETTERS_WIDE, keep='all')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\u0600-\u06FF]+', ' ', s)).strip()


def load_league_identity(root=ROOT):
    """League id -> the competition its clubs sit in.

    The id is the identity; the Latin name is not - "Premier League" is England and Egypt both, and
    "Premiership" is Scotland. So each league id is matched to the competition whose own standings
    table holds its clubs, and only when one table holds them clearly.
    """
    details = os.path.join(root, 'match_details')
    leagues = {}
    if not os.path.isdir(details):
        return {}, {}
    for name in os.listdir(details):
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(details, name), encoding='utf-8') as f:
                d = json.load(f)
        except (ValueError, OSError):
            continue
        for side in ('home', 'away'):
            t = (d.get('teams') or {}).get(side) or {}
            lg = t.get('league') or {}
            lid = lg.get('id')
            if lid is None:
                continue
            e = leagues.setdefault(str(lid), {'latin': lg.get('name_latin'), 'seasons': {}})
            club = d.get(side + '_ar')
            if club:
                # a league's clubs are read per season: three seasons of a league is three tables, and the
                # share below is measured against the season that carries the most clubs, not all of them
                e['seasons'].setdefault(str(t.get('season') or ''), set()).add(_fold(club))

    tables = {}
    sp = os.path.join(root, 'competition_standings.json')
    if os.path.isfile(sp):
        with open(sp, encoding='utf-8') as f:
            body = json.load(f).get('competitions') or {}
        for comp, c in body.items():
            names = set()
            for t in c.get('tables') or []:
                rows = t.get('rows') or []
                if len(rows) < LEAGUE_MIN_TABLE:
                    continue
                for r in rows:
                    if r.get('name_ar'):
                        names.add(_fold(r['name_ar']))
            if len(names) >= LEAGUE_MIN_TABLE:
                # one competition is one name: the pipe label and the readable label are the same table
                shown = competition_display.display_ar(comp) or comp
                tables[shown] = tables.get(shown, set()) | names

    for e in leagues.values():
        e['comp'], e['share'], e['teams'] = None, 0.0, set()
        seasons = e.pop('seasons') or {}
        if seasons:
            e['teams'] = max(seasons.items(), key=lambda kv: (len(kv[1]), kv[0]))[1]
        if not e['teams']:
            continue
        scored = []
        for comp, names in tables.items():
            if _is_cup(comp):
                # a league cup's table holds the league's clubs: it is never the name of the league
                continue
            share = len(e['teams'] & names) / len(e['teams'])
            ratio = len(names) / len(e['teams'])
            if share >= LEAGUE_MIN_SHARE and LEAGUE_SIZE_LO <= ratio <= LEAGUE_SIZE_HI:
                scored.append((share, comp))
        scored.sort(reverse=True)
        # the best table names the league; the row-level pass still needs both clubs in that table, so a
        # league mapped one step off cannot name a row. Only a tie at the top leaves it unnamed.
        if scored and (len(scored) == 1 or scored[0][0] > scored[1][0] + LEAGUE_MARGIN):
            e['comp'], e['share'] = scored[0][1], scored[0][0]
    return leagues, tables


CUP_WORDS = ('كأس', 'كاس', 'كوبا', 'copa', 'cup', 'coupe', 'taca', 'taça', 'pokal', 'trophy', 'shield')


def _is_cup(name):
    """A league and its league cup hold the same clubs: the cup table cannot name a league row."""
    low = (name or '').lower()
    return any(w in low for w in CUP_WORDS)


def _shares_identity(a, b):
    """Two names are the same competition when they share a word that is not generic."""
    ta = set(_fold(a).split()) - GENERIC_TOKENS
    tb = set(_fold(b).split()) - GENERIC_TOKENS
    return bool(ta & tb)


def apply_league_identity(fixtures, leagues, tables):
    """Name the competition from the clubs on the row, never from the Latin label.

    The row's Latin name only says which league is being talked about; it never names the competition -
    "Premier League" is England and Egypt both. Three things follow, and each is decided by where the two
    clubs sit, not by what the name looks like:

    * a row with no name is named when both clubs sit in one competition's own standings table;
    * a row whose published name shares no identity with that competition, and whose Latin name is carried
      by more than one league, loses the name: "الدوري الإيطالي" on a Brazilian Serie A row is a lie on the
      screen, and no name is not a lie. The row keeps what it was and why in `league_ar_dropped`;
    * a row whose Latin name is carried by one league only keeps its name. A friendly, a cup or a youth tie
      between two clubs of one league is expected to sit under that league's table, so a club-table
      disagreement there says nothing about the name.
    """
    by_latin = {}
    ids_by_latin = {}
    for e in leagues.values():
        latin = _fold(e.get('latin'))
        ids_by_latin[latin] = ids_by_latin.get(latin, 0) + 1
        comp = e.get('comp')
        if comp and not _is_cup(comp):
            by_latin.setdefault(latin, set()).add(comp)

    filled = corrected = kept = ambiguous = dropped = 0
    for f in fixtures:
        for m in f.get('matches') or []:
            h, a = _fold(m.get('home_ar')), _fold(m.get('away_ar'))
            if not h or not a:
                continue
            latin = _fold(m.get('league_latin'))
            proven = [c for c in tables
                      if not _is_cup(c) and h in tables[c] and a in tables[c]]
            published = m.get('league_ar')
            if published:
                if len(proven) != 1 or _shares_identity(published, proven[0]):
                    kept += 1
                    continue
                proof = '%s and %s sit in the %s table' % (m.get('home_ar'), m.get('away_ar'), proven[0])
                shared = ids_by_latin.get(latin, 0)
                if proven[0] in (by_latin.get(latin) or set()):
                    # the Latin name is this league's name too, so the row can be named, not just unnamed
                    m['league_ar_evidence'] = 'was %s; %s' % (published, proof)
                    m['league_ar'] = proven[0]
                    m['league_ar_source'] = 'clubs_in_league_corrected'
                    corrected += 1
                elif shared > 1:
                    m['league_ar'] = None
                    m['league_ar_source'] = 'dropped_shared_latin_name'
                    m['league_ar_dropped'] = {
                        'was': published,
                        'reason': 'the Latin name %r is carried by %d leagues, and %s'
                                  % (m.get('league_latin'), shared, proof),
                        'clubs': [m.get('home_ar'), m.get('away_ar')],
                        'competition': proven[0],
                    }
                    dropped += 1
                else:
                    kept += 1
                continue
            hits = [c for c in (by_latin.get(latin) or set()) if c in proven]
            if len(hits) != 1:
                ambiguous += len(hits) > 1
                continue
            m['league_ar'] = hits[0]
            m['league_ar_source'] = 'clubs_in_league'
            m['league_ar_evidence'] = '%s and %s sit in the %s table' % (
                m.get('home_ar'), m.get('away_ar'), hits[0])
            filled += 1
    return filled, corrected, kept, ambiguous, dropped


def load_team_countries(root=ROOT):
    """Club id -> the country its own page states. Read from team_country.json, which keeps the h1 it came from."""
    try:
        with open(os.path.join(root, 'team_country.json'), encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {str(k): (v or {}).get('country') for k, v in (doc.get('teams') or {}).items()
            if isinstance(v, dict) and v.get('country')}


def load_competition_country(root=ROOT):
    """Arabic competition name -> (country, also_allowed). The declared gate, not a guess."""
    try:
        with open(os.path.join(root, 'competition_country.json'), encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    comps = doc.get('competitions') or {}
    aliases = doc.get('aliases') or {}
    out = {}
    for name, e in comps.items():
        if isinstance(e, dict) and e.get('kind') == 'national' and e.get('country'):
            out[name] = (e['country'], tuple(e.get('also_allowed') or ()))
    for alias, target in aliases.items():
        if target in out:
            out.setdefault(alias, out[target])
    return out


def _countries_allowed(label, declared):
    country, also = declared.get(label, (None, ()))
    if not country:
        return None
    return {country} | set(also)


def name_map_by_country(m, declared, countries):
    """The Arabic name for this row, only when both clubs sit in the country the name belongs to.

    A name shared by two countries says nothing about which one the row is in, and the clubs are the
    evidence that does. When they are not recorded, nothing is named: an unknown country is not a pass.
    """
    by_country = MAP_BY_COUNTRY.get(m.get('league_latin')) or {}
    if not by_country:
        return None, None
    hc = countries.get(str(m.get('home_id')))
    ac = countries.get(str(m.get('away_id')))
    if not hc or not ac:
        return None, 'the country of one of the two clubs is not recorded, so a name two countries share cannot be applied'
    for label in by_country:
        allowed = _countries_allowed(label, declared)
        if not allowed:
            allowed = set(by_country[label])
        if hc in allowed and ac in allowed:
            return label, '%s and %s both sit in %s' % (m.get('home_ar'), m.get('away_ar'), hc)
    return None, ('the Latin name %r is carried by more than one country and the clubs are %s / %s, which this '
                  'Arabic name does not cover' % (m.get('league_latin'), hc, ac))


def drop_country_contradicted(fixtures, declared, countries):
    """A name an earlier run took off the table and the clubs contradict is removed here, at the source.

    The fill loop only names rows that have no name, so a wrong name written by an earlier run would
    outlive every later pass. This is the pass that ends that: it looks only at names that came off the
    table (`NAME_MAP_SOURCES`), and only at the six names two countries share.
    """
    dropped = kept = 0
    for f in fixtures:
        for m in f.get('matches') or []:
            latin = m.get('league_latin')
            if not m.get('league_ar') or latin not in MAP_BY_COUNTRY:
                continue
            if str(m.get('league_ar_source') or '') not in NAME_MAP_SOURCES:
                continue
            allowed = _countries_allowed(m.get('league_ar'), declared)
            if not allowed:
                continue
            hc = countries.get(str(m.get('home_id')))
            ac = countries.get(str(m.get('away_id')))
            if not hc or not ac:
                kept += 1
                continue
            if hc in allowed and ac in allowed:
                kept += 1
                continue
            m['league_ar_absent'] = ('the name %r was read off the Latin string %r, and the clubs are %s / %s, '
                                     'which that name does not cover; no Arabic name is written rather than a '
                                     'name from another country' % (m.get('league_ar'), latin, hc, ac))
            m['league_ar_dropped_name'] = m.get('league_ar')
            m['league_ar'] = None
            m['league_ar_source'] = 'country_mismatch'
            dropped += 1
    return kept, dropped


def main():
    write = '--write' in sys.argv
    doc = json.load(open(H2H, encoding='utf-8'))
    fixtures = doc.get('fixtures') or []
    rows_before = sum(len(f.get('matches') or []) for f in fixtures)
    had_ar = sum(1 for f in fixtures for m in (f.get('matches') or []) if m.get('league_ar'))

    filled = unmapped = kept = dropped_kept = 0
    missing = set()
    declared = load_competition_country()
    countries = load_team_countries()
    # first, the names an earlier run wrote from the string alone and the clubs contradict
    kept_by_country, dropped_country = drop_country_contradicted(fixtures, declared, countries)
    for f in fixtures:
        for m in f.get('matches') or []:
            latin = m.get('league_latin')
            if m.get('league_ar'):
                kept += 1
                continue
            if m.get('league_ar_dropped'):
                # this row lost its name to evidence, and the map is the name that lost: naming it again
                # every cycle would be the same wrong name, dropped again, on every run
                dropped_kept += 1
                continue
            ar = MAP.get(latin)
            if ar:
                m['league_ar'] = ar
                m['league_ar_source'] = 'from_name_map'
                filled += 1
                continue
            if latin in MAP_BY_COUNTRY:
                named, why = name_map_by_country(m, declared, countries)
                m['league_ar'] = named
                m['league_ar_source'] = 'from_name_map_country' if named else 'country_mismatch'
                if named:
                    m['league_ar_evidence'] = why
                    filled += 1
                else:
                    m['league_ar_absent'] = why
                    unmapped += 1
                continue
            m['league_ar'] = None
            m['league_ar_source'] = 'ambiguous' if latin in AMBIGUOUS else 'missing'
            unmapped += 1
            if latin not in AMBIGUOUS:
                missing.add(latin)

    derived = derive_from_teams(fixtures)

    leagues, tables = load_league_identity()
    from_clubs = corrected = kept_by_clubs = ambiguous = dropped = 0
    if leagues:
        from_clubs, corrected, kept_by_clubs, ambiguous, dropped = apply_league_identity(
            fixtures, leagues, tables)
    else:
        print('league identity: no match_details/ or competition_standings.json in the tree - the name map is all this pass can do')

    rows_after = sum(len(f.get('matches') or []) for f in fixtures)
    if rows_after != rows_before:
        sys.exit('refusing: %d rows became %d' % (rows_before, rows_after))
    total_ar = sum(1 for f in fixtures for m in (f.get('matches') or []) if m.get('league_ar'))
    # a name may only be lost when the row says which name it lost and why: no silent loss, and no loss
    # that the counters cannot account for
    if had_ar - dropped - dropped_country + filled + derived + from_clubs != total_ar:
        sys.exit('refusing: %d names before, %d after, %d dropped, %d dropped on country, %d new - the counters '
                 'do not add up'
                 % (had_ar, total_ar, dropped, dropped_country, filled + derived + from_clubs))

    doc['h2h_league_ar'] = {'mapped': len(MAP), 'ambiguous': len(AMBIGUOUS),
                            'by_country': len(MAP_BY_COUNTRY),
                            'rows_with_ar': total_ar, 'rows': rows_after,
                            'leagues_mapped': sum(1 for e in leagues.values() if e.get('comp')),
                            'from_clubs': from_clubs, 'corrected': corrected,
                            'ambiguous_clubs': ambiguous, 'dropped_shared_latin_name': dropped,
                            'country_mismatch_dropped': dropped_country,
                            'country_mismatch_kept': kept_by_country}
    still = {m.get('league_latin') for f in fixtures for m in (f.get('matches') or [])
             if m.get('league_latin') and not m.get('league_ar') and m.get('league_latin') not in AMBIGUOUS
             and m.get('league_latin') not in MAP_BY_COUNTRY}
    unmapped = sum(1 for f in fixtures for m in (f.get('matches') or [])
                   if m.get('league_latin') and not m.get('league_ar'))
    print('rows %d, league_ar %d (filled %d, kept %d, from teams %d, from clubs %d, corrected %d, '
          'dropped %d, dropped_kept %d, dropped_on_country %d, kept_on_country %d), unmapped %d'
          % (rows_after, total_ar, filled, kept, derived, from_clubs, corrected, dropped, dropped_kept,
             dropped_country, kept_by_country, unmapped))
    if still:
        print('source names with no Arabic and not on the ambiguous list: %s' % ', '.join(sorted(still)))
    if not write:
        print('dry run: nothing written')
        return 0
    with open(H2H, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print('written')
    return 0


if __name__ == '__main__':
    sys.exit(main())
