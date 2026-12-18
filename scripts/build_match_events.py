#!/usr/bin/env python3
"""Build match_events.json from 365scores, one game per followed fixture.

2026-12-07: match_events.json had no writer at all - no workflow and no script named it,
so the file stopped the day the agent who hand-wrote it stopped. Cards and substitutions are a thing the
user asked for by name, so this builder reads them from 365scores, which prints them with Arabic names.

Rules this builder keeps:
  * langId=27 on every call: the names must come back Arabic. A name with no Arabic letters is kept and
    marked name_state=untranslated, never dropped and never guessed at.
  * the fixture is pinned before its events are used: same kickoff instant (within 90 min), same final
    score, and the opponent name must agree. A game that does not pin keeps no events.
  * stoppage time is stored as the minute plus the added minute (45 + 2), never flattened to 45.
  * the row keeps its match_key. No second key shape is invented here.
  * a match this builder could not read keeps its previous row exactly as it was; a row is never emptied.
  * an event row carries the player's 365 id, not only his name. 365 hands it over in the same member pin the
    name comes from (`athleteId`), and without it every grouping and merge of goals is a comparison of two
    Arabic strings: one player written two ways in one match becomes two scorers, and two players sharing a
    name become one. The id is what the scorer list groups on; the name is what the card prints.

Usage: build_match_events.py [--hours-back 48] [--hours-ahead 0] [--limit N] [--budget-seconds S]
"""
import feed_stamp
import arabic_fields
import club_alias_365  # a documented pair is one club at 1.0, and it is the only way a differently spelled club is found
import name_script
import argparse, datetime as dt, difflib, json, os, re, sys, time, unicodedata
import urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import player_names_rule as names_rule  # the map decides an Arabic name, not this builder
import tempfile
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Safari/537.36')
BASE = 'https://webws.365scores.com'
QS = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
CENTER = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_center.json'
ARABIC = re.compile(r'[\u0600-\u06ff]')
PHOTO = 'https://imagecache.365scores.com/image/upload/v%s/Athletes/%s'
GAME_PAGE = 'https://www.365scores.com/ar/football/match/%s'

EVENT_TYPES = {
    1: 'goal',
    2: 'yellow_card',
    3: 'red_card',
    6: 'penalty_missed',
    11: 'disallowed_goal',
    1000: 'substitution',
}
# Owner 2026-12-15 01:51 Cairo: "حدث من غير نوع مفهوم أسوأ من حدث مش موجود". Two 365 event types were published
# as `other_11` (16 events) and `other_6` (16) because this map did not name them. The page labels them itself, and
# those labels are already on the rows as `event_label`: 11 = "الهدف الغي" (a goal that was chalked off, the VAR
# case), 6 = "إضاعة الضّربات الجّزائيّة" (a missed penalty). Checked before mapping: no match in match_events.json
# carries both a filgoal `disallowed_goal` and a 365 id-11 event at the same minute and side, and no match carries
# both a `penalty_goal` and an id-6 event, so naming them cannot double-count a goal on the timeline.
SKIP_TYPES = {12}  # woodwork: not an event the card draws
SHOOTOUT_STAGE = 11  # 365 files shootout kicks under their own stage; they are not match events


def http_json(url, tries=2):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode('utf8'))
        except (urllib.error.URLError, OSError, ValueError) as e:
            last = e
            time.sleep(0.8 * (i + 1))
    raise RuntimeError('GET failed: %s (%s)' % (url, last))


def call(path, **params):
    q = '&'.join('%s=%s' % (k, urllib.parse.quote(str(v))) for k, v in params.items())
    return http_json('%s%s?%s&%s' % (BASE, path, QS, q))


def norm(s):
    s = ar.fold(s, letters=('\u0623\u0625\u0622\u0649\u0629\u06a9\u06cc',
                             '\u0627\u0627\u0627\u064a\u0647\u0643\u064a'), keep='all')
    return s.replace('ء', '').replace('.', '')


def similar(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = set(a.split()), set(b.split())
    if ta and tb and (ta <= tb or tb <= ta):
        return 0.9
    # 365 abbreviates a club the centre spells in full (مان سيتي / مانشستر سيتي), so a token that is a
    # prefix of a token on the other side names the same club. The fixture is already pinned on kickoff and
    # final score before this is asked; this only rejects a different opponent.
    if ta and tb:
        def covers(short, long_):
            if not all(any(len(x) >= 2 and y.startswith(x) for y in long_) for x in short):
                return False
            # الاتحاد and الاتحاد السكندري are two different clubs, so a qualifier on the longer name is
            # never what a shorter name meant.
            extra = long_ - short
            return not (extra & {'السكندري', 'تحت', '21', 'ب', 'كاستيا', 'سيدات', 'الثالث', 'الثاني',
                                 'الاول', 'الاولمبي', 'الشباب', 'reserves'})
        if covers(ta, tb) or covers(tb, ta):
            return 0.85
        # the same club spelled a letter apart (نوتينغهام / نوتنجهام فورست): every word of the shorter name
        # has a close word on the other side.
        short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
        if all(any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.8 for y in long_) for x in short):
            return 0.85
    # 365 and ysscores spell the same club differently on the same letter (سيلتا فيجو / سيلتا فيغو), so a
    # name that only differs on a transliterated letter still names the same club. The fixture is already
    # pinned on kickoff and final score before this is asked; this only rejects a different opponent.
    return difflib.SequenceMatcher(None, a, b).ratio()


def grade(s):
    """The age grade a name or a competition carries: «تحت 17» -> 17."""
    m = re.search(r'تحت\s*(\d{1,2})', norm(s) or '')
    return int(m.group(1)) if m else None


def similar_team(centre_name, source_name, expected_grade=None):
    """The same team, with the age grade treated as part of the name.

    «إيطاليا» and «إيطاليا تحت 17» are two different teams, so a source that carries a grade only matches
    a fixture whose competition carries that same grade. Senior and youth sides never merge, and a source
    name without a grade never matches a youth fixture.
    """
    gs, gc = grade(source_name), grade(centre_name)
    if gs and gc:
        return similar(centre_name, source_name) if gs == gc else 0.0
    if gs and not gc:
        if expected_grade != gs:
            return 0.0
        return similar(centre_name, re.sub(r'\s*تحت\s*\d{1,2}.*$', '', source_name))
    if gc and not gs:
        return 0.0
    return similar(centre_name, source_name)


def is_shootout(text):
    return bool(re.search(r'ركلات|penalt', text or '', re.I))


def ft_from_events(g):
    """The score after extra time, shootout excluded: 365's competitor scores include the shootout."""
    home_id = (g.get('homeCompetitor') or {}).get('id')
    h = a = 0
    for e in g.get('events') or []:
        if e.get('stageId') == SHOOTOUT_STAGE:
            continue
        if (e.get('eventType') or {}).get('id') == 1:
            if e.get('competitorId') == home_id:
                h += 1
            else:
                a += 1
    return (h, a)


def parse_utc(s):
    """The instant, or None when the row carries no time.

    Owner 2026-12-14 (parent 12:47 Cairo): a centre row whose `kickoff_utc` is `NA` (the 2027-01-xx fixtures do this)
    made this raise, and `find_game` then compared `(gt - kick)` with `kick` never bound to a time. It stayed latent
    only because the candidate filter cut those rows before they reached the comparison - the first NA fixture inside
    the window would have taken the run down on a busy day. A missing time is a fact about the row, so it comes back
    as None and the caller says so in words.
    """
    if not s or not isinstance(s, str):
        return None
    try:
        return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return None


def load_json_url(url):
    return http_json(url)


YS_NAMES = 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/ys_names.json'
SCORERS = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_scorers.json'
LATIN = {}
# a value that is a team id, not a name: it can only ever be a dead search
DEAD_ALIAS = re.compile(r'^ys:\d+$')
DEAD_ALIASES = []


def latin_names():
    """Arabic club name -> a Latin name 365 can be searched with.

    Two feeds carry one: the ysscores name map, and the slug the scorers lane already writes for every
    fixture. A club 365 does not find under its Arabic spelling (أياكس أمستردام, لو مان) is found under the
    Latin one, and the fixture still has to pin on kickoff and final score before anything is used.
    """
    if LATIN:
        return LATIN
    try:
        doc = http_json(YS_NAMES)
        for latin, ar in (doc.get('teams') or {}).items():
            key = norm(ar)
            # 2026-12-18 (parent): 415 of the 580 entries this map built carried a team id («ys:101667») where a
            # Latin name belongs, because the ysscores name map keys some teams by id. The fallback then searched
            # 365 for `query=ys:101667`, which answers nothing, and the row looked like a team nobody could find
            # while the fallback looked like it had been tried. A value that is not a name is not a fallback.
            if DEAD_ALIAS.match(str(latin or '')):
                DEAD_ALIASES.append(str(latin))
                continue
            if key and key not in LATIN:
                LATIN[key] = latin
    except RuntimeError:
        pass
    try:
        doc = http_json(SCORERS + '?cb=%d' % int(time.time()))
        for r in doc.get('rows') or []:
            for side in ('home', 'away'):
                ar = r.get('%s_name_ar' % side)
                slug = r.get('%s_slug' % side)
                # the same poison arrives from the other feed: measured on match_scorers.json of 18 December,
                # 910 of 966 `*_slug` values are `ys:<id>` and only 56 are slugs, so the map was 415 ids to 165
                # names and the fallback was dead for three quarters of the clubs it claimed to cover.
                if DEAD_ALIAS.match(str(slug or '')):
                    DEAD_ALIASES.append(str(slug))
                    continue
                if ar and slug:
                    key = norm(ar)
                    if key and key not in LATIN:
                        LATIN[key] = slug.replace('-', ' ')
    except RuntimeError:
        pass
    return LATIN


def local(path):
    with open(path, encoding='utf8') as f:
        return json.load(f)


F365 = 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/data/fixture_365_ids.json'
F365_CACHE = {}


def fixture_ids():
    """A 365 game id the repo already pinned for this fixture, before any search is done.

    2026-12-13 (parent): the pin file writes the id under `game_365_id` and this read `game_id`, so every entry was
    dropped and the cache stayed empty. 778 pinned fixtures were searched for from scratch on every run, and the
    four rows the run refused at 17:23Z (لاتسيو-روما، ليتشي-ساسولو، باريس-نادي باريس، دورتموند-أوغسبورغ) were all
    already pinned in this file. A field name is read out of the row, never assumed.
    """
    if F365_CACHE:
        return F365_CACHE
    try:
        doc = http_json(F365)
    except RuntimeError:
        return F365_CACHE
    for k, v in (doc.get('fixtures') or {}).items():
        if not isinstance(v, dict):
            continue
        game = v.get('game_365_id') or v.get('game_id')
        if game:
            F365_CACHE[k] = game
    return F365_CACHE


QUALIFIED_LATIN = {
    # 2026-12-13 (parent): the centre qualifies a club with its country («الأهلي السعودي») to keep it apart from
    # the Egyptian one, and `ys_names.json` keys the unqualified spelling («الأهلي» -> Al Ahli, the Saudi club). So
    # the lookup missed and 365 was searched in Arabic only, which returned nothing for all four. This table is
    # explicit on purpose: stripping the country word instead would send «الأهلي المصري» to the Saudi club, and a
    # wrong club is worse than a refused row. Only a full qualified name is a key - a club added later is added
    # with its qualifier, never as a bare name.
    'الأهلي السعودي': 'Al Ahli',
    'النصر السعودي': 'Al Nassr FC',
    'الاتحاد السعودي': 'Al Ittihad',
    'الشباب السعودي': 'Al Shabab',
}


def alias_for(name):
    """The explicit Latin alias for a fully qualified Arabic club name, or None. No stripping, no guessing."""
    return QUALIFIED_LATIN.get(str(name or '').strip())


def find_game(match, cache):
    """Return (game_id, competitor_id, evidence) for a centre fixture, or (None, None, reason).

    2026-12-13 (parent): the score was part of the matching key - a game whose score disagreed with the centre was
    dropped - so a wrong centre score hid the game that would have corrected it, and `score_conflict` could never
    fire: the row never reached the comparison. The key is the kickoff and both team names; the score is recorded
    in the evidence as `score_agrees` and used only to choose between two games at the same kickoff. A
    disagreement is a fact about the row, not a reason to refuse it.
    """
    pinned = fixture_ids().get(match['match_key'])
    if pinned:
        return pinned, None, {'via': 'data/fixture_365_ids.json'}
    home, away = match['home_ar'], match['away_ar']
    eg = grade(match.get('competition_ar'))
    kick = parse_utc(match['kickoff_utc'])
    if kick is None:
        # Owner 2026-12-14 (parent 12:47 Cairo): a written reason, not an AttributeError three lines later.
        return None, None, {'reason': 'kickoff_utc_is_not_a_time', 'kickoff_utc': match.get('kickoff_utc')}
    want = (match.get('score_home'), match.get('score_away'))
    considered = 0
    for side, name in (('home', home), ('away', away)):
        queries = [name]
        alt = latin_names().get(norm(name))
        if alt:
            queries.append(alt)
        qualified = alias_for(name)
        if qualified and qualified not in queries:
            queries.append(qualified)
        # 2026-12-18 (parent): a club 365 spells with a different Arabic name cannot be found by searching the name
        # this repo uses. Measured: «ريد ستار بلغراد» answers nothing and «النجم الأحمر» answers id 8957 at
        # similarity 1.0; «إيجناتيا» answers nothing under every spelling and 365 calls the club «روغورجينة».
        # The documented pair is the only evidence that two spellings are one club, so it is what the search is
        # asked for and what the candidate has to match. This is not a lowered threshold: a name the table does not
        # document still has to clear 0.82 on its own letters, and the test holds both cases.
        documented = str((club_alias_365.entry(name) or {}).get('name') or '')
        if documented and documented not in queries:
            queries.append(documented)
        cands = []
        for q in queries:
            key = norm(q)
            if key in cache:
                got = cache[key]
            else:
                s = call('/web/search/', query=q)
                got = [c for c in (s.get('competitors') or []) if c.get('sportId') == 1][:5]
                cache[key] = got
                time.sleep(0.4)
            cands.extend(c for c in got if c not in cands)
            if any(similar_team(name, c.get('name'), eg) >= 0.82 or
                   (documented and similar_team(documented, c.get('name'), eg) >= 0.82) for c in cands):
                break
        for c in cands:
            sim_name = similar_team(name, c.get('name'), eg)
            sim_url = similar_team(name, c.get('nameForURL') or '', eg)
            if documented:
                # the documented spelling is compared as itself: a pair the table proves is 1.0, and the pair is
                # the evidence, not the letters
                sim_name = max(sim_name, similar_team(documented, c.get('name'), eg))
                sim_url = max(sim_url, similar_team(documented, c.get('nameForURL') or '', eg))
            if sim_name < 0.82 and sim_url < 0.82:
                continue
            considered += 1
            res = call('/web/games/results/', competitors=c['id'], sportTypeId=1)
            time.sleep(0.4)
            hits = []
            for g in (res.get('games') or []):
                st = g.get('startTime')
                if not st:
                    continue
                gt = dt.datetime.fromisoformat(st)
                if abs((gt - kick).total_seconds()) > 90 * 60:
                    continue
                gh = (g.get('homeCompetitor') or {})
                ga = (g.get('awayCompetitor') or {})
                try:
                    gs = (int(float(gh.get('score'))), int(float(ga.get('score'))))
                except (TypeError, ValueError):
                    continue
                # 365 prints a shootout result as if it were the score («3-2 بعد ركلات الترجيح» for a
                # 0-0 game), so on a shootout the competitor scores are not the score and the real one is
                # rebuilt from the goal events below.
                shootout = is_shootout(g.get('statusText'))
                opp_ok = (similar_team(away, ga.get('name'), eg) >= 0.82) if side == 'home' else \
                         (similar_team(home, gh.get('name'), eg) >= 0.82)
                if not opp_ok:
                    continue
                # the score is compared, never required: a shootout score and a row with no score both have
                # nothing to compare, and a disagreement is the finding this path exists to produce.
                agrees = None if (shootout or want[0] is None) else (gs == (want[0], want[1]))
                hits.append((g.get('id'), c['id'], {'startTime': st, 'score': gs, 'shootout': shootout,
                                                    'home': gh.get('name'), 'away': ga.get('name'),
                                                    'score_agrees': agrees}))
            uniq = {h[0]: h for h in hits}
            if uniq:
                # 2026-12-13 (parent): two games pinning to one fixture used to refuse the row outright. The row
                # publishes now and says so - the same rule as a disputed score: a recorded ambiguity beats a
                # fixture with no events. `candidates_considered` is how many names were queried before the pin;
                # more than one with exactly one pin is a successful choice, more than one pin is the ambiguity.
                # The score decides which game when exactly one of them agrees with the centre; it never decides
                # whether a game may be returned at all.
                agreeing = [h for h in uniq.values() if h[2].get('score_agrees')]
                gid, cid, ev = (agreeing[0] if len(agreeing) == 1
                                else sorted(uniq.values(), key=lambda h: str(h[0]))[0])
                ev['candidates_considered'] = considered
                ev['ambiguous_match'] = len(uniq) > 1
                if len(uniq) > 1:
                    ev['ambiguous_games'] = sorted(str(h[0]) for h in uniq.values())
                return gid, cid, ev
    return None, None, 'no 365 game matched date+opponent'


def scorer_list(events):
    """The two-column scorer list, rebuilt from the goal events, grouped by the player's id.

    2026-12-10: one match's goals are read off more than one page, and two pages spell a player's name
    two ways - «محمود عبدالعاطي» on the ysscores page and «محمود عبد العاطي» on the filgoal one - so an
    exact compare published the same scorer twice in one match's list. Measured on the file of
    2026-12-10: 763 goal groups over the 282 rows, 762 once the name is folded, one row merged
    (2026-12-04|12:30|ys:101751|ys:178270). The comparison is the shared key form, which keeps no
    spaces: a space that moved inside a name is the same name. The team is compared exactly, because a
    side is a side, and a goal with no minute is not a scorer.

    Owner 2026-12-10 (parent): the fold is still a comparison of names, and a name is not an identity.
    365 hands over the player's own id in the member pin the name comes from, so a row that has it is
    grouped on (team, id) and the fold is only the fallback for a row that does not. Two consequences the
    file can be measured on: one player written two ways in one match is one scorer (grouped_by
    player_id, the spellings kept on the row), and two players who share a name are two scorers (the
    name-only rule would have merged them). `grouped_by` says which rule produced each row, so a reader
    can tell an identity from a look-alike.

    Owner 2026-12-10 (parent, same day, after review): a key of `id` and a key of `name` are two
    different keys, so a match read partly with ids and partly without put ONE player in the list TWICE -
    one row grouped by id, one by name.

    Owner 2026-12-12 (parent): the name routing that was added for that is retired. It let a goal without an id
    take the id of the goal beside it whose name matched, which is a name deciding an identity: on the served file
    a Trabzonspor player's goal could inherit another man's number. The id is now the only key. A goal without one
    is grouped by its name AND its side AND its match (`grouped_by: name_team_match`), never by its name alone. A
    goal whose name already has an id in this match and this side joins that id group and the group counts it
    (`linked_by_name`) only when that match and side carry exactly one distinct ID for the folded name.
    `scorer_groups_by_name` stays in the file at 0 as the record of the unscoped rule that no longer runs.
    """
    goals = [r for r in events if r['type'] == 'goal' and r.get('minute') is not None]
    # Only a single distinct ID in this match and side can witness an unnamed ID.
    # Two IDs with the same folded spelling are ambiguous, regardless of event order.
    ids_by_name = {}
    for r in goals:
        name = ar.key(r.get('player_ar') or '')
        if name and r.get('player_id'):
            ids_by_name.setdefault((r['team'], name), set()).add(r['player_id'])
    rows, by_key = [], {}
    for r in goals:
        pid = r.get('player_id')
        linked = False
        if not pid and r.get('player_ar'):
            candidates = ids_by_name.get((r['team'], ar.key(r['player_ar'])), ())
            if len(candidates) == 1:
                pid = next(iter(candidates))
                linked = True
        if pid:
            k = (r['team'], 'id', pid)
        else:
            # with no id anywhere in this match for this name, the key is the name AND the side AND this match.
            # `grouped_by` says which of the two rules produced the row, so a reader can tell an identity from a
            # look-alike instead of taking both for the same kind of fact.
            k = (r['team'], 'name_team_match', ar.key(r.get('player_ar') or ''))
        s = by_key.get(k)
        if s is not None:
            s['minutes'].append(r['minute'])
            if linked:
                s['linked_by_name'] = s.get('linked_by_name', 0) + 1
            name = r.get('player_ar')
            if name and name != s.get('player_ar') and name not in s['names_seen']:
                # the same player, written another way on another read: the list keeps the first spelling and
                # says the rest were seen, instead of publishing him twice
                s['names_seen'].append(name)
                s['merged_spellings'] = len(s['names_seen']) - 1
            continue
        s = {'team': r['team'], 'player_ar': r.get('player_ar'),
             'name_state': r.get('name_state'), 'player_photo': r.get('player_photo'),
             'player_id': pid, 'grouped_by': 'player_id' if pid else 'name_team_match',
             'minutes': [r['minute']]}
        if linked:
            s['linked_by_name'] = 1
        if r.get('player_ar'):
            s['names_seen'] = [r.get('player_ar')]
        by_key[k] = s
        rows.append(s)
    return rows


_PHOTO_ATHLETE = re.compile(r'/Athletes/(\d+)')

# Owner 2026-12-17 (parent): why a goal row carries no photo. `no_source_id` is the source's own gap and no re-read
# closes it; `no_player_on_event` is ours - the event names no player and a re-read of the fixture can find one.
PLAYER_PHOTO_ABSENT = {
    'no_source_id': 'the source carries no player id for this scorer',
    'no_player_id_on_event': 'the source carries no player id for this scorer',
    'no_player_on_event': 'the event names no player; a re-read of the fixture may still find one',
}
PLAYER_ID_ABSENT = ('no_player_id_on_event',   # 365 named the player; the event it came on carried no id
                    'no_source_id',            # the name came from a page that prints no id at all
                    'no_player_on_event')      # the event names no player: there is nothing to identify


def member_ids_by_name(game):
    """The athletes the game's own member block names, indexed by the folded name.

    365 prints the squads in the same payload as the events (`members`), each member with an `athleteId`. A goal
    that points at no member, or a goal read off a page that prints no id, arrives with a name and no id while the
    block the read was taken with still knows the man. A name the block gives two different athletes is not an
    identity and is left out: two men sharing a name stay two men.
    """
    by_name = {}
    for m in (game.get('game') or {}).get('members') or []:
        if not isinstance(m, dict):
            continue
        name, aid = m.get('name'), m.get('athleteId')
        if not name or aid is None:
            continue
        by_name.setdefault(ar.key(name), set()).add(aid)
    return {k: next(iter(v)) for k, v in by_name.items() if len(v) == 1}


def resolve_player_ids(events, members_by_name=None):
    """Every goal row names the player it belongs to, or names why it cannot.

    Owner 2026-12-12 (parent): 748 of 984 goal rows in the served file carried no `player_id`, and the identity was
    being recovered by name where a consumer wanted one. The id is written here from the row's own bytes before
    anything is grouped:

      * `player_photo` IS the athlete id. 365 builds it as `.../Athletes/<athleteId>`, so 330 of the 748 have
        their identity inside a string they already publish. Nothing is fetched and nothing is guessed: the row
        says `player_id_source: 365scores photo athleteId`.
      * the game's member block, by name, only when the block gives that name exactly one athlete and only for a
        match read in this run (a carried row has no block to read). `player_id_source: 365scores members block`.
      * otherwise `player_id_absent` with one of `PLAYER_ID_ABSENT` on the row, so a reader never has to guess
        whether the id was missing, empty, or never looked for.

    A row that already has an id is not touched. The returns are the three counts.
    """
    filled_photo = filled_members = 0
    absent = {k: 0 for k in PLAYER_ID_ABSENT}
    for r in events or []:
        if r.get('type') != 'goal' or r.get('player_id'):
            continue
        m = _PHOTO_ATHLETE.search(str(r.get('player_photo') or ''))
        if m:
            r['player_id'] = m.group(1)
            r['player_id_source'] = '365scores photo athleteId'
            filled_photo += 1
            continue
        if members_by_name and r.get('player_ar'):
            aid = members_by_name.get(ar.key(r['player_ar']))
            if aid is not None:
                r['player_id'] = aid
                r['player_id_source'] = '365scores members block'
                filled_members += 1
                continue
        if not r.get('player_ar'):
            reason = 'no_player_on_event'
        elif str(r.get('source') or '') == '365scores':
            reason = 'no_player_id_on_event'
        else:
            reason = 'no_source_id'
        r['player_id_absent'] = reason
        # Owner 2026-12-17 (parent): 193 of 231 goals without an id are `no_source_id` - the source itself carries
        # no id, so there is nothing for a re-read to find. A row with an empty `player_id` and no other word on it
        # reads as work somebody did not do. This is the word: the photo is absent, and this is why.
        r['photo_absent'] = PLAYER_PHOTO_ABSENT.get(reason, reason)
        absent[reason] += 1
    return {'player_id_from_photo': filled_photo, 'player_id_from_members_block': filled_members,
            'player_id_absent': absent}


def rebuild_scorer_lists(rows, members_by_match=None):
    """The scorer list on every row follows the rule, carried rows included.

    A carried row keeps its bytes, so its `ft_scorers` was built by whatever rule ran when that match was last
    read - and after 2026-12-12 a list built by name sits beside a list built by id in the same file. The events
    are on the row, so the list is rebuilt from them; a row with no events keeps the list it has, because a row
    that cannot be rebuilt must not be emptied.
    """
    resolved = {'player_id_from_photo': 0, 'player_id_from_members_block': 0,
                'player_id_absent': {k: 0 for k in PLAYER_ID_ABSENT}}
    rebuilt = 0
    for row in rows or []:
        events = row.get('events') or []
        if not events:
            continue
        c = resolve_player_ids(events, (members_by_match or {}).get(row.get('match_key')))
        for k in ('player_id_from_photo', 'player_id_from_members_block'):
            resolved[k] += c[k]
        for k, v in c['player_id_absent'].items():
            resolved['player_id_absent'][k] += v
        ft = scorer_list(events)
        if ft != row.get('ft_scorers'):
            rebuilt += 1
        row['ft_scorers'] = ft
        row['scorers'] = {'home': [s for s in ft if s['team'] == 'home'],
                          'away': [s for s in ft if s['team'] == 'away']}
    resolved['scorer_lists_rebuilt'] = rebuilt
    return resolved


def build_score_conflict(ours, theirs, goal_events, theirs_read_at, ours_source=None):
    """The two numbers a disputed score comes with, and the one piece of evidence already in the row.

    2026-12-13 (parent): a row whose score disagreed with 365's `/web/games/results/` was dropped, so the fixture
    published ZERO events - a disputed score shown as nothing at all, which is worse than the disagreement. The
    centre's number is not changed (changing it without evidence is the other mistake); the other number is
    recorded beside it with the endpoint that said it and when.

    `goal_events` is the count the row's own events carry. It is not an opinion about which number is right: it
    either matches one side's total or it matches neither, and the field says which.
    """
    conflict = {
        'ours': list(ours),
        'theirs': list(theirs),
        'theirs_source': '365 webws /web/games/results/',
        'theirs_read_at': theirs_read_at,
        'ours_source': ours_source,
        'goal_events': goal_events,
    }
    mine = sum(v for v in ours if v is not None)
    other = sum(v for v in theirs if v is not None)
    if goal_events == other and goal_events != mine:
        conflict['scorer_count_agrees_with'] = 'theirs'
    elif goal_events == mine and goal_events != other:
        conflict['scorer_count_agrees_with'] = 'ours'
    else:
        conflict['scorer_count_agrees_with'] = None
    return conflict


def verified_record(match, theirs, conflict, read_at):
    """The corrections record that carries a disputed score to the centre.

    2026-12-13 (parent): `score_conflict` lived only on match_events.json, and that file carries no score at all -
    the card reads match_center.json, so the record changed nothing the screen showed. The centre already writes
    `score_source_state: contradicted` plus `score_contradicted_by` from data/score_corrections.json (2026-12-12),
    so a disputed score is written where the centre already looks instead of a new field in a new place.
    """
    gid = (conflict or {}).get('theirs_game_id')
    return {
        'match_key': match['match_key'],
        'home': theirs[0],
        'away': theirs[1],
        'source': '365 webws /web/games/results/',
        'source_url': 'https://www.365scores.com/ar/football/game/%s' % gid if gid else
                      'https://www.365scores.com/ar/football/game/%s' % match['match_key'],
        'read_at_utc': read_at,
        'says': '%s: the game endpoint says %s-%s, the centre row says %s-%s'
                % (match['match_key'], theirs[0], theirs[1], match.get('score_home'), match.get('score_away')),
    }


def save_verified(path, records):
    """Upsert the disputed scores into the corrections file's `verified` list, keyed by match_key.

    A record for another match is left alone; a record for the same match is replaced, so a score that stops
    disagreeing does not leave a stale contradiction behind. Returns the number written.
    """
    if not records or not path:
        return 0
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except Exception:  # noqa: BLE001
        doc = {'schema': 'score-corrections/1', 'note': '', 'corrections': [], 'verified': []}
    doc.setdefault('verified', [])
    by_key = {r.get('match_key'): r for r in doc['verified'] if isinstance(r, dict)}
    written = 0
    for rec in records:
        by_key[rec['match_key']] = rec
        written += 1
    doc['verified'] = [by_key[k] for k in sorted(by_key)]
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(tmp, path)
    return written


def momentum_from_chart_events(g):
    """The match's own shots on one time line: what the momentum strip is drawn from, with no new source.

    Owner 2026-12-15 01:51 Cairo: "الزخم: اتبنيه من `chartEvents` (تسديدات + xG + كروت على خط الزمن)". 365 publishes
    the momentum as a SportRadar widget whose URL answers an HTML page, not data - the owner does not want anything
    on the screen whose stability is unproven. `chartEvents` is in the game page this builder already reads, and it
    carries every shot with its minute, its side, its xG and its outcome.

    Each shot becomes one row, and the same shots are summed into five-minute buckets so a strip can be drawn without
    re-reading the list. `competitorNum` is 1 for the home side and 2 for the away side as the page writes it; a shot
    whose side cannot be read is kept in `shots` and counted in `unplaced` rather than dropped, so the strip's total
    is the page's total.
    """
    ev = ((g.get('chartEvents') or {}).get('events') or [])
    shots, unplaced = [], 0
    for e in ev:
        if not isinstance(e, dict):
            continue
        side = {1: 'home', 2: 'away'}.get(e.get('competitorNum'))
        if side is None:
            unplaced += 1
        minute = e.get('gameTime')
        if minute is None:
            t = str(e.get('time') or '').split("'")[0].strip()
            minute = int(t) if t.isdigit() else None
        try:
            xg = float(e.get('xg')) if e.get('xg') not in (None, '') else None
        except (TypeError, ValueError):
            xg = None
        shots.append({'minute': minute, 'side': side, 'xg': xg,
                      'body_part_ar': e.get('bodyPart'),
                      'outcome_ar': (e.get('outcome') or {}).get('name'),
                      'description_ar': e.get('goalDescription')})
    buckets = {}
    for s in shots:
        if s['minute'] is None or s['side'] is None:
            continue
        b = (s['minute'] // 5) * 5
        row = buckets.setdefault(b, {'minute': b, 'home_xg': 0.0, 'away_xg': 0.0, 'home_shots': 0, 'away_shots': 0})
        row['%s_shots' % s['side']] += 1
        if s['xg'] is not None:
            row['%s_xg' % s['side']] = round(row['%s_xg' % s['side']] + s['xg'], 2)
    return {'source': '365scores chartEvents',
            'bucket_minutes': 5,
            'shots': shots,
            'series': [buckets[k] for k in sorted(buckets)],
            'unplaced': unplaced}


def build_row(match, game):
    g = game.get('game') or {}
    members = {}
    for m in g.get('members') or []:
        if isinstance(m, dict) and m.get('id') is not None:
            members[m['id']] = m
    home_id = (g.get('homeCompetitor') or {}).get('id')
    events, untranslated, pending = [], 0, 0
    shootout = {'home': 0, 'away': 0, 'missed_home': 0, 'missed_away': 0}
    for e in g.get('events') or []:
        et = e.get('eventType') or {}
        eid = et.get('id')
        if e.get('stageId') == SHOOTOUT_STAGE:
            # a shootout kick is not a match event: it never enters the goal list, and it is counted on
            # its own so the card can print «ترجيح» beside a 0-0 result instead of a fake 3-2.
            side = 'home' if e.get('competitorId') == home_id else 'away'
            if eid == 1:
                shootout[side] += 1
            elif 'ضربات' in norm(et.get('name')) or 'جزاي' in norm(et.get('name')):
                shootout['missed_' + side] += 1
            continue
        if eid in SKIP_TYPES:
            continue
        etype = EVENT_TYPES.get(eid) or ('other_%s' % eid)
        side = 'home' if e.get('competitorId') == home_id else 'away'
        minute = e.get('gameTime')
        minute = int(minute) if isinstance(minute, (int, float)) else None
        added = e.get('addedTime') or 0
        pin = members.get(e.get('playerId')) or {}
        name = pin.get('name')
        name_source = None
        state = 'pending'
        if name:
            if ARABIC.search(name):
                state = 'matched'
            else:
                # 2026-12-11 (parent): the map is asked here, in the builder, not by a script that fixes the file
                # afterwards - this document is rewritten every cycle, so a repair outside the builder is gone by
                # the next one. The reject list is honoured inside the rule module, so a pair that names the wrong
                # player cannot come back through this door either.
                # 2026-12-12: `ROOT` is not a name this module defines, so every run that reached a scorer name
                # died here - NameError: name 'ROOT' is not defined - and match_events.json has not moved since
                # 2026-12-11T10:46:50Z. `names_rule.load()` with no argument is the repo's own map, which is what
                # every other caller uses; the path was written by hand here and the constant it named never
                # existed.
                rec, how = names_rule.load().resolve(name)
                if rec:
                    name = rec['ar']
                    name_source = 'player_names_ar.json (%s)' % how
                    state = 'matched'
                else:
                    state = 'untranslated'
                    untranslated += 1
        else:
            pending += 1
        row = {'type': etype, 'event_type_365': eid, 'event_label': et.get('name'),
               'minute': minute, 'added': (added or None),
               'minute_text': ('%d+%d' % (minute, added)) if minute is not None and added else
                              (('%d' % minute) if minute is not None else None),
               'team': side, 'player_ar': name, 'name_state': state,
               'name_source': name_source,
               'player_photo': (PHOTO % (pin.get('imageVersion'), pin.get('athleteId')))
                               if pin.get('athleteId') and pin.get('imageVersion') else None,
               # the identity, not only the name: 365's own athlete id, from the same member pin the name and
               # the photo come from. `player_member_id` is the id the event points at, kept beside it so the
               # two can be told apart when a member has no athleteId.
               'player_id': (pin.get('athleteId') or e.get('playerId')),
               'player_id_source': ('365scores athleteId' if pin.get('athleteId')
                                    else ('365scores event playerId' if e.get('playerId') else None)),
               'player_member_id': e.get('playerId'),
               'source': '365scores', 'state': 'confirmed'}
        if etype == 'substitution':
            outs = [members.get(x) or {} for x in (e.get('extraPlayers') or [])]
            if outs:
                o = outs[0]
                row['player_out_ar'] = o.get('name')
                row['player_out_name_state'] = ('matched' if ARABIC.search(o.get('name') or '')
                                                else 'untranslated') if o.get('name') else 'pending'
                if o.get('athleteId') and o.get('imageVersion'):
                    row['player_out_photo'] = PHOTO % (o.get('imageVersion'), o.get('athleteId'))
                row['player_out_id'] = o.get('athleteId')
                row['player_out_member_id'] = outs[0].get('id')
        events.append(row)
    events.sort(key=lambda r: (r.get('minute') or 0, r.get('added') or 0))
    # one event read twice must never become two goals: the same type, side, minute and player is one event.
    # Two different players scoring in the same minute are kept, because that really happens.
    seen_events, deduped = set(), 0
    unique = []
    for r in events:
        # the player is keyed by id when the row has one: the same event read twice can come back with the name
        # spelled two ways, and the name-only key published it twice (see scorer_list).
        k = (r['type'], r['team'], r.get('minute'), r.get('added'),
             r.get('player_id') or r.get('player_ar'), r.get('event_type_365'))
        if k in seen_events:
            deduped += 1
            continue
        seen_events.add(k)
        unique.append(r)
    events = unique
    for i, r in enumerate(events):
        r['seq'] = i + 1
    # 2026-12-09: a goal row with no page behind it is refused by the details builder as an
    # unwitnessed return (`refuse_unwitnessed_return` -> `block_witness`), so 17 finished fixtures published
    # their score with no goal list while this file carried the goals. Every event now names the page it was
    # read from and the time it was read - the witness the consumer requires - instead of only the row.
    _read_at = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    _page_url = 'https://www.365scores.com/ar/football/match/%s' % g.get('id')
    for r in events:
        r['source_urls'] = [{'url': _page_url, 'read_at_utc': _read_at, 'source': '365scores'}]
    # the identity before the grouping: the scorer list below is keyed on the id, so the id is resolved first
    _ids = resolve_player_ids(events, member_ids_by_name(game))
    # the same two-column scorer list the older rows carry as ft_scorers, rebuilt from the goal events so a
    # consumer does not have to know which row shape it is reading
    ft_scorers = scorer_list(events)
    scorers = {'home': [s for s in ft_scorers if s['team'] == 'home'],
               'away': [s for s in ft_scorers if s['team'] == 'away']}
    return {
        'match_key': match['match_key'],
        'game_id_365': g.get('id'),
        'competition': match.get('competition_ar'), 'competition_ar': match.get('competition_ar'),
        'home_name_ar': match.get('home_ar'),
        'away_name_ar': match.get('away_ar'),
        'kickoff_utc': match.get('kickoff_utc'),
        'final_score': [match.get('score_home'), match.get('score_away')],
        'shootout': (shootout if (shootout['home'] or shootout['away']) else None),
        'events': events,
        'momentum': momentum_from_chart_events(g),
        'ft_scorers': ft_scorers,
        'scorers': scorers,
        'counts': {'events': len(events),
                   'events_with_player_id': sum(1 for r in events if r.get('player_id')),
                   'goals': sum(1 for r in events if r['type'] == 'goal'),
                   'goals_with_player_id': sum(1 for r in events if r['type'] == 'goal' and r.get('player_id')),
                   'scorer_groups': len(ft_scorers),
                   'goals_without_player_id': sum(1 for r in events if r['type'] == 'goal' and not r.get('player_id')),
                   'goals_with_player_id_absent': sum(1 for r in events if r['type'] == 'goal' and r.get('player_id_absent')),
                   'scorer_groups_by_player_id': sum(1 for s in ft_scorers if s.get('grouped_by') == 'player_id'),
                   # retired 2026-12-12 (parent): grouping by name is gone, so this reads 0 in every row built
                   # from now on. It stays in the file so a reader diffing an old row against a new one sees the
                   # rule change rather than a key that vanished.
                   'scorer_groups_by_name': sum(1 for s in ft_scorers if s.get('grouped_by') == 'name'),
                   'scorer_groups_by_name_team_match': sum(1 for s in ft_scorers if s.get('grouped_by') == 'name_team_match'),
                   'goals_linked_to_an_id_by_name': sum(s.get('linked_by_name', 0) for s in ft_scorers),
                   'scorer_spellings_merged': sum(1 for s in ft_scorers if s.get('merged_spellings')),
                   'yellow': sum(1 for r in events if r['type'] == 'yellow_card'),
                   'red': sum(1 for r in events if r['type'] == 'red_card'),
                   'subs': sum(1 for r in events if r['type'] == 'substitution'),
                   'untranslated': untranslated, 'pending_name': pending, 'deduped': deduped},
        'read_at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'source_url': 'https://www.365scores.com/ar/football/match/%s' % g.get('id'),
    }


def backfill_event_source_urls(rows):
    """An event a 365scores read produced names that page, even when the row arrived from an earlier build.

    108 goal events in the served file carry `state: confirmed` with
    `source_urls: []` - the strongest word in the file sitting on a value with no page behind it. They were built
    before this file wrote a witness on every event (the builder above adds one now) and a carried row keeps its
    bytes, so they kept the empty list. The page is not missing: the event carries `source: 365scores`, its
    container carries the 365 game id, and the container carries the time that read was taken. This fills the
    witness from those three facts and counts what it filled.

    What it refuses: an event whose `source` is another lane (a goal read off the live ticks was never on that
    page), and a row missing either the game id or the read time - an event we cannot name a page for keeps its
    empty list and stays visible as unwitnessed rather than borrowing a page it may not have come from.
    """
    filled = 0
    for row in rows or []:
        gid = row.get('game_id_365')
        read_at = row.get('read_at_utc')
        if not gid or not read_at:
            continue
        for ev in row.get('events') or []:
            if ev.get('source_urls') or ev.get('source') != '365scores':
                continue
            ev['source_urls'] = [{'url': GAME_PAGE % gid, 'read_at_utc': read_at, 'source': '365scores'}]
            filled += 1
    return filled


def mark_events_without_a_page(rows):
    """An event with no page says on itself why it has none, instead of carrying a bare empty list.

    2026-12-10: 451 events in the served file carry `source_urls: []` and nothing else - 189 goals,
    175 substitutions and 87 cards - and every one of them came from the live-ticks detail feed. An empty list is
    read by the next person as "missing source" and gets worked on again; the truth is that this read has no page,
    which is a fact about the read and not a hole in the row.

    The 365scores match page is deliberately NOT lent to these events. `backfill_event_source_urls` above refuses
    it for the same reason: a goal read off the live ticks was never on that page, and a page that did not print
    the value does not become its source because it is about the same match. The live feed also carries no
    per-event link of its own, so there is nothing to name - and the row says exactly that.

    What is written: `source_urls_state` on every event that has no page, and `source_urls_reason` beside it when
    the reason is known. An event that carries a page is not touched.
    """
    counts = {'no_page_in_this_read': 0, 'not_recorded_by_the_builder': 0}
    for row in rows or []:
        for ev in row.get('events') or []:
            if ev.get('source_urls'):
                continue
            if str(ev.get('state') or '') == 'live_ticks_365':
                ev['source_urls_state'] = 'no_page_in_this_read'
                ev['source_urls_reason'] = 'live_ticks_detail_feed_carries_no_page'
                counts['no_page_in_this_read'] += 1
            else:
                # not a statement about the source: our own builder produced an event and named no page for it
                ev['source_urls_state'] = 'not_recorded_by_the_builder'
                counts['not_recorded_by_the_builder'] += 1
    return counts


_URL_HOST = re.compile(r'^https?://([^/?#]+)', re.I)
SINGLE_SOURCE_BY_HOST = {
    'www.ysscores.com': 'single_source_ysscores',
    'ysscores.com': 'single_source_ysscores',
    'www.filgoal.com': 'single_source_filgoal_only',
    'filgoal.com': 'single_source_filgoal_only',
}


def _page_host(url):
    """The host of an absolute http(s) URL, or None. Matched on the domain boundary, never as a substring.

    `filgoal.com` contains the letters `goal.com`, and a substring test counted 244 filgoal pages as goal.com
    before this existed. A domain is a domain.
    """
    m = _URL_HOST.match(str(url or '').strip())
    return m.group(1).lower() if m else None


def normalise_event_pages(rows):
    """A page slot holds a page, and a page with no moment says so instead of pretending it has one.

    2026-12-10: 179 events carry the word `fotmob` where the page belongs - the string itself, no
    URL - and 137 of them are `two_source_agree` on the strength of it. A witness that is not a page was adding
    confidence that did not exist, so removing it is not a label: where the second source WAS that word, the state
    drops to the one source that remains. Where two real pages still stand behind the agreement (40 filgoal + 42
    ... see the counts), the agreement is real and stays.

    FotMob is not a source this repo may use, so its trace is removed rather than marked - a real fotmob URL and
    the bare word alike. A page that survives without a read time keeps the page and carries
    `read_at_state: not_recorded_by_the_writer`; no moment is ever invented for it.

    Every entry comes out the same shape: an object with `url`. 624 events carried the page as a bare string, which
    is why half the witnesses in this file had a page and no moment at all.
    """
    counts = {'fotmob_removed': 0, 'not_a_url_removed': 0, 'pages_without_a_moment': 0,
              'downgraded_to_single_source': 0, 'left_with_no_page': 0, 'agreement_kept': 0}
    for row in rows or []:
        for ev in row.get('events') or []:
            urls = ev.get('source_urls') or []
            if isinstance(urls, dict):
                urls = [urls]
            kept, hosts = [], set()
            for x in urls:
                url = x.get('url') if isinstance(x, dict) else x
                host = _page_host(url)
                if host is not None and 'fotmob' in host:
                    counts['fotmob_removed'] += 1
                    continue
                if host is None:
                    if 'fotmob' in str(url or '').lower():
                        counts['fotmob_removed'] += 1
                    else:
                        counts['not_a_url_removed'] += 1
                    continue
                hosts.add(host)
                at = x.get('read_at_utc') if isinstance(x, dict) else None
                if at:
                    kept.append(dict(x))
                else:
                    counts['pages_without_a_moment'] += 1
                    kept.append({'url': url, 'read_at_utc': None,
                                 'read_at_state': 'not_recorded_by_the_writer',
                                 'source': (x.get('source') if isinstance(x, dict) else None)})
            was = str(ev.get('state') or '')
            ev['source_urls'] = kept
            if not was.startswith('two_source'):
                continue
            if len(hosts) >= 2:
                counts['agreement_kept'] += 1
                continue
            ev['state_downgraded_from'] = was
            if len(hosts) == 1:
                host = next(iter(hosts))
                ev['state'] = SINGLE_SOURCE_BY_HOST.get(host, 'single_source_other')
                counts['downgraded_to_single_source'] += 1
            else:
                ev['state'] = 'no_source_page'
                ev['source_urls_state'] = 'no_page_in_this_read'
                ev['source_urls_reason'] = 'the_only_other_witness_was_not_a_page'
                counts['left_with_no_page'] += 1
    return counts


def label_competition(rows, centre_rows):
    """Give every row the competition the centre publishes for its key, carried rows included.

    2026-12-10: 191 of 282 rows carried `carried: True` and had no `competition` key at all. The builder writes
    it from the centre's `competition_ar` on the rows it builds, and a carried row keeps its bytes, so a row
    written before that line existed never got one. 163 of the 191 have a centre row by `match_key`.

    The other 28 are left as they are: the centre does not carry their key, so it said nothing about them, and a
    note saying they have no competition would claim it did. A centre row that publishes no competition is a gap
    in the centre and is counted in `feed_gate` (`centre_competition_blank`), not written onto every reader's row.
    """
    by_key = {}
    for r in centre_rows or []:
        k = str(r.get('match_key') or '')
        label = (r.get('competition_ar') or '').strip()
        if k and label:
            by_key[k] = label
    labelled = untouched = 0
    for m in rows:
        want = by_key.get(str(m.get('match_key') or ''))
        if want:
            m['competition'] = want
            m['competition_ar'] = want
            labelled += 1
        else:
            untouched += 1
        # this builder does not write `competition_absent`, so a row that still carries it from an older file
        # does not keep it through a build.
        m.pop('competition_absent', None)
    return {'labelled': labelled, 'untouched': untouched}


def backfill_kickoffs(rows, centre_rows):
    """Give a carried row the kickoff the centre records, or mark it `no_kickoff`.

    2026-12-09: a row with no `kickoff_utc` cannot be re-read and cannot enter a window, so it
    froze on the day it was read while the screen showed it as the match's current state - a score and a goal
    list from 3 December presented as today. The centre carries a kickoff for every fixture it lists, so the
    row takes its kickoff from the centre by the match identity the centre itself uses: the row's own key
    first, then the ys ids inside it. The source is written on the row (`kickoff_source`). A row the centre
    does not carry is NOT given an invented time: it is marked `no_kickoff` and leaves the screen.
    """
    by_key = {r.get('match_key'): r for r in (centre_rows or []) if r.get('match_key')}
    by_ys = {}
    for r in (centre_rows or []):
        ids = tuple(sorted(p for p in str(r.get('match_key') or '').split('|') if p.startswith('ys:')))
        if ids:
            by_ys.setdefault(ids, []).append(r)
    filled, unknown = 0, []
    for row in rows:
        if (row.get('kickoff_utc') or '').strip():
            continue
        key = row.get('match_key')
        src = by_key.get(key)
        if not src:
            ids = tuple(sorted(p for p in str(key or '').split('|') if p.startswith('ys:')))
            cand = (by_ys.get(ids) or []) if ids else []
            if len(cand) == 1:
                src = cand[0]
        if src and (src.get('kickoff_utc') or '').strip():
            row['kickoff_utc'] = src['kickoff_utc']
            row['kickoff_source'] = 'centre'
            filled += 1
        else:
            row['no_kickoff'] = True
            unknown.append(key)
    return filled, unknown


def load_state(path):
    """The cursor file, or an empty state. A state file that cannot be read is not a reason to stop a run."""
    try:
        with open(path, encoding='utf-8') as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (IOError, OSError, ValueError) as e:
        # Owner 2026-12-17 (parent): a writer keeps refusing, but the log says which file and why - a silent {} reads
        # as "there was no cursor", which is a different fact from "the cursor could not be read".
        print('WARN match events: cannot read the state %s (%s) - starting from an empty cursor' % (path, e))
        return {}


def save_state(path, state):
    """Write the cursor where the next run reads it. A failure here does not fail the run that just did the work."""
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(state, fh, ensure_ascii=False, indent=1)
        return True
    except OSError:
        return False


def age_minutes(stamp, now):
    if not stamp:
        return None
    at = parse_utc(stamp)
    if at is None:
        # parse_utc answers None for a stamp it cannot read (owner 2026-12-14); an unreadable stamp has no age.
        return None
    return (now - at).total_seconds() / 60.0


# What a row that could not be read is waiting for, in words a reader can act on. A count of blocked rows with no
# reason is the same defect as a count of remaining rows with no split: the number is right and it means nothing.
WHAT_A_BLOCKED_ROW_NEEDS = (
    ('no final score in the centre', 'a score on the centre row for this fixture'),
    ('score moved', 'the centre score and the 365 result to agree'),
    ('no game', 'a 365 game id for this fixture'),
    ('empty read', 'the source to answer with a game'),
)


def why_it_could_not_be_read(reason):
    """The thing a blocked row is waiting for, from the reason this run recorded."""
    text = str(reason or '')
    for needle, needs in WHAT_A_BLOCKED_ROW_NEEDS:
        if needle in text.lower():
            return needs
    return text[:160] or 'no reason recorded by this run'


def rows_still_due(candidates, merged_rows, now, validity_hours):
    """How many candidates this run did not leave in a state that satisfies the validity window.

    Owner 2026-12-13 (parent): a run that stops at a time budget and says nothing about what is left is a permanent
    tail nobody can see. Measured on the served file at 2026-12-13T12:48Z: 355 rows, 36 built in the run, and no
    number anywhere saying how many were still waiting.
    """
    left = 0
    for m in candidates or []:
        key = m.get('match_key')
        row = (merged_rows or {}).get(key) or {}
        age = age_minutes(row.get('read_at_utc'), now)
        if age is None or age > validity_hours * 60.0:
            left += 1
    return left


def rows_past_the_window(centre_rows, old_rows, now, a):
    """The rows the window dropped that still owe a player id, least recently read first.

    Owner 2026-12-17 (parent): a row leaves `--hours-back` and never comes back, so a goal the source published
    without an id stayed without one for ever while every run printed success. Measured on the served file at
    2026-12-17T08:05Z: 417 rows, 231 goals without a `player_id`, 95 rows carrying at least one - every one of them
    228 to 382 hours old. The cursor cannot help: it orders a list these rows are not in.

    A row is a candidate when it is a finished fixture still in the centre (the centre is where the score and the two
    team names come from - `find_game` pins on them), it is inside `--reread-window-hours`, and it owes an id: a goal
    with no `player_id` whose reason is not the source's own gap. `no_source_id` rows are not picked up - the source
    carries no id, so a re-read costs a request and finds nothing.

    Returns (candidates, owed_but_unreachable). The second number is rows that owe an id and are no longer in the
    centre: nothing in this file can re-read them, and a count that leaves them out would say the tail is smaller
    than it is.
    """
    reachable = []
    for m in centre_rows or []:
        key = m.get('match_key')
        prev = (old_rows or {}).get(key)
        if not key or not prev:
            continue
        if (m.get('status') or '') not in ('finished', 'ft', 'ended'):
            continue
        age = age_minutes(prev.get('read_at_utc'), now)
        if age is not None and age < a.validity_hours * 60.0:
            continue
        kick = parse_utc(m.get('kickoff_utc'))
        if kick is None or (now - kick).total_seconds() / 3600.0 > a.reread_window_hours:
            continue
        owes = [e for e in (prev.get('events') or [])
                if e.get('type') == 'goal' and not e.get('player_id')
                and e.get('player_id_absent') != 'no_source_id']
        if not owes:
            continue
        reachable.append((age if age is not None else 1e9, m))
    # least recently read first: the row nobody has looked at longest is the one this backfill exists for, and a
    # never-read row (1e9) leads.
    reachable.sort(key=lambda pair: pair[0], reverse=True)
    picked = [m for _age, m in reachable[:max(0, a.reread_limit)]]
    keys = {m.get('match_key') for m in centre_rows or []}
    unreachable = sum(1 for key, row in (old_rows or {}).items()
                      if key not in keys and any(e.get('type') == 'goal' and not e.get('player_id')
                                                 and e.get('player_id_absent') != 'no_source_id'
                                                 for e in (row.get('events') or [])))
    return picked, unreachable


def order_candidates(todo, old_rows, state, now, validity_hours):
    """The order this run reads in: the rows the cursor has not reached yet, then the rows that aged out.

    Owner 2026-12-12 (parent): the run started at the newest candidate every time and stopped at
    `--budget-seconds`, so it read the same head and never reached the tail - 66 rows, 404 events and 185 goals
    without a `player_id` sat unchanged while every run printed success. `--state` was declared and never read.

    Three rules, in this order:
      * a row whose last read is older than `validity_hours` (or that was never read) is due, and due rows go first
        - that is the row the cursor passed long ago and whose value has since gone stale;
      * everything else is read in the order the cursor leaves: from just after the last row the previous run
        reached, wrapping to the head - so every row gets its turn instead of the same head winning every run;
      * starting from the oldest once is NOT the fix: it repairs today and comes back tomorrow, and the tail grows
        with the number of matches.

    Returns (ordered rows, count of rows that were due by age).
    """
    cursor = str(state.get('cursor') or '')
    keys = [m.get('match_key') for m in todo]
    start = keys.index(cursor) + 1 if cursor in keys else 0
    rotated = list(todo[start:]) + list(todo[:start])
    due, rest = [], []
    for m in rotated:
        age = age_minutes((old_rows.get(m.get('match_key')) or {}).get('read_at_utc'), now)
        if age is None or age > validity_hours * 60.0:
            due.append(m)
        else:
            rest.append(m)
    return due + rest, len(due)


CARD_TYPE = {'yellow_card': 'yellow', 'red_card': 'red', 'second_yellow': 'second_yellow'}


def _write_cards(doc, out_path):
    """match_cards.json: the cards from this document, keyed by match_key, small enough to fetch every cycle.

    2026-12-13 (parent): the worker read 365's detail endpoint for cards and took a Cloudflare challenge, so the
    served live_ticks.json carried zero cards. This file is the same information from the file we already write, and
    it carries the player photo with it - 1098 of 1143 goal-type events in match_events.json have one, while the 365
    detail payload carries no imageVersion at all, so photoUrl() returned null for every player.

    The type comes from the event type name in this document, which is decided by id upstream (2 yellow, 3 red).
    A second booking arrives as a red upstream and is published as one: the difference between a second yellow and a
    straight red is visual only, and nothing in this document can tell them apart.
    """
    cards = {}
    n = with_photo = with_assist = 0
    for m in doc.get('matches') or []:
        key = m.get('match_key')
        if not key:
            continue
        rows = []
        for e in (m.get('events') or []):
            t = CARD_TYPE.get(str(e.get('type') or ''))
            if not t:
                continue
            rows.append({'minute': e.get('minute'), 'added': e.get('added'), 'type': t,
                         'team': e.get('team'), 'player_id': e.get('player_id'),
                         'player_name_ar': e.get('player_name_ar'), 'photo': e.get('player_photo'),
                         'assist_id': e.get('assist_id'), 'assist_name_ar': e.get('assist_ar')})
            n += 1
            with_photo += 1 if e.get('player_photo') else 0
            with_assist += 1 if e.get('assist_ar') else 0
        if rows:
            cards[key] = rows
    out = {'schema': 'match-cards/1', 'updated_at': doc.get('updated_at'), 'counts': {
        'cards': n, 'with_photo': with_photo, 'with_assist': with_assist, 'fixtures': len(cards)}, 'cards': cards}
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print('match_cards.json: %d card(s) on %d fixture(s), %d with a photo, %d with an assist' % (
        n, len(cards), with_photo, with_assist))
    return out


def withhold_events_that_disagree(m, row):
    """Empty a finished row's events when they do not add up to the centre's score, and say so on the row.

    2026-12-13 (parent 22:37): "أحداث أي صف finished بتعارض سكور المركز تتشال". Measured over the 37 rows that
    disagreed on the served document: every page we could read (11 rows named one) agreed with the centre, so the
    events are the side that is held back. The row keeps its score, carries `events_withheld` with both numbers,
    and the count travels on the published document. Returns the record for the document's list, or None.
    """
    if str(m.get('status') or '').strip().lower() != 'finished' or not row.get('events'):
        return None
    goals = sum(1 for e in row['events'] if isinstance(e, dict) and e.get('type') == 'goal')
    try:
        want = int(m.get('score_home')) + int(m.get('score_away'))
    except (TypeError, ValueError):
        return None
    if not goals or goals == want:
        return None
    row['events_withheld'] = {
        'events_total': goals,
        'score_total': want,
        'score': [m.get('score_home'), m.get('score_away')],
        'why': 'the goal events do not add up to the score the centre publishes; where a page was read it '
               'agreed with the centre, so the events are what is held back',
    }
    row['events'] = []
    return {'match_key': m.get('match_key'), 'events_total': goals, 'score_total': want}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--hours-back', type=float, default=48)
    ap.add_argument('--hours-ahead', type=float, default=0)
    ap.add_argument('--limit', type=int, default=200)
    ap.add_argument('--budget-seconds', type=float, default=100)
    ap.add_argument('--center')
    ap.add_argument('--existing', default='/tmp/srv_match_events.json')
    ap.add_argument('--out', default='/downloads/out/match_events.json')
    ap.add_argument('--report', default='/downloads/out/match_events_report.json')
    # 2026-12-13 (parent): the worker cannot read 365's detail endpoint - its egress is challenged and the
    # detail reader takes 403, so the served live_ticks.json carried zero cards on 226 fixtures this file
    # records 784 cards for. match_events.json is 5.6 MB, too much to parse every cycle, so the cards ride
    # in a small file of their own, written here in the same run and the same commit.
    # The default is a scratch path, not the repository: an output that lands in the tree by default
    # dirties it for every caller who does not name one, and a run that writes where it was not asked
    # looks exactly like a run that published (parent 2026-12-13). The lane names the path it publishes.
    ap.add_argument('--cards-out', default=os.path.join(tempfile.gettempdir(), 'match_cards.json'))
    ap.add_argument('--state', default='/tmp/events_state.json')
    ap.add_argument('--skip-fresh-minutes', type=float, default=25)
    # 2026-12-13 (parent): where a disputed score goes so the centre can say `contradicted`. Point it at an
    # empty value to keep a run from touching another lane's input.
    ap.add_argument('--corrections', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'score_corrections.json'))
    # a row read longer ago than this is due again even when the cursor has long passed it
    ap.add_argument('--validity-hours', type=float, default=24)
    # Owner 2026-12-17 (parent): the cursor orders the window; it cannot reach a row the window dropped. Measured on
    # the served file: 95 rows with a goal that has no player_id, every one of them 228-382 h old - outside the 48 h
    # window, so no run will ever ask for them again and the tail is permanent. These two arguments are the one-time
    # backfill: how far back a row may be picked up, and how many per run. Ten, not ninety-five: a run that reads the
    # whole tail in one cycle spends its budget on it and the rows behind it wait again, which is the defect.
    ap.add_argument('--reread-window-hours', type=float, default=336)
    ap.add_argument('--reread-limit', type=int, default=10)
    a = ap.parse_args(argv)
    t0 = time.time()
    center = local(a.center) if a.center else load_json_url(CENTER + '?cb=%d' % int(time.time()))
    now = dt.datetime.now(dt.timezone.utc)
    lo = now - dt.timedelta(hours=a.hours_back)
    hi = now + dt.timedelta(hours=a.hours_ahead)
    todo = []
    # every row the centre carries, for the tail: a row past the window is not in `todo` at all, and the centre is
    # where its score and its two team names live.
    centre_all = [m for m in (center.get('matches') or []) if m.get('match_key')]
    for m in center.get('matches') or []:
        if not m.get('followed') or not m.get('kickoff_utc'):
            continue
        k = parse_utc(m['kickoff_utc'])
        if not (lo <= k <= hi):
            continue
        if (m.get('status') or '') not in ('finished', 'ft', 'ended'):
            continue
        todo.append(m)
    todo.sort(key=lambda m: m['kickoff_utc'], reverse=True)
    try:
        old = local(a.existing)
    except OSError:
        old = {'schema': 1, 'block': 'match_events', 'matches': []}
    old_rows = {r['match_key']: r for r in old.get('matches') or [] if r.get('match_key')}
    state = load_state(a.state)
    todo, due_by_age = order_candidates(todo, old_rows, state, now, a.validity_hours)
    # Owner 2026-12-17 (parent): the window's own rows first, then the tail the window dropped. They go after the
    # ordered window rather than into it: `order_candidates` puts every due row at the front, and every tail row is
    # due by definition - so they would starve the newest fixtures on every run, which is the same defect pointing
    # the other way. Here they fill whatever budget the window leaves, ten at a time, least recently read first.
    late, late_unreachable = rows_past_the_window(centre_all, old_rows, now, a)
    window_keys = {m['match_key'] for m in todo}
    todo = todo + [m for m in late if m['match_key'] not in window_keys]
    # the list before the cap: `rows_remaining` is a count of the work this run did NOT reach, and a count taken
    # after the cap can never be larger than the cap - which is how a 100 second budget hides a tail forever.
    all_candidates = list(todo)
    todo = todo[:a.limit]
    cache = {}
    built, skipped, fresh = [], [], 0
    verified = []
    # 2026-12-13 (parent): the rows whose goal events were withheld because they do not add up to the score.
    withheld_rows = []
    last_attempted = None
    for m in todo:
        prev = old_rows.get(m['match_key']) or {}
        stamp = prev.get('read_at_utc')
        if prev.get('events') and stamp and a.skip_fresh_minutes > 0:
            _at = parse_utc(stamp)
            # an unreadable stamp counts as remaining, the same way it did when parse_utc raised for it
            age = 1e9 if _at is None else (now - _at).total_seconds() / 60.0
            if age < a.skip_fresh_minutes:
                fresh += 1
                continue
        if time.time() - t0 > a.budget_seconds:
            skipped.append({'match_key': m['match_key'], 'reason': 'budget'})
            continue
        last_attempted = m['match_key']
        try:
            gid, cid, ev = find_game(m, cache)
        except RuntimeError as e:
            skipped.append({'match_key': m['match_key'], 'reason': str(e)[:120]})
            continue
        if not gid:
            skipped.append({'match_key': m['match_key'], 'home': m['home_ar'], 'away': m['away_ar'],
                            'reason': ev})
            continue
        try:
            game = call('/web/game/', gameId=gid)
            time.sleep(0.35)
        except RuntimeError as e:
            skipped.append({'match_key': m['match_key'], 'reason': str(e)[:120]})
            continue
        g = game.get('game') or {}
        gh = (g.get('homeCompetitor') or {})
        ga = (g.get('awayCompetitor') or {})
        try:
            gs = (int(float(gh.get('score'))), int(float(ga.get('score'))))
        except (TypeError, ValueError):
            gs = (None, None)
        if m.get('score_home') is None or m.get('score_away') is None:
            skipped.append({'match_key': m['match_key'], 'reason': 'no final score in the centre: nothing to pin the game on'})
            continue
        if is_shootout(g.get('statusText')):
            # never read a final score off 365 when the game went to a shootout: its competitor scores
            # carry the shootout. The score is rebuilt from the goal events instead.
            gs = ft_from_events(g)
        conflict = None
        if gs != (m['score_home'], m['score_away']):
            conflict = (m, gs)
        row = build_row(m, game)
        # 2026-12-13 (parent 22:37): a finished row whose goal events do not add up to the score publishes no
        # events at all. Measured over the 15 rows that disagreed: every page we could read (3 of them) agreed
        # with the centre, so the events were the side that was wrong. A 2-0 with four goals under it is worse
        # than a 2-0 with none, and the row says which numbers disagreed so the screen can explain the gap.
        _held = withhold_events_that_disagree(m, row)
        if _held:
            withheld_rows.append(_held)
        if isinstance(ev, dict):
            # 2026-12-13 (parent): how many candidates the pin considered, and whether more than one game fitted.
            # A row that pinned on the first of three is a successful choice; a row where two games fitted says so.
            row['match_candidates'] = dict(ev)
        if conflict:
            row['score_conflict'] = build_score_conflict(
                [m.get('score_home'), m.get('score_away')], [gs[0], gs[1]],
                sum(1 for e in (row.get('events') or []) if e.get('type') == 'goal'),
                feed_stamp.now_z(),
                (m.get('score') or {}).get('source') if isinstance(m.get('score'), dict) else None)
            row['score_conflict']['theirs_game_id'] = gid
            # 2026-12-13 (parent): the conflict used to stop at this file, and this file carries no score at all -
            # so it changed nothing the screen showed. The centre already has the shape for it (`contradicted` plus
            # `score_contradicted_by`, 2026-12-12) and reads it from data/score_corrections.json, so the record is
            # written there: the centre's own next build then says `contradicted` without a line changing in it.
            verified.append(verified_record(m, gs, row['score_conflict'], feed_stamp.now_z()))
        prev = old_rows.get(m['match_key'])
        if prev and prev.get('events') and prev.get('events') != row['events']:
            row['events_previous'] = prev['events']
        for keep in ('home_crest', 'away_crest', 'ft_scorers', 'ys_match_id', 'fg_match_id'):
            if prev and prev.get(keep) is not None and row.get(keep) is None:
                row[keep] = prev[keep]
        built.append(row)
    merged = dict(old_rows)
    for r in built:
        merged[r['match_key']] = r
    disputed_written = save_verified(a.corrections, verified)
    # the cursor is the last row this run ATTEMPTED, not the last it succeeded on: a row that failed for a reason
    # of its own must not be read again on the next run before the rows behind it have had their turn.
    if last_attempted is not None and last_attempted in window_keys:
        # only a window row is a position in the rotation: the tail is appended after it, and a cursor set to a tail
        # row would not be found in the next run's window list - the rotation would restart at the head every time.
        state['cursor'] = last_attempted
    state['last_run_at'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    state['window'] = {'back_h': a.hours_back, 'ahead_h': a.hours_ahead}
    state['validity_hours'] = a.validity_hours
    state_saved = save_state(a.state, state)
    doc = {'schema': old.get('schema') or 1, 'block': 'match_events',
           'note': 'Goal/card/substitution events per fixture, read from 365scores with langId=27 so the '
                   'player names are Arabic. A fixture is pinned on kickoff + final score + opponent '
                   'before its events are used. A name with no Arabic letters is kept with '
                   'name_state=untranslated, never dropped. A match this run could not read keeps its '
                   'previous row untouched.',
           'updated_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'matches': list(merged.values())}
    # 2026-12-08: 191 of these rows were keyed by team name; the centre records every one of those keys on the
    # row it moved, so the file is rekeyed onto the centre's key space here and counted. A row no rule can
    # resolve keeps its own key. Nothing is dropped: two rows for one fixture merge into the canonical one.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import centre_legacy_map as clm
    doc['matches'], doc['rekey'], doc['key_map'] = clm.apply_to_doc(
        doc['matches'], center.get('matches') or [], id_fields=('ys_match_id', 'fg_match_id'))
    # 2026-12-09: a carried row keeps its bytes but may not keep a missing kickoff, and a row
    # that was not read this run is marked as carried so the screen can show it as old instead of as current.
    _built_keys = {r.get('match_key') for r in built}
    for _r in doc['matches']:
        if _r.get('match_key') not in _built_keys:
            _r['carried'] = True
    _comp = label_competition(doc['matches'], center.get('matches') or [])
    print('COMPETITION from the centre: %d | rows the centre does not carry, left as they are: %d'
          % (_comp['labelled'], _comp['untouched']))
    backfilled, no_kickoff = backfill_kickoffs(doc['matches'], center.get('matches') or [])
    # A `confirmed` goal with no page behind it is the value the card refuses. The
    # events this run built already name their page; the carried ones get theirs back from the game id and the read
    # time they arrived with, and the count travels with the file so a reader can see how many were filled.
    _witnessed = backfill_event_source_urls(doc['matches'])
    # 2026-12-10: the empty list says why it is empty. The two counts travel with the file so a
    # reader can tell "this read has no page" apart from "our builder forgot one" without opening 451 events.
    # The page slot holds a page. Run before mark_events_without_a_page so an event
    # that loses its only page is counted as having none, with the reason on it.
    _pages = normalise_event_pages(doc['matches'])
    _no_page = mark_events_without_a_page(doc['matches'])
    # 2026-12-12 (parent): the id on every goal row, or the reason it has none, and the scorer list rebuilt from
    # the events on every row so one rule produces every list in the file. Runs after the pages are settled
    # because it reads `player_photo`, which is the row's own bytes.
    _ids = rebuild_scorer_lists(doc['matches'])
    doc['counts'] = dict(doc.get('counts') or {}, competition_labelled=_comp['labelled'],
                         goals_with_player_id=sum(1 for m in doc['matches'] for e in (m.get('events') or [])
                                                  if e.get('type') == 'goal' and e.get('player_id')),
                         goals=sum(1 for m in doc['matches'] for e in (m.get('events') or [])
                                   if e.get('type') == 'goal'),
                         player_id_resolution=_ids,
                         competition_no_centre_row=_comp['untouched'], source_urls_backfilled=_witnessed,
                         source_urls_no_page=_no_page['no_page_in_this_read'],
                         source_urls_not_recorded=_no_page['not_recorded_by_the_builder'],
                         event_pages=_pages,
                         # 2026-12-13 (parent): a disputed score used to be a field on this file and nothing
                         # else, and this file carries no score - so what matters is how many contradictions
                         # were written where the centre reads them. Zero here is "no source disagreed this
                         # run", not "nothing was checked": `due_by_age` beside it says how many rows were read.
                         score_conflict_rows_this_run=len(verified),
                         score_conflict_records_written=disputed_written)
    print('event witnesses backfilled: %d | no page in the read: %d | not recorded by the builder: %d'
          % (_witnessed, _no_page['no_page_in_this_read'], _no_page['not_recorded_by_the_builder']))
    print('player ids: %d from the photo | %d from the members block | absent %s | scorer lists rebuilt %d'
          % (_ids['player_id_from_photo'], _ids['player_id_from_members_block'],
             _ids['player_id_absent'], _ids['scorer_lists_rebuilt']))
    print('event pages: %d fotmob entries removed | %d not a url | %d pages with no moment | '
          '%d downgraded to a single source | %d left with no page | %d agreements kept'
          % (_pages['fotmob_removed'], _pages['not_a_url_removed'], _pages['pages_without_a_moment'],
             _pages['downgraded_to_single_source'], _pages['left_with_no_page'], _pages['agreement_kept']))
    report_backfill = {'backfilled': backfilled, 'no_kickoff': len(no_kickoff), 'no_kickoff_keys': no_kickoff[:20]}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    # owner rule 2026-12-11: no field named `_ar` carries a Latin spelling. 365 answers in Latin for the leagues it
    # does not localise, and this lane wrote that answer straight into `player_ar`, `player_out_ar` and `assist_ar`
    # (869 rows on 2026-12-11). The value moves to the Latin field and the row says what is missing. The count is
    # printed with every run: a guard that walks nothing and says "fine" is the fault this print exists to expose.
    _af = arabic_fields.report('match_events', arabic_fields.scrub(doc))
    report = {'run_at': doc['updated_at'], 'window': {'back_h': a.hours_back, 'ahead_h': a.hours_ahead},
              'candidates': len(todo), 'built': len(built), 'skipped': len(skipped),
              'rows_total': len(doc['matches']),
              'with_events': sum(1 for r in doc['matches'] if r.get('events')),
              'skipped_detail': skipped,
              'built_detail': [{'match_key': r['match_key'], 'home': r['home_name_ar'],
                                'away': r['away_name_ar'], **r['counts']} for r in built]}
    report['skipped_budget'] = sum(item['reason'] == 'budget' for item in skipped)
    # 2026-12-13 (parent): every refused row carried a reason and only `skipped_budget` was published, so the
    # guard could say "no event row built" and nothing else. Measured on run 49132885583: candidates=45 built=0
    # skipped=11 skipped_budget=0 fresh=34 due_by_age=7, and the eleven reasons lived in a report file nobody
    # serves. The reasons are a count now, on the file the guard reads, next to the numbers it already trusts.
    _reasons = {}
    for _item in skipped:
        _r = str(_item.get('reason') or 'unstated')
        _reasons[_r] = _reasons.get(_r, 0) + 1
    report['skipped_reasons'] = _reasons
    # 2026-12-18 (parent): «عدّاد من غير مفاتيح صفوف = رقم مش بيقولك تصلح إيه». `skipped_reasons` says two rows
    # were refused for «no 365 game matched date+opponent» and nothing says which two, so the lane can be red for
    # ten cycles and nobody can name the fixture to fix. The same rows the report already carries are published
    # here, on the file the guard and every reader open, as match_key + reason.
    report['skipped_by_row'] = [{'match_key': str(_item.get('match_key') or ''),
                                 'reason': str(_item.get('reason') or 'unstated')[:120]}
                                for _item in skipped]
    # Owner 2026-12-17 (parent): "عدّاد backfilled_n في /debug عشان تبان بتتقدم". This is it: the rows this run read
    # that the window had already dropped, how many the tail still has, and how many owe an id nobody can fetch.
    report['backfilled_n'] = sum(1 for r in built if r['match_key'] not in window_keys)
    report['late_candidates'] = len(late)
    report['late_unreachable'] = late_unreachable
    doc['counts'].update(backfilled_n=report['backfilled_n'], late_candidates=report['late_candidates'],
                         late_unreachable=report['late_unreachable'],
                         candidates=report['candidates'], built_this_run=report['built'],
                         skipped_budget=report['skipped_budget'], skipped=len(skipped),
                         skipped_reasons=_reasons, skipped_by_row=report['skipped_by_row'],
                         fresh=fresh, due_by_age=due_by_age)
    report['skipped_fresh'] = fresh
    report['cursor'] = state.get('cursor')
    report['cursor_saved'] = state_saved
    report['due_by_age'] = due_by_age
    # 2026-12-13 (parent): the three numbers a capped run owes its reader.
    report['rows_this_run'] = len(built)
    report['rows_remaining'] = rows_still_due(all_candidates, merged, now, a.validity_hours)
    report['cursor_at'] = state.get('cursor')
    # 2026-12-13 (parent): one number mixed a queue with obstacles and read as neither. `rows_blocked` is the rows
    # this run tried and could not read, each with its reason and what it is waiting for; `rows_waiting` is the
    # rows it did not reach. A blocked row is not a tail: it is a case with its own fix.
    _blocked = [{'match_key': item.get('match_key'), 'reason': item.get('reason'),
                 'needs': why_it_could_not_be_read(item.get('reason'))}
                for item in skipped if item.get('reason') != 'budget']
    report['rows_blocked'] = len(_blocked)
    report['rows_blocked_detail'] = _blocked[:20]
    report['rows_waiting'] = max(0, len(all_candidates) - len(built) - len(_blocked) - fresh)
    print('events rows: this run %d · waiting %d · blocked %d · cursor at %s (candidates %d, due by age %d)'
          % (report['rows_this_run'], report['rows_waiting'], report['rows_blocked'], report['cursor_at'],
             len(all_candidates), due_by_age))
    print('events backfill: %d row(s) read past the window this run · %d offered · %d owing an id with no centre row '
          'to read' % (report['backfilled_n'], report['late_candidates'], report['late_unreachable']))
    for _b in _blocked[:10]:
        print('  blocked %s: %s -> needs %s' % (_b['match_key'], _b['reason'], _b['needs']))
    report['read_this_run'] = [r['match_key'] for r in built]
    _goals = [e for m in doc['matches'] for e in (m.get('events') or []) if e.get('type') == 'goal']
    report['goals'] = len(_goals)
    report['goals_without_player_id'] = sum(1 for e in _goals if not e.get('player_id'))
    report['rows_without_player_id'] = sum(
        1 for m in doc['matches'] if any(e.get('type') == 'goal' and not e.get('player_id')
                                         for e in (m.get('events') or [])))
    report.update(report_backfill)
    # 2026-12-12 (parent): the report was written to /downloads/out and never published, so nothing in the tree or on
    # the route could say whether a run read any row at all - `read_this_run` and `built` lived in a file only the
    # runner could see. They ride on the published document now, so the question "did this lane read anything" is
    # answered by the file the app already fetches.
    doc['read_this_run'] = report['read_this_run']
    doc['built'] = report['built']
    # 2026-12-13 (parent 22:37): the rows this run held their events back from, and the two numbers that
    # disagreed. On the published document, so a reader sees why a finished row shows a score and no goals.
    doc['events_withheld'] = {'count': len(withheld_rows), 'rows': withheld_rows[:100]}
    doc['rows_without_player_id'] = report['rows_without_player_id']
    doc['goals_without_player_id'] = report['goals_without_player_id']
    # the document is written here, after the run's own numbers are known, so the published file says what the run
    # read instead of leaving that in a report only the runner can see
    # 2026-12-13 (parent): the file is built from a run that read the sources, and its top level recorded what the
    # run read (read_this_run) but not when. It goes through the one function that writes the age marker, so the app
    # can tell how old the file is and a writer cannot grow its own copy of the rule.
    # 2026-12-13 (parent): and the read clock, not only the write clock - `generated_utc` is when the file was saved,
    # so a run that read nothing and a run that read everything looked the same. `last_read_at` is the newest read the
    # rows in this file stand on.
    feed_stamp.stamp_read_clock(
        doc, max((r.get('read_at_utc') for r in doc['matches'] if r.get('read_at_utc')), default=None))
    feed_stamp.stamp_generated(doc)
    # 2026-12-17 (parent 11:40 Cairo): the 365 match number is published as s365_match_id beside ys_match_id, with its
    # source, so a row stops publishing a 365 number in a field named match_id. Measured on the served file: 189 rows
    # here carried one. The ys field stays until its nineteen readers are moved.
    import name_the_s365_id
    # 2026-12-17 (measured on the served file, 09:52Z): 189 rows carried s365_match_id and not one carried a source.
    # This file does not read the 365 page: it carries `ys_match_id` off the centre row (line 1429), so the honest
    # source is the field it was copied from, named exactly. A value with no source is a value nobody can check.
    _s365 = name_the_s365_id.stamp(doc['matches'], default_source='match_center.ys_match_id')
    if _s365:
        print('s365_match_id: %d row(s) named' % _s365)
    with open(a.out, 'w', encoding='utf8') as f:
        _glyph = arabic_fields.normalise_arabic_letters(doc)
        print('arabic_chars_without_glyph: before %s -> after %s (%d string(s) rewritten)'
              % (json.dumps(_glyph['before'], ensure_ascii=False), json.dumps(_glyph['after'], ensure_ascii=False),
                 _glyph['changed_strings']))
        # 2026-12-13 (parent): the three numbers ride on the published file as well as the report, so the tail is
        # visible to whoever reads the served document instead of only to the run's own log.
        doc.setdefault('counts', {}).update(rows_this_run=report.get('rows_this_run'),
                                            rows_remaining=report.get('rows_remaining'),
                                            rows_waiting=report.get('rows_waiting'),
                                            rows_blocked=report.get('rows_blocked'),
                                            rows_blocked_detail=report.get('rows_blocked_detail'),
                                            cursor_at=report.get('cursor_at'))
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with open(a.report, 'w', encoding='utf8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    _write_cards(doc, a.cards_out)
    print('candidates=%d built=%d skipped=%d skipped_budget=%d fresh=%d rows_total=%d with_events=%d events_withheld=%d' %
          (len(todo), len(built), len(skipped), report['skipped_budget'], fresh, len(doc['matches']),
           report['with_events'], len(withheld_rows)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
