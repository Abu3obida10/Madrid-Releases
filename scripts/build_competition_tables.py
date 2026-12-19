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
import feed_stamp
import ar_text as ar  # the one Arabic fold: a comparison key and nothing else
import competition_display  # one name per competition, one owner for the rule
import declared_drops  # a shrink is allowed only where the manifest names every leaf it removes
from standings_corrections import renamed_rows, verified_corrections
import name_corrections  # the Arabic name table and the rule that applies it, one owner for every lane
import scorer_name_corrections  # the rows whose Arabic name is wrong: no name, the Latin one, and why
import os
import re
import sys
import time
import socket
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_match_table import norm, season_name  # one season reader for both table writers
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
import team_names  # one name per team id, decided once - the table rows are keyed by the source's competitor id

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
STANDINGS = 'https://webws.365scores.com/web/standings/?' + P + '&competitions=%s'
STATS = 'https://webws.365scores.com/web/stats/?' + P + '&competitions=%s'

OUT_STANDINGS = os.path.join(ROOT, 'competition_standings.json')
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
    # the canonical spelling was the one spelling not linked, so it was published unreachable
    # with no rows while three alternates of the same competition each carried 16. A screen keyed on the canonical
    # name - the name the feed's own canonical map uses - opened the standings screen to nothing.
    ('كأس الكونفدرالية الإفريقية', '627', 'الكونفدرالية الافريقية', 'the canonical spelling; 4 groups x 4, the same table the alternates carry'),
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
    ('الدوري القطري', '408', 'الدوري القطري', 'verified 2026-12-07: id 8435 is sportId 8 (not football); 408 is the football league'),
    ('الدوري البرازيلي', '113', 'الدوري البرازيلي الدرجة الأولى', 'verified 2026-12-06 via search'),
    ('دوري الدرجة الأولى الإنجليزي', '1', 'تشامبيونشيب', 'verified: 24 rows'),
    ('تشامبيونز شيب', '1', 'تشامبيونشيب', 'same competition, the spelling his favourites list uses'),
    # 12 live matches carry this spelling and the screen looked it up and found nothing, while
    # the same competition was served under two other spellings. data/competition_alias_table.json rule 5 says
    # تشامبيون شيب owns both centre strings, so this is the same competition under a third name, not a new one.
    ('الدوري الإنجليزي | الدرجة الأولى', '1', 'تشامبيونشيب',
     'alias: the alias table rule 5 says تشامبيون شيب owns both centre strings; 12 live matches carry it'),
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
    # The competition-id table (2026-12-08): four spellings on the list are competitions this build already
    # publishes under another name, and four are competitions with no entry yet but a verified 365 id. The three the
    # left alone - the Iraqi First Division (a different 20-club competition, not id 6822), the Intercontinental
    # Cup and the UAE Super Cup (no competition by those names on 365) - keep no id and stay name-only.
    ('الدوري المغربي', '557', 'الدوري المغربي',
     'alias: same competition as البطولة المغربية الاحترافية إنوي (owner 2026-12-08); 365 names id 557 الدوري المغربي'),
    ('الدوري التركي الممتاز', '78', 'الدوري التركي',
     'alias: same competition as الدوري التركي (owner 2026-12-08); 18 rows'),
    ('الرابطة المحترفة الجزائرية الأولى', '560', 'الدوري الجزائري',
     'alias: same competition as الرابطة الجزائرية المحترفة لكرة القدم (owner 2026-12-08); 16 rows'),
    ('دوري أبطال الخليج', '8400', 'دوري أبطال الخليج للأندية',
     'the spelling his list uses for id 8400 (owner 2026-12-08); 12 rows in 3 groups'),
    ('دوري أبطال الخليج للأندية', '8400', 'دوري أبطال الخليج للأندية',
     'alias: the same competition under the longer feed spelling (owner 2026-12-08); 12 rows'),
    ('الدوري البولندي الممتاز', '153', 'الدوري البولندي الممتاز',
     'verified 2026-12-08: 365 answers id 153 with the same name, 18 rows'),
    ('الدوري السوداني الممتاز', '5481', 'الدوري السوداني',
     'verified 2026-12-08: 365 answers id 5481 as الدوري السوداني, 33 rows'),
    ('الدوري الكرواتي الممتاز', '158', 'الدوري الكرواتي - الدرجة الأولى',
     'verified 2026-12-08: 365 answers id 158 as الدوري الكرواتي - الدرجة الأولى, 10 rows'),
    ('دوري السوبر الدنماركي', '119', 'الدوري الدنماركي الممتاز',
     'verified 2026-12-08: 365 answers id 119 as الدوري الدنماركي الممتاز, 12 rows'),
]

# every id below was verified one at a time against 365scores' own competition record and standings
# response - the name it answers with has to be the competition the feed names, and the country has to be the one it
# belongs to. A competition 365 has but serves no table for is linked anyway, so it publishes as no_table with a reason
# instead of looking like a miss. This file is the only place a new id comes from; nothing here is a guess by name.
VERIFIED_IDS = os.path.join(ROOT, 'data', 'competition_ids_verified.json')
VERIFIED = {}
if os.path.exists(VERIFIED_IDS):
    _verified_doc = json.load(open(VERIFIED_IDS, encoding='utf-8'))
    # 2026-12-10: the label printed one date for every entry, 2026-12-07, which is the date the file was first
    # written. Fifteen of the entries record their own date and all fifteen differ from it; the other nineteen
    # record none. The label now prints the date the entry carries, and says when the only date it has is the
    # file's, so a reader can tell a checked date from an inherited one.
    _file_date = str(_verified_doc.get('verified_at') or '')[:10]
    for _e in (_verified_doc.get('entries') or []):
        VERIFIED[_e['feed_name']] = _e
        _own = str(_e.get('verified_at') or '')[:10]
        if _own:
            _stamp = 'verified %s' % _own
        elif _file_date:
            _stamp = 'verified %s (file date)' % _file_date
        else:
            _stamp = 'verified, date not recorded'
        LINK.append((_e['feed_name'], str(_e['competition_id']), _e['answered_name_ar'],
                     '%s: %s' % (_stamp, (_e.get('note') or ''))))

# competitions with no 365 competition we could verify: published as unreachable, not guessed
# A competition the feed carries that no id has been verified for yet: published as unreachable with a reason, never
# dropped and never guessed. Computed from the canonical map so a new competition cannot slip out of the tables file.
UNREACHABLE = {}
try:
    _canon = json.load(open(os.path.join(ROOT, 'data', 'competition_canonical.json'), encoding='utf-8'))
    _linked = {_row[0] for _row in LINK}
    for _c in (_canon.get('competitions') or []):
        _n = _c.get('name_ar')
        if _n and _n not in _linked:
            UNREACHABLE[_n] = ('no verified 365 id yet: it stays name-only until someone confirms one against 365s '
                               'own competition record')
except (IOError, OSError, ValueError):
    pass


# A competition 365 does not carry at all can never get an id, and publishing it as unreachable says the wrong thing:
# unreachable means we could not confirm an id, while these were checked and the source has no such competition. The
# record lives in a data file with the source answer that was read, so a later reader can re-check it.
NO_TABLE_NAMES = {}
try:
    _nt = json.load(open(os.path.join(ROOT, 'data', 'competition_no_table_names.json'), encoding='utf-8'))
    for _e in (_nt.get('entries') or []):
        if _e.get('name'):
            NO_TABLE_NAMES[_e['name']] = _e.get('why') or 'the source does not carry this competition'
except (IOError, OSError, ValueError):
    pass


def empty_state_for(name, unreachable_reason):
    """The state an empty competition publishes with.

    A competition the source does not carry is not the same thing as a competition
    whose id we could not confirm. Both have no rows, but only one of them is our gap, and a screen that says "we could
    not reach it" about a competition that does not exist in the source tells the viewer to wait for something that
    will never arrive. So a name recorded in data/competition_no_table_names.json publishes as no_table, and everything
    else keeps the unreachable state it had.
    """
    typed = type_says_no_table(name)
    if typed:
        return 'no_table_in_source', typed
    if name in NO_TABLE_NAMES:
        return 'no_table', NO_TABLE_NAMES[name]
    return 'unreachable', unreachable_reason


# Parent 2026-12-13: a friendly has no standings table in any source, and publishing it `unreachable` tells the viewer
# to wait for something that will never arrive. The type decides the state before any read, so no request is spent on
# a competition that cannot have a table. A knockout cup has no league table either.
FRIENDLY_MARKERS = ('ودية', 'وديه')
KNOCKOUT_MARKERS = ('خروج مغلوب',)


def type_says_no_table(name):
    """Why this competition's type has no table in any source, or None when the type can have one."""
    n = norm(name or '')
    for m in FRIENDLY_MARKERS:
        if norm(m) in n:
            return ('مباراة ودية: مفيش جدول ترتيب لمباراة ودية في أي مصدر، فالمسابقة مش «مش قادرين نوصلها» - '
                    'مفيش جدول لها من الأصل')
    for m in KNOCKOUT_MARKERS:
        if norm(m) in n:
            return 'خروج مغلوب: المسابقة بتلعب أدوار إقصاء ومفيش لها جدول دوري في أي مصدر'
    return None


def names_agree(a, b):
    """Whether two competition names are one competition written differently - only when someone recorded that they are.

    Parent 2026-12-13, two instructions that pull opposite ways, resolved the safe way round: a last attempt that
    answered 200 with a table must publish `ok` and the rows, and a competition published under the wrong name is
    worse than one published with no rows at all. So the difference is never accepted by resemblance. Four
    competitions answer under a name that differs from ours by a word or a word order ('الدوري الأردني' for 'الدوري
    الأردني للمحترفين', 'الدوري البلجيكي الدرجة الأولى' for 'الدوري البلجيكي', 'دوري الدرجة الأولى التشيكي' for
    'الدوري التشيكي الدرجة الأولى'). Each of those may publish the rows the moment the pair is recorded in
    data/competition_name_aliases.json with who confirmed it; until then the name is a refusal, and the refusal says
    `no_competition` rather than `unreachable` because the network answered and the name did not.

    Two names that are the same after `norm` are the same name, not an alias, and need no record.
    """
    na, nb = norm(a or ''), norm(b or '')
    if not na or not nb:
        return False
    if na == nb:
        return True
    return (a, b) in _NAME_ALIASES or (b, a) in _NAME_ALIASES


def load_name_aliases():
    """The confirmed name differences: (source_name, our_name) pairs somebody recorded, with who and when.

    A record, not a similarity score. The file is empty until a person reads the source page and says the two names
    are one competition; the build cannot decide that by comparing strings, which is how one competition's table ends
    up under another's name.
    """
    try:
        with open(os.path.join(ROOT, 'data', 'competition_name_aliases.json'), encoding='utf-8') as fh:
            entries = json.load(fh).get('entries') or []
    except (OSError, ValueError):
        return set()
    out = set()
    for e in entries:
        if isinstance(e, dict) and e.get('source_name') and e.get('our_name'):
            out.add((e['source_name'], e['our_name']))
    return out


_NAME_ALIASES = load_name_aliases()


def previous_standings():
    """The published standings as they stand, so a state that changes records the state it replaced.

    Parent 2026-12-13: the state has to be computed from the last actual attempt, never inherited. The build writes a
    fresh document, so without reading the published one there is nothing to compare against and a wrong state from an
    older run would disappear without a trace instead of being named in `previous_status`.
    """
    try:
        with open(OUT_STANDINGS, encoding='utf-8') as fh:
            return json.load(fh).get('competitions') or {}
    except (OSError, ValueError):
        return {}


def store_competition(doc, name, rec, prev):
    """Write one competition's record, naming the state it replaced when the state changed."""
    old = (prev.get(name) or {}).get('status')
    if old and old != rec.get('status'):
        rec['previous_status'] = old
    doc['competitions'][name] = rec


# scorers file competition names -> the feed's competition string
# Two competitions have no scorer stats page at all. The English list once carried rows under their keys
# anyway - stale copies from a build that republished what it could not refetch, which is how the Egyptian
# Premier League's players ended up under the Spanish Super Cup. No stats page means no scorers to publish:
# the competition is no_source with that reason, whatever rows the upstream file happens to still hold.
NO_STATS_PAGE = {
    'كأس السوبر الإسباني': 'the FotMob league this build fell back on (139) has no stats page, and the rows that once '
                           'sat under this key were stale copies of another competition. 365 does have this '
                           'competition\'s own list: /web/stats/?competitions=15 answers 10 goals (leader رافينيا) and '
                           '7 assists (leader فيرمين لوبيز) on 2026-12-07. It is not served from here because '
                           'competition_scorers.json reads league_scorers_ar.json, which does not carry id 15 yet',
    'الدوري السوداني الممتاز': '365 answers id 5481 with competitorsStats only - 33 rows of goals scored, goals '
                               'conceded and clean sheets - and no athletesStats block at all on 2026-12-08, so the '
                               'source has no player scorer list for this competition. The request is the right one '
                               '(the id, the country and the team names all answer), the player table is not there',
    'كأس السوبر السعودي': 'the FotMob league this build fell back on (10074) has no stats page, and the rows that '
                          'once sat under this key were stale copies of another competition. 365 does have this '
                          'competition\'s own list: /web/stats/?competitions=6164 answers 10 goals (leader فرانك '
                          'كيسي) and 6 assists (leader رياض محرز) on 2026-12-07. It is not served from here because '
                          'competition_scorers.json reads league_scorers_ar.json, which does not carry id 6164 yet',
}

# Competitions whose scorer and assist lists exist at 365 and are still not served from this file, because
# competition_scorers.json reads league_scorers_ar.json and that file does not carry their 365 id yet. The
# reason says which list exists, how many rows it had and who led it, and where the gap actually is, so the
# next reader does not re-derive it and nobody reads "no_source" as "the source has nothing".
# Measured 2026-12-07 with /web/stats/?<common query>&competitions=<id>, list id 1 = الأهداف, list id 3 = صناعة.
SCORER_LIST_NOT_SERVED = {
    'كأس السوبر الإسباني': ('365 has this competition\'s own list: /web/stats/?competitions=15 answers 10 goals '
                            '(leader رافينيا) and 7 assists (leader فيرمين لوبيز) on 2026-12-07. What has no stats page '
                            'is the FotMob league this build fell back on (139), and the rows that once sat under this '
                            'key were stale copies of another competition. Not served here because '
                            'competition_scorers.json reads league_scorers_ar.json, which does not carry id 15 yet'),
    'كأس السوبر السعودي': ('365 has this competition\'s own list: /web/stats/?competitions=6164 answers 10 goals '
                          '(leader فرانك كيسي) and 6 assists (leader رياض محرز) on 2026-12-07. What has no stats page '
                          'is the FotMob league this build fell back on (10074), and the rows that once sat under this '
                          'key were stale copies of another competition. Not served here because '
                          'competition_scorers.json reads league_scorers_ar.json, which does not carry id 6164 yet'),
    'كأس السوبر الإيطالي': ('365 answers id 23 as السوبر الإيطالي with no standings (a single-match cup has no table) '
                           'but it does have the list: /web/stats/?competitions=23 answers 4 goals (leader ديفيد نيريس) '
                           'and 3 assists (leader أليساندرو باستوني) on 2026-12-07. Not served here because '
                           'competition_scorers.json reads league_scorers_ar.json, which does not carry id 23 yet'),
    'دوري الأمم الأوروبية': ('365 has this competition\'s list: /web/stats/?competitions=7016 answers 20 goals '
                            '(list id 1, الأهداف) and 20 assists (list id 3, صناعة) on 2026-12-07, and the four level '
                            'keys this file used to carry (المستوى A-D) were name-only. Not served here because '
                            'competition_scorers.json reads league_scorers_ar.json, which does not carry id 7016 yet'),
}

SCORERS_ALIAS = {
    'الدوري الإنجليزي الممتاز': 'الدوري الإنجليزي',
    'الدوري المصري الممتاز': 'الدوري المصري',
    'الدوري السعودي للمحترفين': 'الدوري السعودي',
    'كأس الكونفدرالية الأفريقية': 'كأس الكونفدرالية',
    'دوري البطولة الإنجليزي': 'دوري الدرجة الأولى الإنجليزي',
    **competition_display.DISPLAY_AR,
    'كأس السوبر الأفريقي': 'كأس السوبر الأفريقي',
}


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


class SourceUnreachable(Exception):
    """The read failed for a reason that belongs to the network or the source, never to this code.

    Owner 2026-12-18 (parent 14:55 EET): the read was wrapped in `except Exception`, so a NameError or a TypeError
    inside this file was recorded as `status='unreachable'` on every competition and the lane published a table it
    had not read, green. A broken program and an unreachable source are two different facts and only one of them is
    the source's. Everything that is not a network or decode failure is raised as itself.
    """
    def __init__(self, reason, cause=None):
        super().__init__(reason)
        self.reason = reason
        self.cause = cause


NETWORK_ERRORS = (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, socket.timeout, OSError)


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar',
                                                       'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode('utf-8', 'replace')
        except NETWORK_ERRORS as e:
            last = e
            time.sleep(2 + 2 * i)
            continue
        try:
            return json.loads(body)
        except ValueError as e:
            # a body that is not JSON is the source's answer too - a challenge page, a truncated read - and it is
            # named rather than retried as if it were a slow socket
            last = e
            break
    raise SourceUnreachable('%s: %s' % (type(last).__name__, last), last)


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


CREST_365 = 'https://imagecache.365scores.com/image/upload/f_png,w_96,h_96,c_limit,q_auto:eco,dpr_2/v1/Competitors/%s'
# The athlete image is the same imagecache path with the athlete id, not the competitor id. A 365 row arrives with
# player_365_id and no photo, so the photo is derived here as well as in the builder that writes the id - this way the
# next tables build fills it without waiting for the scorers file to be rebuilt first.
ATHLETE_365 = 'https://imagecache.365scores.com/image/upload/f_png,w_96,h_96,c_limit,q_auto:eco,dpr_2/v1/Athletes/%s'
# Owner 2026-12-10 (parent): every row of the 365 goals table carries two stats - typeId 1 (goals) and typeId 10
# (penalties scored) - and this build read one of them and wrote `penalties: None` for the rest. Read from the live
# response for الدوري المصري on 2026-12-10: صلاح محسن 5 goals / 4 penalties, which FotMob's list agrees with.
PENALTY_STAT_TYPE_ID = 10
# A placeholder is not a photo. ysscores answers https://imgs.ysscores.com/player/48/no_player.png for a player it has
# no picture of, and a screen drawing that shows a grey figure where the app would otherwise draw the player's initials.
# a fake image is worse than no image, so a placeholder becomes null here.
PHOTO_PLACEHOLDERS = ('no_player', 'placeholder')


def photo_or_none(url):
    """A photo URL that is a placeholder is not a photo: null it, so the app draws what it draws for a null."""
    if not url:
        return None
    low = str(url).strip().lower()
    if not low:
        return None
    for marker in PHOTO_PLACEHOLDERS:
        if marker in low:
            return None
    return str(url)


def crest_for(cid, name, crests):
    """A crest bound to the source team id, never to a name.

    365 serves the club badge at a stable URL keyed by its own competitor id, so the id the standings
    row already carries is enough; the name lookup is only the fallback for rows the published table
    already had a crest for. Nothing is drawn and nothing is guessed: an id 365 has no badge for
    returns nothing, and the row keeps crest null rather than a placeholder.
    """
    if cid:
        return CREST_365 % cid
    return crests.get(norm(name)) if name else None


def _deduction(r):
    """The gap between the points column and 3W+D, named for what it is.

    A standings table has to add up. When the points column sits below 3W+D the difference is a points
    deduction, and it gets published as a number with the evidence behind it: the source's own
    hasPointsDeduction flag where it is set, or - where the source carries the shortfall without flagging
    it - the row's own W/D/L, which the fixture list confirms match by match. No field says "other": either
    there is a number here, or the row adds up and carries nothing.
    """
    w, d, p = num(r.get('gamesWon')), num(r.get('gamesEven')), num(r.get('points'))
    if None in (w, d, p):
        return {}
    gap = (3 * w + d) - p
    if not gap:
        return {}
    if r.get('hasPointsDeduction'):
        # the source names a deduction, so the number it is worth is the source's own
        return {'points_deduction': gap, 'points_deduction_flag': True,
                'points_deduction_source': ('365scores hasPointsDeduction on this row; the points column is '
                                            '%d below 3W+D' % gap)}
    # a shortfall the source does not flag is not a deduction this build gets to name.
    # «الوداد 5W 2D 1L = 14» was published as points_deduction 3 with points_deduction_flag false, which reads as a
    # settled deduction and is not one: the points stay exactly as the source gave them, and the row says the number
    # is unexplained by its own W/D/L. No points are recomputed and no deduction is invented.
    return {'points_unexplained': True, 'points_unexplained_gap': gap,
            'points_unexplained_note': ('the points column is %d below 3W+D (%dW %dD gives %d, the source says %d) '
                                        'and 365 does not flag a deduction on this row; the number is published as '
                                        'the source gave it and no deduction is claimed for it' % (gap, w, d,
                                                                                                   3 * w + d, p))}


FORM_CODES = {1: 'W', 0: 'L', 2: 'D'}


def form_of(r, limit=5):
    """(letters newest first, source) for the last few results the source itself recorded, or (None, None).

    365 answers each standings row with `recentForm` - one code per match, newest first - and
    `detailedRecentForm`, the same matches with their start time, score and outcome. Measured 2026-12-10 over six
    competitions, 70 codes against their own detailed rows: 1 is a win (24/24), 0 a loss (25/25) and 2 a draw
    (21/21, confirmed by equal scores and `winner: -1`). A code outside that set is not guessed at and not
    translated: the row publishes no form at all, because a wrong letter on a table is a claim about a result.
    The letters are the source's own results in the source's own order, and `form_source` names that.
    """
    codes = r.get('recentForm')
    if not codes:
        codes = [e.get('outcome') for e in (r.get('detailedRecentForm') or [])]
    letters = []
    for c in codes or []:
        if c not in FORM_CODES:
            return None, None
        letters.append(FORM_CODES[c])
    if not letters:
        return None, None
    return letters[:limit], '365scores'


def row_of(r, crests):
    c = r.get('competitor') or {}
    name = c.get('name')
    row = {
        'rank': r.get('position'),
        'name_ar': name,
        'played': num(r.get('gamePlayed')),
        'won': num(r.get('gamesWon')),
        'drawn': num(r.get('gamesEven')),
        'lost': num(r.get('gamesLost')),
        'goals_for': num(r.get('for')),
        'goals_against': num(r.get('against')),
        'points': num(r.get('points')),
        **_deduction(r),
        'crest': crest_for(c.get('id'), name, crests),
        'crest_source': '365scores' if c.get('id') else ('match_table' if crests.get(norm(name)) else None),
        'source_competitor_id': str(c.get('id')) if c.get('id') else None,
        'status': 'single_source',
    }
    form, form_source = form_of(r)
    if form:
        # only when the source recorded results: a row with none keeps the shape it had
        row['form'] = form
        row['form_source'] = form_source
    return row


def _annotate_goals(tables):
    """A table whose goals do not balance says so, with the numbers and the check that produced them.

    Owner 2026-12-09 (parent): the US league's two conference tables were 2 goals apart each way - شرق 859/857 and
    غرب 798/800 - with nothing in the file explaining it. Checked against the source: it answers one 30-row table
    totalling 1657/1657, every row present and every value identical, so no row was missing. The two conferences play
    matches across conferences, and a conference's goals cannot balance on its own. The note carries both numbers so a
    reader sees the check rather than a silence.
    """
    def total(field):
        return sum((r.get(field) or 0) for t in tables for r in (t.get('rows') or []))
    all_for, all_against = total('goals_for'), total('goals_against')
    for t in tables:
        rows = t.get('rows') or []
        if not rows:
            continue
        gf = sum((r.get('goals_for') or 0) for r in rows)
        ga = sum((r.get('goals_against') or 0) for r in rows)
        if gf == ga:
            continue
        t['goals_unbalanced'] = {
            'goals_for': gf, 'goals_against': ga, 'difference': gf - ga,
            'all_tables_goals_for': all_for, 'all_tables_goals_against': all_against,
            'balances_across_tables': all_for == all_against,
            'why': ('this is one group of a competition whose groups play each other, so its goals do not balance on '
                    'their own; every table of this competition together is %d/%d'
                    % (all_for, all_against)) if all_for == all_against else
                   ('this table does not balance and neither do all the tables of this competition together '
                    '(%d/%d), which is a source disagreement rather than a group boundary' % (all_for, all_against)),
        }
    return tables


def _tables_of(d, crests):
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
        return _annotate_goals(tables), ('groups' if len(tables) > 1 else 'league'), None, len(rows) - len(ing)
    out = sorted(rows, key=lambda r: (r.get('position') if isinstance(r.get('position'), int) else 999))
    return (_annotate_goals([{'kind': 'league', 'name_ar': None, 'group_num': None, 'row_count': len(out),
                              'status': 'single_source', 'rows': [row_of(r, crests) for r in out]}]),
            'league', None, 0)



def _prev_row_count(prev, name):
    """The row count the published file carries for this competition, or None when it says nothing."""
    try:
        old = (prev or {}).get(name) or {}
    except AttributeError:
        return None
    n = old.get('row_count')
    return n if isinstance(n, int) else None


def short_read(rows, prev_rows):
    """True when this read came back with fewer rows than the published file already had.

    Parent 2026-12-14: on 2026-12-14T06:35Z the Europa League answered one row short in a single read. The
    declared-drops guard refused the document, the published file kept its old stamp, and the freshness guard then
    refused every run for 13 hours. A short read is retried once before it is believed; the guard is not touched.
    """
    return prev_rows is not None and rows < prev_rows


def retry_wins(retry_rows, prev_rows):
    """A retry replaces the first read only when it brings the rows back."""
    return prev_rows is not None and retry_rows >= prev_rows

def tables_of(d, crests):
    """(tables, status, reason, excluded_rows), every table and every row carrying its season."""
    tables, status, reason, excluded = _tables_of(d, crests)
    season = season_name(d)
    for t in tables:
        t['season'] = season
        if season is None:
            t['season_absent'] = 'the response carries no season name for its own seasonNum'
        for r in (t.get('rows') or []):
            r['season'] = season
    return tables, status, reason, excluded

YSTAT_COLS = ('played', 'won', 'drawn', 'lost', 'goals_for', 'goals_against', 'points')


def _ys_pair(ys_rows, my_rows):
    """{ys name: my row} for one ys table against one competition, exact then a unique close spelling."""
    import difflib
    xmap = {norm(r['name_ar']): r for r in my_rows}
    used, pairs = set(), {}
    for r in ys_rows:
        n = norm(r.get('name_ar'))
        if n in xmap and id(xmap[n]) not in used:
            pairs[r['name_ar']] = xmap[n]
            used.add(id(xmap[n]))
    rest = [r for r in my_rows if id(r) not in used]
    for r in [r for r in ys_rows if r.get('name_ar') not in pairs]:
        n = norm(r.get('name_ar'))
        scored = sorted(((difflib.SequenceMatcher(None, n, norm(x['name_ar'])).ratio(), x) for x in rest),
                        key=lambda q: -q[0])
        if scored and scored[0][0] >= 0.85 and (len(scored) == 1 or scored[1][0] < 0.75):
            pairs[r['name_ar']] = scored[0][1]
            rest = [x for x in rest if x is not scored[0][1]]
    return pairs


def verify_with_ys(tables, published):
    """Cross-check every row against the second table source (ysscores, via match_table.json).

    A row becomes verified only when both sources carry the same matches played AND the same value in
    every column. When the two disagree on matches played the row is not a disagreement, it is one source
    being a round behind, so the row keeps its 365 values and the gap is counted, not published as a
    conflict. A real disagreement (same matches played, different numbers) keeps the 365 value and records
    the other source's value next to it, so nothing is averaged and nothing is quietly picked.
    """
    mine = [r for t in tables for r in t['rows']]
    if not mine:
        return
    mynames = {norm(r['name_ar']) for r in mine}
    for y in published.get('tables') or []:
        ys_rows = y.get('rows') or []
        if len(ys_rows) < 4:
            continue
        pairs = _ys_pair(ys_rows, mine)
        if len(pairs) < 8 or len(pairs) < 0.5 * min(len(ys_rows), len(mine)):
            continue
        ymap = {r.get('name_ar'): r for r in ys_rows}
        counts = {'compared': 0, 'verified': 0, 'stale': 0, 'conflict': 0, 'unmatched': len(ys_rows) - len(pairs)}
        cols_hit = {}
        for yname, xrow in pairs.items():
            yr = ymap.get(yname) or {}
            yv = {'played': (yr.get('won') or 0) + (yr.get('drawn') or 0) + (yr.get('lost') or 0),
                  'won': yr.get('won'), 'drawn': yr.get('drawn'), 'lost': yr.get('lost'),
                  'goals_for': yr.get('goals_for'), 'goals_against': yr.get('goals_against'),
                  'points': yr.get('points')}
            counts['compared'] += 1
            if yv['played'] != xrow.get('played'):
                counts['stale'] += 1
                continue
            diffs = [k for k in YSTAT_COLS if yv.get(k) != xrow.get(k)]
            if not diffs:
                counts['verified'] += 1
                xrow['status'] = 'verified'
            else:
                counts['conflict'] += 1
                xrow['status'] = 'conflict'
                xrow['conflict'] = {'against': 'ysscores', 'ys_table': y.get('league_name_latin'),
                                    'columns': diffs,
                                    'ys': {k: yv.get(k) for k in diffs}}
                for k in diffs:
                    cols_hit[k] = cols_hit.get(k, 0) + 1
        note = ('ysscores table %s (%s): %d rows compared, %d agree on every column, %d are a round apart '
                '(matches played differ, 365 kept), %d disagree' % (
                    y.get('league_id'), y.get('league_name_latin'), counts['compared'],
                    counts['verified'], counts['stale'], counts['conflict']))
        for t in tables:
            t.setdefault('cross_check', []).append({
                'source': 'ysscores', 'table': 'match_table.json', 'ys_league_id': y.get('league_id'),
                'ys_table_name': y.get('league_name_latin'), **counts, 'note': note})
        print('      ys cross-check %-28s compared=%-3d verified=%-3d stale=%-3d conflict=%-3d' % (
            str(y.get('league_name_latin'))[:28], counts['compared'], counts['verified'],
            counts['stale'], counts['conflict']))


CMP_FIELDS = ('points', 'played', 'won', 'drawn', 'lost', 'goals_for', 'goals_against')


def compare_published(name, tables, published_by_name, published_by_league, lmap, ys_to_365=None,
                      ours_updated_at=None, ref_updated_at=None, status=None):
    """How this competition's tables compare with what match_table.json already publishes.

    Owner 2026-12-08 (main): the cross-check matched rows by display name, and for c365:1 that reported 10 rows as
    "not in the published table" while they were the same clubs under another spelling - the display-string lookup
    this lane keeps removing. Rows are matched by id now: our row's source_competitor_id against the reference row's
    ys_team_id through ys_365_crosswalk.json, the only file that joins the two id spaces. A name match is a fallback
    for a team the crosswalk does not know yet, and it is counted in compared_by instead of passing silently.

    The verdict is only as good as the file it compares against. match_table.json is built from the same source at a
    different time, so a fresh build against an older copy of it reports a time difference as a data disagreement:
    c365:1 showed 47 value differences that were one round of matches apart. When the reference was written before
    this build started, or when the row matching needed a name at all, the verdict is null with the reason and both
    timestamps recorded - never false, and never silent.
    """
    cand = None
    # The feed's label can carry a pipe ("الدوري الإنجليزي | الدرجة الأولى"); the link map and the published tables
    # know the competition by its one display name, which competition_display owns. Without this the Championship's
    # cross-check collapsed to "no table" and hid 57 disagreements with the published table.
    shown = competition_display.display_ar(name)
    info = lmap.get(name) or lmap.get(shown) or {}
    lid = info.get('league_id')
    if lid and lid in published_by_league:
        cand = published_by_league[lid]
    elif name in published_by_name:
        cand = published_by_name[name]
    elif shown in published_by_name:
        cand = published_by_name[shown]
    if not cand:
        # the league_id is a link to match_table.json, not a condition of truth. The rows
        # in `tables` are the response to this competition's own GET (one GET per competition id, checked against the
        # expected name above), so a competition the link layer could not join still has a table that was read from
        # the source. Withholding it published an empty tab over a correct table. The table is published here, the
        # link is recorded as unresolved with its reason, and match_table.json keeps every competition that has a
        # league_id: the `cand` branch above is tried first, so a link that appears later wins on its own.
        mine = [r for t in tables for r in (t.get('rows') or [])]
        if mine and status == 'league':
            return {'league_id': lid, 'published': True, 'published_rows': len(mine),
                    'published_from': 'source_response', 'link': 'unresolved',
                    'link_reason': 'no verified league_id in match_table.json',
                    'note': 'the rows are this competition id\'s own source response; there is no match_table.json '
                            'entry to compare against, so nothing is compared'}
        if mine:
            # A competition is named only when its status is league. A cup or a qualifier answers with one table
            # per group and has no single table of its own, so it keeps the old note instead of publishing the
            # first group as if it were the competition.
            return {'league_id': lid, 'published': False,
                    'note': 'no table for this competition in match_table.json; a %s competition publishes no '
                            'single table of its own here' % status}
        return {'league_id': lid, 'published': False,
                'note': 'no table for this competition in match_table.json'}
    ref_rows = cand.get('rows') or []
    ys_to_365 = ys_to_365 or {}
    by_id = {}
    for r in ref_rows:
        c = ys_to_365.get(str(r.get('ys_team_id') or ''))
        if c:
            by_id.setdefault(c, r)
    pub_rows = {norm(r.get('name_ar')): r for r in ref_rows}
    mine = [r for t in tables for r in t['rows']]
    diffs = []
    by = {'id': 0, 'name': 0, 'unmatched': 0}
    for r in mine:
        p = by_id.get(str(r.get('source_competitor_id') or ''))
        if p:
            by['id'] += 1
        else:
            p = pub_rows.get(norm(r['name_ar']))
            if p:
                by['name'] += 1
        if not p:
            by['unmatched'] += 1
            diffs.append('%s: not in the published table' % r['name_ar'])
            continue
        for k in CMP_FIELDS:
            if p.get(k) is not None and r.get(k) is not None and p.get(k) != r.get(k):
                diffs.append('%s: %s published %s, 365 now %s' % (r['name_ar'], k, p.get(k), r.get(k)))
    agrees = (len(pub_rows) == len(mine) and not diffs)
    out = {'league_id': cand.get('league_id'), 'published': True, 'published_rows': len(ref_rows),
           'published_from': 'match_table.json', 'link': 'resolved',
           'compared_by': by, 'diff_n': len(diffs), 'diff': diffs[:8],
           'compared_reference_updated_at': ref_updated_at, 'compared_ours_updated_at': ours_updated_at}
    if not ref_updated_at or not ours_updated_at:
        # an unreadable time is never a reason to claim a verdict
        out.update({'agrees': None, 'compared_against': 'unknown'})
    elif ref_updated_at < ours_updated_at:
        out.update({'agrees': None, 'compared_against': 'stale'})
    elif by['name'] or by['unmatched']:
        out.update({'agrees': None, 'compared_against': 'not_by_id'})
    else:
        out.update({'agrees': agrees, 'compared_against': 'current'})
    return out


def build_standings(only):
    crests = crest_map()
    prev = previous_standings()
    published = load('match_table.json')
    by_league = {t['league_id']: t for t in published.get('tables') or []}
    by_name = {}
    for t in published.get('tables') or []:
        if t.get('league_name_ar'):
            by_name.setdefault(t['league_name_ar'], t)
    lmap = load('league_table_map.json').get('competitions') or {}
    # the reference's own row ids are ys ids; ours are 365 ids. ys_365_crosswalk.json is the only place that joins
    # them, and it is read here rather than matching teams by the name a screen shows.
    ys_to_365 = {}
    for p in (load('ys_365_crosswalk.json') or {}).get('pairs') or []:
        ys = str(p.get('ys_id') or '').replace('ys:', '')
        c = str(p.get('c365') or '').replace('c365:', '')
        if ys and c:
            ys_to_365.setdefault(ys, c)
    ref_updated_at = published.get('updated_at')
    doc = {'schema': 1, 'block': 'competition_standings', 'updated_at': stamp(),
           'source': '365scores web/standings, one GET per competition, Arabic names verbatim',
           'rule': ('keyed by the competition string match_channels uses; a competition whose 365 id did not '
                    'answer with the expected name publishes no rows, only the reason; group rows are grouped, '
                    'never flattened; rows are never dropped for a missing display field; `display_ar` on every '
                    'entry is the name to show (scripts/competition_display.py), the key is the name to match'),
           'competitions': {}}
    # Owner 2026-12-18 (parent 14:56 EET): counted here, at the read, not read back from the file afterwards.
    # `fetched_at` has sat at 2026-12-18T09:39:01Z for three hours while all fourteen steps of this lane reported
    # success: the reads were failing and the failure was a value on a row, so nothing said so. Zero successful
    # reads is a fact with no judgement in it, and publishing nothing is the only honest outcome for it. A partial
    # read still publishes - a row with `unreachable_reason` is work that happened.
    successes = 0
    for name, cid, expect, why in LINK:
        if only and name not in only:
            continue
        # the key stays the name the source writes, because it is what the other lanes
        # match on; the display layer rides beside it. The feed glues a stage onto the competition name with a pipe
        # that the launcher cannot split, and a competition whose key is that glued string needs one readable name
        # wherever a screen reads it. A display field beside the key, never a renamed key.
        rec = {'status': None, 'competition_id': cid, 'link_note': why,
               'display_ar': competition_display.display_ar(name),
               'source_url': STANDINGS % cid, 'fetched_at': None, 'tables': [],
               'attempted': False, 'attempted_at': None}
        # Parent 2026-12-13: the type decides the state before the read. A friendly or a knockout cup has no table in
        # any source, so no request is spent on it and it never publishes as `unreachable` - which would tell the
        # viewer to wait for a table that does not exist.
        typed = type_says_no_table(name)
        if typed:
            rec.update({'status': 'no_table_in_source', 'reason': typed})
            store_competition(doc, name, rec, prev)
            print('  %-32s no_table_in_source (type: no table in any source)' % name)
            continue
        rec['attempted'] = True
        rec['attempted_at'] = stamp()
        try:
            d = get(STANDINGS % cid)
        except SourceUnreachable as e:
            # the reason travels with the row: `unreachable` on its own is a state, not a fact, and a row that says
            # only that cannot be told from a row nobody looked at
            rec.update({'status': 'unreachable', 'reason': 'GET failed: %s' % e.reason,
                        'unreachable_reason': e.reason})
            store_competition(doc, name, rec, prev)
            print('  %-32s GET FAILED %s' % (name, e.reason))
            continue
        comp_block = (d.get('competitions') or [{}])[0]
        got = (comp_block.get('name') or '')
        sport = comp_block.get('sportId')
        if sport not in (None, 1):
            rec.update({'status': 'unreachable',
                        'reason': '365 answers id %s with %r at sportId %s, not football - nothing published'
                                  % (cid, got, sport)})
            store_competition(doc, name, rec, prev)
            print('  %-32s SPORT MISMATCH got %r sportId %s' % (name, got, sport))
            time.sleep(1)
            continue
        rec['source_name'] = got
        if not got and not (d.get('standings') or []):
            # 365 answers an id it knows with no competition block and no standings: a knockout
            # competition. Nothing to publish, and nothing guessed.
            rec.update({'status': 'no_table_in_source',
                        'reason': '365 answered id %s with 200 and no standings block (knockout competition)'
                                  % cid})
            store_competition(doc, name, rec, prev)
            print('  %-32s no_table (empty response)' % name)
            time.sleep(1)
            continue
        if norm(got) != norm(expect):
            if not names_agree(got, expect):
                # a 200 with a table under an unrelated name is not a network failure: the source has no competition
                # by this name at that id, and saying `unreachable` would blame the network for a naming gap.
                rec.update({'status': 'no_competition',
                            'reason': '365 answered id %s with %r, expected %r - the names differ and the pair is '
                                      'not in data/competition_name_aliases.json, so nothing is published under '
                                      'either name' % (cid, got, expect)})
                store_competition(doc, name, rec, prev)
                print('  %-32s NAME MISMATCH got %r (no competition by that name)' % (name, got))
                time.sleep(1)
                continue
            rec['name_match'] = ('recorded alias: the source spells it %r and we publish %r' % (got, expect))
            print('  %-32s NAME DIFFERS got %r - recorded alias, published' % (name, got))
        tables, status, reason, excluded = tables_of(d, crests)
        _rows = sum(t['row_count'] for t in tables)
        _prev_rows = _prev_row_count(prev, name)
        if short_read(_rows, _prev_rows):
            print('  %-32s SHORT %d < %d rows, re-reading once' % (name, _rows, _prev_rows))
            time.sleep(1)
            try:
                _d2 = get(STANDINGS % cid)
            except Exception as _e:
                _d2 = None
                print('  %-32s retry GET failed %r' % (name, _e))
            if _d2 is not None:
                _t2, _s2, _r2, _e2 = tables_of(_d2, crests)
                _rows2 = sum(t['row_count'] for t in _t2)
                if retry_wins(_rows2, _prev_rows):
                    tables, status, reason, excluded = _t2, _s2, _r2, _e2
                    print('  %-32s retry read %d rows, kept' % (name, _rows2))
                else:
                    print('  %-32s retry still %d rows, the drop stands' % (name, _rows2))
        rec['status'] = status
        rec['tables'] = tables
        rec['row_count'] = sum(t['row_count'] for t in tables)
        rec['fetched_at'] = stamp()
        successes += 1
        if reason:
            rec['reason'] = reason
        if excluded:
            rec['excluded_rows'] = excluded
            rec['excluded_reason'] = 'rows in the same stage with no groupNum (qualifier rows) - not group members'
        verify_with_ys(tables, published)
        rec['published_table'] = compare_published(name, tables, by_name, by_league, lmap, ys_to_365=ys_to_365,
                                                  ours_updated_at=doc['updated_at'],
                                                  ref_updated_at=ref_updated_at, status=status)
        store_competition(doc, name, rec, prev)
        print('  %-32s %-9s tables=%-2d rows=%-3d excluded=%-3d published_agrees=%s' % (
            name, status, len(tables), rec['row_count'], excluded,
            rec['published_table'].get('agrees')))
        time.sleep(1)
    for name, reason in UNREACHABLE.items():
        if only and name not in only:
            continue
        _state, _reason = empty_state_for(name, reason)
        doc['competitions'].setdefault(name, {'status': _state, 'reason': _reason,
                                              'source_url': None, 'tables': [],
                                              'attempted': False, 'attempted_at': None})
    keep_last_table(doc, prev)
    # Owner 2026-12-18 (parent 14:56 EET): zero successful reads is the one state with no judgement in it. The lane
    # that published a table it had not read reported success on all fourteen steps for three hours; this is what
    # stops that, and it stops only that - twenty of thirty-four reads still publish, and the fourteen say why.
    if successes == 0:
        sys.exit('the lane read nothing from its source; publishing nothing is the only honest outcome')
    return doc


def keep_last_table(doc, prev):
    """A competition this cycle read but got no table for keeps the last table it published.

    Parent 2026-12-13: a build that takes a table away because one read came back empty is a build that republishes
    a blank where a viewer was reading a table - and the blank cannot say whether the source changed or the read
    failed. The rows stay, `stale_since` says when they were last confirmed, and `standings_lost_today` counts how many
    competitions are in that state this cycle, so the number is visible instead of the silence.
    """
    kept = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if rec.get('tables'):
            rec.pop('stale_since', None)
            rec.pop('stale_reason', None)
            continue
        old = (prev.get(name) or {})
        if not old.get('tables'):
            continue
        rec['tables'] = old['tables']
        if old.get('row_count') is not None:
            rec['row_count'] = old['row_count']
        rec['stale_since'] = old.get('stale_since') or old.get('fetched_at') or doc.get('updated_at')
        rec['stale_reason'] = ('the source answered with no table this cycle; the table published at %s is kept and '
                               'this date says how long it has been unconfirmed' % rec['stale_since'])
        rec['table_in_source'] = old.get('table_in_source')
        kept += 1
    doc['standings_lost_today'] = kept
    if kept:
        print('standings: %d competition(s) kept the last table because this cycle read none' % kept)
    return kept


STATS_Q = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'

# Competitions 365 serves a goals and an assists list for, whose list this build could not reach because the Arabic
# carrier file it reads (league_scorers_ar.json, another lane) does not carry their id. Measured 2026-12-07 one id at
# a time: the competition record answers hasStats true and /web/stats/?competitions=<id> answers table id 1 (الأهداف)
# and table id 3 (صناعة) with rows. A direct read here is a pipe to a list that exists, not a new source.
# the carrier files stop at 15 rows on these competitions while 365 answers 20, so the screen
# showed 15 of a 20-row list. They are read from 365 itself, the same path the seven below already use, and
# DIRECT_365_FORCE is what makes a competition that already has rows be re-read instead of skipped.
DIRECT_365 = {
    'الدوري الأوروبي': '573',
    'دوري المؤتمر الأوروبي': '7685',
    'كأس الكونفدرالية': '627',
    'تصفيات كأس أمم أفريقيا': '588',
    'كأس الرابطة المصرية': '7808',
    'كأس الرابطة الإنجليزية': '9',
    'كأس خادم الحرمين الشريفين': '5501',
    'دوري أبطال أفريقيا': '624',
    'دوري الأمم الأوروبية': '7016',
    'كأس آسيا': '6196',
    'كأس العالم': '5930',
    'كأس السوبر الإسباني': '15',
    'كأس السوبر الإيطالي': '23',
    'كأس السوبر السعودي': '6164',
    'كأس السوبر المصري': '5595',
}

# A competition in DIRECT_365 whose carrier entry already has rows is normally skipped; these are the ones where the
# carrier's list is shorter than 365's, so the 365 read is the better answer and must not be skipped.
DIRECT_365_FORCE = {
    'الدوري الأوروبي', 'دوري المؤتمر الأوروبي', 'كأس الكونفدرالية', 'تصفيات كأس أمم أفريقيا',
    'كأس الرابطة المصرية', 'كأس الرابطة الإنجليزية', 'كأس خادم الحرمين الشريفين', 'دوري أبطال أفريقيا',
}


def stats_365(cid):
    """365's athlete tables for one competition, in either shape the endpoint answers with.

    athletesStats comes back as a list of tables on some competitions and as {'tables': [...], 'filters': [...]} on
    others. Reading only the list shape is what made ids 15 and 23 look empty on 2026-12-07 when both carry a list.
    """
    url = 'https://webws.365scores.com/web/stats/?%s&competitions=%s' % (STATS_Q, cid)
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read().decode('utf-8', 'replace'))
    a = (d.get('stats') or {}).get('athletesStats')
    if isinstance(a, dict):
        a = a.get('tables') or []
    comps = {}
    for c in d.get('competitors') or []:
        if isinstance(c, dict) and c.get('id') is not None:
            comps[c['id']] = c.get('name')
    return (a or []), comps, url


GOALS_TABLE = ('الأهداف',)
ASSISTS_TABLE = ('صناعة',)


def team_name_table():
    """data/name_corrections.json re-filed under `team_ar`: its home_ar and away_ar rows are both team names.

    The table keeps one owner (name_corrections.py) and so does the rule that applies it; this only maps a scorer
    row's field name onto the rows that carry a team name, so a stadium or a competition whose spelling happens to
    equal a club's is never rewritten on a scorer row.
    """
    out = {}
    for (field, key), c in name_corrections.load().items():
        if field in ('home_ar', 'away_ar'):
            out[('team_ar', key)] = c
    return out


def correct_team_names(rows):
    """Apply the corrections table to `team_ar` before the row is built into the file. Returns how many changed."""
    return name_corrections.apply(rows, table=team_name_table())


def direct_rows(tables, names, comps, stat_type_id):
    """One table's rows as scorer rows, selected by the table's name and read by the stat's own type id.

    Neither number is stable: table ids shift with whichever tables a competition has (on كأس السوبر المصري, 2 is
    صناعة and 3 is أهداف + صناعة, while on دوري الأمم الأوروبية 3 is صناعة), and the value is a separate numbering
    where 1 is goals and 2 is assists. Reading by table id returned an empty assists list on every competition on
    2026-12-07, which would have published goals with no assists and looked like a source gap.
    """
    for t in tables:
        if (t.get('name') or '').strip() not in names:
            continue
        out = []
        for i, row in enumerate(t.get('rows') or []):
            ent = row.get('entity') or {}
            val = None
            pen = None
            for st in row.get('stats') or []:
                tid = st.get('typeId')
                if tid == stat_type_id:
                    val = st.get('value')
                elif tid == PENALTY_STAT_TYPE_ID:
                    pen = st.get('value')
            try:
                val = int(float(val))
            except (TypeError, ValueError):
                continue
            if not ent.get('name'):
                continue
            # penalties stay null only when the source did not send the stat for this row, never because this build
            # read one type id per table and threw the other away.
            try:
                pen = int(float(pen))
            except (TypeError, ValueError):
                pen = None
            # 650 of 1427 rows published with photo null while the source was sending the
            # athlete's id and its imageVersion on every row of every table. The URL is the pattern this build already
            # uses for a crest and for the league scorer files, so it is built from the id the source gave, and stays
            # null when the source says there is no image.
            _aid = ent.get('id')
            _photo = (ATHLETE_365 % _aid) if (_aid and ent.get('imageVersion')) else None
            # the decided spelling, where this row still holds the club's own id (team_names.decided_for_competitor:
            # no pair, no decision, or a genuinely different name leaves the row exactly as the source printed it)
            _cid = str(ent.get('competitorId') or '')
            _team = comps.get(ent.get('competitorId'))
            out.append({'rank': i + 1, 'player_ar': ent.get('name'), 'player_en': ent.get('shortName'),
                        'team_ar': team_names.decided_for_competitor(_cid, _team) or _team,
                        'value': val, 'penalties': pen,
                        'matches': None, 'photo': _photo})
        correct_team_names(out)
        return out
    return []


def alias_groups():
    """The only place a spelling is tied to a competition: the two data files, read here and never written.

    data/competition_canonical.json carries one id per competition and the spellings that mean it;
    data/competition_alias_table.json carries the centre string -> his own name mapping. A spelling is never
    hardcoded in this build and the key set is never derived from whatever spelling an upstream file used this hour:
    that is how five feed keys fell out of the file on 2026-12-07 and took 61 values with them.
    """
    groups = []
    try:
        d = json.load(open(os.path.join(ROOT, 'data', 'competition_canonical.json'), encoding='utf-8'))
        for c in d.get('competitions') or []:
            n = c.get('name_ar')
            if n:
                groups.append((n, [n] + [a for a in (c.get('aliases') or []) if a]))
    except (IOError, OSError, ValueError):
        pass
    try:
        d = json.load(open(os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8'))
        for e in d.get('entries') or []:
            cs, mt = e.get('centre_string'), e.get('maps_to')
            if cs and mt and mt != cs:
                groups.append((cs, [cs, mt]))
    except (IOError, OSError, ValueError):
        pass
    # every spelling the canonical map carries generates its key, even when it is not the
    # spelling that survives. The map is the one record that lists all of them; the two files above are rewritten by
    # other lanes, and on 2026-12-08 a rewrite dropped one spelling of c365:1 from both of them, so its key stopped
    # being built and the guard read 268 values as lost. A spelling whose competition has no rows still gets no key.
    try:
        d = json.load(open(os.path.join(ROOT, 'competition_ids_canonical_map.json'), encoding='utf-8'))
        ents = [c for c in (d.get('competitions') or []) if c.get('name_ar') or c.get('spellings')]
        # A spelling another entry answers to is not this entry's alias. The map carries one catch-all entry (friendly
        # matches) whose spellings list every competition with no verified id; reading that list as one competition
        # gave seven competitions the first holder's rows before it could be published (found 2026-12-08).
        claimed = {}
        for c in ents:
            for x in [c.get('name_ar')] + list(c.get('spellings') or []):
                if x:
                    claimed.setdefault(x, set()).add(c.get('stable_key'))
        for c in ents:
            sk = c.get('stable_key')
            # a name-keyed entry is a bucket of names this lane could not link, not one competition: the friendly
            # bucket lists fourteen competitions under one key, and reading it as a group gave the first of them the
            # rows of another (found 2026-12-08 before it was published). Only a verified 365 id is a group.
            if not str(sk or '').startswith('c365:'):
                continue
            sp = [x for x in (c.get('spellings') or []) if x and claimed.get(x) == {sk}]
            base = c.get('name_ar') or (sp[0] if sp else None)
            if not base:
                continue
            groups.append((base, [base] + [x for x in sp if x != base]))
    except (IOError, OSError, ValueError):
        pass
    return groups


def mirror_aliases(sc):
    """Every spelling the canonical data ties to a competition carries that competition's rows.

    Owner 2026-12-07 (parent): nine of the nineteen no_source entries were one competition under another name, and an
    alias must never create a key with nothing behind it - a spelling whose competition has no rows gets no key.
    Returns (created, filled).
    """
    comps = sc.get('competitions') or {}
    created = filled = 0
    for base, spellings in alias_groups():
        # the rows may be filed under any spelling in the group, not under the canonical name: on 2026-12-07 the
        # canonical name of c365:627 is كأس الكونفدرالية الإفريقية while the only entry with rows was
        # كأس الكونفدرالية, so requiring the canonical name found nothing and left both other spellings empty
        holder = None
        for sp in [base] + list(spellings):
            cur = comps.get(sp)
            if cur and cur.get('status') == 'ok' and (cur.get('scorers') or cur.get('assists')):
                holder = sp
                break
        if holder is None:
            continue
        src = comps[holder]
        for sp in spellings:
            if sp == holder:
                continue
            cur = comps.get(sp)
            if cur and cur.get('status') == 'ok' and (cur.get('scorers') or cur.get('assists')):
                continue
            copy = json.loads(json.dumps(src))
            copy['alias_of'] = holder
            copy['note'] = ('this spelling means %s; the rows are that competition\'s own list, carried under this '
                            'key so a screen reading it gets the competition instead of an empty entry' % holder)
            comps[sp] = copy
            if cur is None:
                created += 1
            else:
                filled += 1
    return created, filled


def scorers_rows(rows, source, arabic=True):
    out = []
    for r in rows or []:
        _pid, _pid_source = player_identity(r)
        out.append({
            'rank': r.get('rank'),
            'player_ar': r.get('player_ar') if arabic else r.get('player_en'),
            'player_en': r.get('player_en'),
            'team_ar': r.get('team_ar'),
            'value': r.get('value'),
            'penalties': r.get('penalties'),
            'matches': r.get('matches'),
            'photo': photo_or_none(r.get('photo') or ((ATHLETE_365 % str(r['player_365_id']))
                                                     if r.get('player_365_id') else None)),
            'source': source,
            'status': 'single_source',
            # 2026-12-12 17:05 Cairo (owner): the identity was already in the row - inside the photo path - and never
            # written as a field. Measured on the served file (updated_at 14:58:04Z): 0 rows carried `player_id`, and
            # 1,408 of 1,647 carried `/Athletes/<n>` in their photo. That number is the athlete id: in
            # match_events.json 1,610 rows carry both `player_id` and a photo, and the two agree in 1,610 of 1,610.
            # A row with no photo keeps no id - a missing id is a fact, an invented one is a lie.
            'player_id': _pid or None,
            'player_id_source': _pid_source or None,
        })
        # The id the row arrived with, kept on the published row. On the 365 path the athlete id is already in
        # `player_id`; a row that reached this file through ysscores carries no 365 athlete id at all, and its
        # ysscores id is the only identity it has - fill_photos_from_ys reads it here.
        if r.get('ys_player_id'):
            out[-1]['ys_player_id'] = str(r['ys_player_id'])
    correct_team_names(out)
    return out


def name_map():
    """player_names_ar.json: Latin name -> Arabic name, each entry carrying its own source."""
    try:
        d = json.load(open(os.path.join(ROOT, 'player_names_ar.json'), encoding='utf-8'))
    except Exception:
        return {}
    return {k: v for k, v in (d.get('names') or {}).items() if isinstance(v, dict) and v.get('ar')}


KNOWN_NAMES = set()


def known_names():
    """Every name the published map already speaks for: resolved, or listed unresolved with its reason.

    A name in that set is not searched again here. The map builder owns the retries, so this build only
    pays for a name it has never seen - which is the two or three a cycle that would otherwise sit in a
    Latin name on an Arabic row until the next hour."""
    try:
        d = json.load(open(os.path.join(ROOT, 'player_names_ar.json'), encoding='utf-8'))
    except Exception:
        return set()
    out = set((d.get('names') or {}).keys())
    out |= {u.get('name') for u in (d.get('unresolved') or []) if u.get('name')}
    return out


def apply_name_map(rec, nmap):
    """Put the Arabic name on a row that still carries a Latin one.

    Two steps, both sourced: the published name map first, then - only for a name the map has never seen -
    the same 365scores name search the map builder uses, accepted only when exactly one Arabic-named
    athlete sits at the club the row names. A row that neither step resolves keeps the Latin name it came
    with, and the count of both kinds travels with the competition so a renderer can see how much is Arabic.
    """
    import build_player_names_ar as pn
    ar = re.compile(r'[\u0600-\u06FF]')
    got = inline = 0
    rows = [r for key in ('scorers', 'assists') for r in (rec.get(key) or [])]
    for r in rows:
        cur = r.get('player_ar') or ''
        if cur and ar.search(cur):
            got += 1
            continue
        name = r.get('player_en') or ''
        m = nmap.get(name)
        if m:
            r['player_ar'] = m['ar']
            r['name_source'] = 'player_names_ar.json'
            got += 1
            continue
        if not name or name in KNOWN_NAMES:
            continue
        entry, _reason = pn.search_one(name, [r.get('team_ar')] if r.get('team_ar') else [])
        KNOWN_NAMES.add(name)
        if entry:
            r['player_ar'] = entry['ar']
            r['name_source'] = '365scores name search, same cycle'
            r['name_source_url'] = entry.get('source_url')
            got += 1
            inline += 1
    missing = 0
    for r in rows:
        cur = r.get('player_ar') or ''
        if cur and ar.search(cur):
            continue
        # 2026-12-08 (main): a Latin name sitting in an Arabic field is a claim the file cannot support. The name
        # stays on the row in player_en, where it is what it is, and the row says it has no Arabic name instead of
        # wearing one. The search above runs on player_en; for the rows whose Latin name is in player_ar the search
        # was run against all 78 distinct names on 2026-12-08 and found none (365 prints those athletes in Latin), so
        # it is not repeated here every cycle: 69 came back "365 prints this player in Latin", 5 "no athlete at this
        # club", 4 "the row carries no club".
        latin = cur or (r.get('player_en') or '')
        if latin and not (r.get('player_en') or '').strip():
            r['player_en'] = latin
        r['player_ar'] = None
        r['name_ar_missing'] = True
        # a row with no Arabic name and nothing saying why is a blank on the screen with no
        # explanation. The reason is measured, not assumed: 365's own athlete record answers these players in Latin
        # even at langId=27 (athletes 113130 Balša Sekulic, 128945 Moses Dyer, 74476 Mariano Peralta Bauer read on
        # 2026-12-08), while the same endpoint answers 65760 as إيرلينج هالاند and 12123 as باتريك شيك - so the
        # Arabic name does not exist at the source for these, and none is invented here. The screen prints player_en.
        r['no_source_ar'] = ('365 prints this player in Latin and its own athlete record carries no Arabic name for '
                             'them (checked 2026-12-08); the screen falls back to player_en')
        missing += 1
    if missing:
        rec['names_ar_missing'] = missing
    if rows:
        rec['names_ar_rows'] = got
        rec['names_latin_rows'] = len(rows) - got
        if inline:
            rec['names_resolved_inline'] = inline
    return rec

NMAP = {}


def rank_rows(rows):
    """Competition ranking on the value column: ties share a rank, the next rank skips (1,1,3).

    The sources do not agree on this. 365 prints its own ranks and the FotMob list prints another set, so a
    file that copies each source's ranks in turn shows 1..n in one competition and something else in the
    next. One rule, applied to every list: rank is decided here from the value, equal values share the
    rank, and the rank after a tie skips as many places as the tie is wide. A row whose value is missing is
    ranked last, one place each, because there is nothing to tie on.
    """
    ordered = sorted(rows, key=lambda r: (r.get('value') is None, -(r.get('value') or 0)))
    prev_value, prev_rank = object(), 0
    for i, r in enumerate(ordered, 1):
        v = r.get('value')
        if v is not None and v == prev_value:
            r['rank'] = prev_rank
        else:
            r['rank'] = i
            prev_rank = i
            prev_value = v
    return ordered


def build_scorers(only):
    global NMAP, KNOWN_NAMES
    NMAP = name_map()
    KNOWN_NAMES = known_names()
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
                    'dropped; rank is competition ranking on the value - ties share a rank and the next rank skips '
                    '(1,1,3), applied here to every list rather than copied from whichever source it came from'),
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
        # 2026-12-08: the reason was only set inside the fotmob branch, so a competition with no fotmob entry that
        # 365 serves no player table for published as no_source with nothing saying why. The reason belongs to the
        # competition, not to one source.
        if feed in NO_STATS_PAGE:
            rec['no_source_reason'] = NO_STATS_PAGE[feed]
        # Arabic first: 365, then ysscores, then the FotMob list (English names)
        primary = None
        if '365' in src:
            k, t = src['365']
            rec['scorers'] = scorers_rows(t.get('scorers'), '365scores')
            rec['assists'] = scorers_rows(t.get('assists'), '365scores')
            # the pipeline says once, on the record, when the source sent no penalties stat at all; a null on every
            # row with nothing beside it reads as a bug in this build, and it is not one.
            if t.get('penalties_absent'):
                rec['penalties_absent'] = t.get('penalties_absent')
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
                                       (t.get('ys_championship_slug') or t.get('slug') or '')), 'names_ar': True})
            primary = 'ysscores'
        if 'fotmob' in src:
            k, t = src['fotmob']
            rec['sources'].append({'name': 'fotmob', 'competition': k,
                                   'url': 'https://www.fotmob.com/leagues/%s/stats/x/players' % (t.get('fotmob_league_id')),
                                   'updated': t.get('updated'), 'names_ar': False})
            if feed in NO_STATS_PAGE:
                rec['no_source_reason'] = NO_STATS_PAGE[feed]
            elif not rec['scorers'] and t.get('scorers'):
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
            ys_rows = src['ys'][1].get('scorers') or []
            # 2026-12-11 (parent): this compared the printed names as raw strings, so «أشرف بن شرقي» and
            # «أشرف بنشرقي» were two different people, the row stayed single_source, and nothing said a comparison
            # had been tried and missed. The key is the folded name (ar_text.key drops the space, the tashkeel and
            # the hamza forms), and a row that still finds no counterpart is written down instead of vanishing.
            other = {}
            for y in ys_rows:
                if y.get('player_ar'):
                    other[ar.name_key(y['player_ar'])] = y.get('value')
            ys_keys = set(other)
            for r in rec['scorers']:
                k = ar.name_key(r.get('player_ar') or '')
                if k and k in other and other[k] == r.get('value'):
                    r['status'] = 'verified'
            unmatched = [{'source_name': None, 'our_name_guess': r.get('player_ar'), 'competition': feed}
                         for r in rec['scorers']
                         if ar.name_key(r.get('player_ar') or '') not in ys_keys]
            if unmatched:
                rec['unmatched_players'] = unmatched
                print('  %-32s %d row(s) with no counterpart in the second Arabic source' % (feed, len(unmatched)))
        apply_name_map(rec, NMAP)
        rec['scorers'] = rank_rows(rec['scorers'])
        rec['assists'] = rank_rows(rec['assists'])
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
    direct_365(doc, NMAP)
    for rec in doc['competitions'].values():
        mark_missing_teams(rec)
    _unified = unify_player_names(doc)
    if _unified:
        print('names: %d athlete(s) printed one way across competitions' % _unified)
    return doc


def athlete_id_of(row):
    """The 365 athlete id a scorer row carries: the pipeline row holds it, a published row carries it in its photo."""
    pid = row.get('player_365_id')
    if pid:
        return str(pid)
    m = re.search(r'/Athletes/(\d+)', row.get('photo') or '')
    return m.group(1) if m else ''


def player_identity(row):
    """The athlete id a scorer row can publish, and which field it came from.

    The pipeline row carries `player_365_id`; a row built from a published document carries the id only inside its
    photo path. The first match of `Athletes/(\d+)` is taken - `\d+` stops at `.png`, `?` or `#`, and a `v17/`
    segment cannot match because it is not after `Athletes/`. No match, no id: a row without a photo is not given one.
    """
    if row.get('player_365_id'):
        return str(row['player_365_id']), '365sports pipeline row'
    m = re.search(r'Athletes/(\d+)', row.get('photo') or '')
    if m:
        return m.group(1), '365sports photo path'
    return None, None


def unify_player_names(doc):
    """One displayed name per athlete id, across every competition. Returns how many were unified.

    Owner 2026-12-11 (parent): athlete 52811 printed «أشرف بن شرقي» in دوري ORA and «أشرف بنشرقي» in كأس الرابطة
    المصرية, so the same person read as two people on two screens. The rule is the one the channel lane used: one
    name per id, the recorded spelling wins when there is one (player_names_ar.json is that record), and the count
    only decides between spellings that carry no difference in meaning. The variants and the rule are written on
    the document, so a name that moved can be seen rather than inferred.
    """
    groups = {}
    for rec in (doc.get('competitions') or {}).values():
        for key in ('scorers', 'assists'):
            for r in rec.get(key) or []:
                aid = athlete_id_of(r)
                if aid:
                    groups.setdefault(aid, []).append(r)
    recorded = {ar.name_key(v['ar']) for v in (NMAP or {}).values() if isinstance(v, dict) and v.get('ar')}
    unified = []
    for aid, rows in groups.items():
        names = [r.get('player_ar') for r in rows if r.get('player_ar')]
        if len(set(names)) <= 1:
            continue
        counts = {}
        for n in names:
            counts[n] = counts.get(n, 0) + 1
        official = [n for n in counts if ar.name_key(n) in recorded]
        if len(official) == 1:
            chosen, rule = official[0], 'the recorded spelling in player_names_ar.json'
        else:
            best = max(counts.values())
            top = [n for n in counts if counts[n] == best]
            chosen = sorted(top)[0]
            rule = ('the most printed spelling' if len(top) == 1 else
                    'a tie between spellings that carry no difference in meaning, broken in a fixed order')
        for r in rows:
            r['player_ar'] = chosen
        unified.append({'player_365_id': aid, 'chosen': chosen, 'rule': rule, 'variants': counts})
    if unified:
        doc['names_unified'] = unified
    return len(unified)


CONFLICT_365 = {'كأس مصر': '553'}


def mark_missing_teams(rec):
    """A row the source gives no team for says so, instead of looking broken.

    2026-12-08 (main): 38 rows in competition_scorers.json carried an empty team and nothing else, so the app had a
    player, a number, and a blank beside them. Part of that was our reader: the ysscores row prints its team and
    parse_table never read it (fixed in build_league_scorers_eg.py the same day, 30 rows recovered). The rest is the
    source saying nothing - 365scores answers competitorId -1 with isLeftClub true for a player who has left the
    club, and the club in his athlete record is his current one, not the one he scored for. Filling that in would be
    a confident wrong value, which is worse than a blank, so the row is marked and the competition counts them.
    """
    missing = 0
    for key in ('scorers', 'assists'):
        for r in (rec.get(key) or []):
            if (r.get('team_ar') or '').strip():
                r.pop('team_missing', None)
                continue
            r['team_missing'] = True
            # A row with no team and no words is a blank beside a player's name, and
            # a blank is a defect even when nothing can be filled. The source says competitorId -1 with isLeftClub for
            # a player who has left the club he scored for, so the club is genuinely unknown here; the sentence says
            # that instead of leaving the screen to draw nothing.
            r.setdefault('team_missing_ar', 'النادي مش معروف')
            missing += 1
    if missing:
        rec['teams_missing'] = missing
    else:
        rec.pop('teams_missing', None)
    return rec


def mark_conflicts(doc):
    """Where two sources answer with different numbers, name the difference and what kind it is.

    Two sources can differ for two different reasons and one word for both told a reader that a row was contested
    when no row was. A table listing twenty scorers beside one listing fifteen is disagreeing about how many there
    are, so both numbers are written with the source and the day it was read, and the entry stops calling itself
    confirmed for the count alone. A table of nine assists beside a table of twenty scorers is not a disagreement
    at all: the source publishes the shorter table by design, so its length is recorded as a length.

    Neither is a `conflict`. That word is kept for a row two sources state differently, and no row here is: the
    rows this file publishes are the ones it already carried, from the source that named them.
    """
    for feed, cid in CONFLICT_365.items():
        rec = doc['competitions'].get(feed)
        if not rec:
            continue
        try:
            tables, comps, url = stats_365(cid)
            other = {'scorers': len(direct_rows(tables, GOALS_TABLE, comps, 1)),
                     'assists': len(direct_rows(tables, ASSISTS_TABLE, comps, 2))}
        except Exception as e:                      # noqa: BLE001  (a failed check is reported, not fatal)
            rec['conflict_check'] = '365 could not be read this run (%s: %s)' % (type(e).__name__, e)
            continue
        mine = {'scorers': len(rec.get('scorers') or []), 'assists': len(rec.get('assists') or [])}
        as_of = time.strftime('%Y-%m-%d', time.gmtime())
        if mine['scorers'] != other['scorers']:
            rec['count_disagreement'] = {'scorers': {'ours': mine['scorers'],
                                                     'theirs': other['scorers'],
                                                     'source': '365scores',
                                                     'as_of': as_of,
                                                     'url': url}}
        else:
            rec.pop('count_disagreement', None)
        if mine['assists'] != other['assists']:
            rec['table_length_differs'] = {'assists': {'ours': mine['assists'],
                                                       'theirs': other['assists'],
                                                       'source': '365scores',
                                                       'as_of': as_of,
                                                       'url': url,
                                                       'why': 'the source publishes a shorter assists table than '
                                                              'its scorers table; a row is not in dispute'}}
        else:
            rec.pop('table_length_differs', None)
        if 'conflict' in rec and not rec.get('conflict_rows'):
            rec.pop('conflict', None)
        if rec.get('status') == 'conflict' and not rec.get('conflict_rows'):
            rec['status'] = 'ok' if rec.get('assists') else 'partial'
        if mine['scorers'] != other['scorers'] or mine['assists'] != other['assists']:
            print('  %-32s counts differ: this file %s / 365 %s (rows unchanged, status %s)'
                  % (feed, mine, other, rec.get('status')))


def direct_365(doc, nmap):
    """Read the competitions in DIRECT_365 from 365 itself when no carrier file reaches them.

    A fetch that fails carries the previous publish forward rather than emptying the entry: an entry that had rows
    yesterday must not become no_source because one request timed out, which is the same thinning the guard refuses.
    """
    prev = {}
    try:
        prev = (json.load(open(OUT_SCORERS, encoding='utf-8')).get('competitions') or {})
    except (IOError, OSError, ValueError):
        pass
    for feed, cid in DIRECT_365.items():
        cur = doc['competitions'].get(feed) or {}
        if (cur.get('status') == 'ok' and (cur.get('scorers') or cur.get('assists'))
                and feed not in DIRECT_365_FORCE):
            continue
        err = None
        sc_rows = as_rows = []
        url = STATS % cid
        try:
            tables, comps, url = stats_365(cid)
            sc_rows = direct_rows(tables, GOALS_TABLE, comps, 1)
            as_rows = direct_rows(tables, ASSISTS_TABLE, comps, 2)
        except Exception as e:                      # noqa: BLE001  (a fetch failure is carried forward, not fatal)
            err = '%s: %s' % (type(e).__name__, e)
        if sc_rows:
            rec = {'status': 'ok' if as_rows else 'partial', 'scorers': scorers_rows(sc_rows, '365scores'),
                   'assists': scorers_rows(as_rows, '365scores'),
                   'sources': [{'name': '365scores', 'competition': feed, 'url': url, 'names_ar': True,
                                'fetched_at': stamp()}],
                   'names_ar': True, 'primary_source': '365scores'}
            apply_name_map(rec, nmap)
            rec['scorers'] = rank_rows(rec['scorers'])
            rec['assists'] = rank_rows(rec['assists'])
            rec['row_counts'] = {'scorers': len(rec['scorers']), 'assists': len(rec['assists'])}
            doc['competitions'][feed] = rec
            print('  %-32s %-8s scorers=%-2d assists=%-2d names_ar=True primary=365scores (direct)' % (
                feed, rec['status'], len(rec['scorers']), len(rec['assists'])))
            continue
        old = prev.get(feed) or {}
        if old.get('status') == 'ok' and (old.get('scorers') or old.get('assists')):
            carry = dict(old)
            carry['carried_forward'] = True
            carry['carry_note'] = ('365 could not be read this run (%s); these are the rows from the last publish, '
                                   'kept rather than emptied' % (err or 'no rows in the response'))
            doc['competitions'][feed] = carry
            print('  %-32s carried forward %d/%d (fetch failed: %s)' % (
                feed, len(carry.get('scorers') or []), len(carry.get('assists') or []), err or 'no rows'))
            continue
        doc['competitions'][feed] = {
            'status': 'no_source', 'scorers': [], 'assists': [], 'sources': [],
            'no_source_reason': ('365 answers no goals or assists list for this competition at %s (%s), and no carrier '
                                 'file reaches it' % (url, err or 'no rows in the response')),
            'row_counts': {'scorers': 0, 'assists': 0}, 'names_ar': False, 'primary_source': None}



# ---------------------------------------------------------------------------------------------------
# His list, and the two things every entry has to say about itself.
#
# The scope is his, not ours: data/competition_alias_table.json carries the 34 competitions he followed
# (read from his own list, with the alias table mapping every centre string onto one of them or marking it
# unknown). data/competition_canonical.json carries one id per competition and the spellings that mean the
# same thing. Both files belong to other lanes, so they are read here and never written.
#
# Every competition entry in both outputs therefore carries:
#   in_his_list    true only for one of his 34; false is not a deletion, it is what the tables screen hides
#                  while the match-detail screen still reads a club's league row
#   his_list_name  the string from his list this entry answers to, so a screen never has to guess
#   canonical_id   one id per competition (c365:<id> or name:<string>) so two spellings cannot drift apart
#   aliases        every other spelling that means this competition, including his
#   duplicate_of   set on a key that shares a canonical id with another key: the key that survives is named
#                  here rather than the duplicate being dropped, because a screen may still look a spelling up
# ---------------------------------------------------------------------------------------------------
_MAP_CID = None


def map_cid(key):
    """The verified 365 id for a spelling the canonical map lists under it, or None.

    Owner 2026-12-08 (main): another lane rewrote the two canonical data files and dropped تشامبيون شيب for c365:1, so
    that key carried the competition's rows with no canonical id, sat outside its own group and could not be folded
    with the rest. The map is the second record of which spellings are one competition. Only an entry with a verified
    365 id is read, and only its spellings: a name-keyed entry is a bucket of names the lane could not link.
    """
    global _MAP_CID
    if _MAP_CID is None:
        _MAP_CID = {}
        try:
            m = json.load(open(os.path.join(ROOT, 'competition_ids_canonical_map.json'), encoding='utf-8'))
            for e in m.get('competitions') or []:
                cid = str(e.get('stable_key') or '')
                if not cid.startswith('c365:'):
                    continue
                for sp in e.get('spellings') or []:
                    if sp:
                        _MAP_CID.setdefault(sp, cid)
        except (IOError, OSError, ValueError):
            pass
    return _MAP_CID.get(key)


def _table_key(t):
    return json.dumps({k: t.get(k) for k in ('name_ar', 'group_num', 'rows')}, sort_keys=True, ensure_ascii=False)


_STANDINGS_CID = None


def standings_cid(key):
    """The 365 competition id `competition_standings_dedup.json` records for this exact name, or None.

    Owner 2026-12-16 11:21 Cairo: seven keys of `competition_scorers.json` carried no `canonical_id`, and six of them
    are competitions the standings file already links to a 365 id. The dedup file is the record of which 365
    competition a name is, so it is read here rather than the id being typed into the served file: that file is
    rebuilt every cycle and a hand-added field comes back as missing on the next run.

    The seventh, `المباريات الودية للأندية`, carries `competition_id: null` in that file, so it gets no id and stays
    without one - an id is never invented to fill the column.
    """
    global _STANDINGS_CID
    if _STANDINGS_CID is None:
        _STANDINGS_CID = {}
        try:
            d = json.load(open(os.path.join(ROOT, 'competition_standings_dedup.json'), encoding='utf-8'))
            for name, rec in (d.get('competitions') or {}).items():
                cid = rec.get('competition_id') if isinstance(rec, dict) else None
                if name and cid not in (None, ''):
                    _STANDINGS_CID[name] = 'c365:%s' % cid
        except (IOError, OSError, ValueError):
            pass
    return _STANDINGS_CID.get(key)


def _norm_key(s):
    return norm(s or '')


# 2026-12-10: the feed and 365 spell the English second tier تشامبيونز شيب, and تشامبيون شيب is the same name one
# letter apart - the published map carried it before the registry did. Two strings for one competition is exactly
# how a screen ends up empty, so the variant is bridged here to the key the sources print instead of becoming a
# third key of its own. Measured 2026-12-10: the variant is on neither the followed list nor the centre's strings,
# so no call site reaches this entry today; the registry alias is what resolves the id.
HIS_SPELLING = {'تشامبيون شيب': 'تشامبيونز شيب'}

# «دوري روشن السعودي» stays. The feed and the centre both print «الدوري
# السعودي», but neither is wrong there and «روشن» is the competition's official sponsor, part of its adopted name -
# so the agreement rule would cost information, not fix a defect. A name listed here keeps his spelling whatever
# the sources agree on, and the reason travels with the row.
KEEP_HIS_NAME = {'دوري روشن السعودي': 'الراعي الرسمي جزء من الاسم المعتمد'}


def _centre_competition_names():
    """The competition names match_center.json prints, as a set. Empty when the file is not there."""
    try:
        rows = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8')).get('matches') or []
    except (IOError, OSError, ValueError):
        return set()
    return {str(r.get('competition_ar') or '').strip() for r in rows if r.get('competition_ar')}


def _agreed_name(cid, feed_keys, centre_names, cid_of):
    """The one name the feed and the centre both print for this competition, or None."""
    if not cid:
        return None
    feed = {k for k in feed_keys if cid_of.get(k) == cid}
    centre_norm = {_norm_key(c) for c in centre_names}
    common = {n for n in feed if _norm_key(n) in centre_norm}
    return next(iter(common)) if len(common) == 1 else None


def load_scope():
    """(his list, centre string -> his name, canonical id by spelling, canonical name by canonical id)."""
    his, alias_to_his, cid_of, canon_name = [], {}, {}, {}
    try:
        t = json.load(open(os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8'))
        his = [str(x).strip() for x in (t.get('followed') or []) if str(x).strip()]
        for e in t.get('entries') or []:
            cs, mt = (e.get('centre_string') or '').strip(), (e.get('maps_to') or '').strip()
            if cs and mt:
                alias_to_his[cs] = mt
    except (IOError, OSError, ValueError):
        pass
    try:
        c = json.load(open(os.path.join(ROOT, 'data', 'competition_canonical.json'), encoding='utf-8'))
        for e in c.get('competitions') or []:
            name, cid = e.get('name_ar'), e.get('id')
            if not name or not cid:
                continue
            cid_of[name] = cid
            canon_name[cid] = name
            for a in e.get('aliases') or []:
                if a:
                    cid_of.setdefault(a, cid)
    except (IOError, OSError, ValueError):
        pass
    return his, alias_to_his, cid_of, canon_name


def one_published(cid, keys, comps, canon_name):
    """Which spelling of a competition is the one that is published and carries the shown name.

    Owner 2026-12-08 (main): c365:1 was served under three keys and two of them carried the same 24 rows with
    published true, so a screen that draws every entry drew the Championship table twice, and the third key kept the
    old name. One published entry per competition is the rule, and the spelling that is published is chosen from the
    data rather than from a hand list: a spelling that already holds the published table wins, the canonical spelling
    from data/competition_canonical.json wins among those, and a spelling with a pipe in it never wins, because that
    string is a merge of two names and the point of the rule is one name a screen can show.
    """
    def holds(k):
        pt = (comps.get(k) or {}).get('published_table')
        return bool(isinstance(pt, dict) and pt.get('published'))

    canon = canon_name.get(cid)
    with_table = [k for k in keys if holds(k)]
    clean = [k for k in with_table if '|' not in k] or with_table
    if canon in clean:
        return canon
    if clean:
        return sorted(clean)[0]
    if canon in keys:
        return canon
    return sorted(keys)[0]


def survivor_map(doc):
    """{canonical id: the one spelling that is published}, so both files keep the same key for one competition.

    Owner 2026-12-08 (main): the tables and the scorers are two views of the same competition, and letting each pick
    its own surviving spelling is how the same competition ends up under two keys again - the drift this lane exists
    to stop. The standings decide, because they are the file that carries the published table and the shown name.
    """
    his, alias_to_his, cid_of, canon_name = load_scope()
    comps = doc.get('competitions') or {}
    by_cid = {}
    for key in comps:
        cid = cid_of.get(key)
        if cid:
            by_cid.setdefault(cid, []).append(key)
    out = {}
    for cid, keys in by_cid.items():
        out[cid] = keys[0] if len(keys) < 2 else one_published(cid, keys, comps, canon_name)
    return out


# ---------------------------------------------------------------------------------------------------
# The key is the name his launcher shows.
#
# The screen matches a competition by name, so the key a screen looks up has to be
# the string on his own list (data/competition_alias_table.json `followed`), not the string the source happens to
# print. Four of his 34 were published under a source spelling - الدوري المصري for دوري ORA, الدوري السعودي for دوري
# روشن السعودي, كأس الكونفدرالية الإفريقية for كأس الكونفيدرالية, كأس العالم تحت 17 for كأس العالم تحت 17 سنة - and
# the first of those is the league he opens first: the table was in the file and the screen could not find it.
#
# Every entry also carries `keys`: the key itself plus every spelling that means the same competition, so a reader
# holding the old string still finds the entry without the screen having to know our spelling changed. One entry per
# competition: a second spelling of the same canonical id is absorbed into the entry that carries the rows, never
# drawn beside it. A duplicate whose rows differ from the entry absorbing it is not absorbed at all - losing a row
# that exists nowhere else is worse than a duplicate, and the build says which pairs it left alone.
# ---------------------------------------------------------------------------------------------------
def list_name_for(key, his, alias_to_his, cid_of):
    """The string on his list that means this competition, or None when it is not one of his 34."""
    his_by_norm = {_norm_key(h): h for h in his}
    if _norm_key(key) in his_by_norm:
        return his_by_norm[_norm_key(key)]
    mapped = alias_to_his.get(key)
    if mapped and _norm_key(mapped) in his_by_norm:
        return his_by_norm[_norm_key(mapped)]
    cid = cid_of.get(key)
    if cid:
        for h in his:
            if cid_of.get(h) == cid:
                return h
    return None


def _content_row(r):
    """A row without its freshness stamp: read_at says when we last read the source, not what the row says.

    Two spellings of one competition carried the same rows, but the copy this build
    had just read carried read_at while the older copy did not, so comparing rows byte for byte read 186 identical
    rows as 186 different ones and the guard refused to write the file. read_at is not content.
    """
    if not isinstance(r, dict) or 'read_at' not in r:
        return r
    return {k: v for k, v in r.items() if k != 'read_at'}


def _rows_of(rec, fld):
    """The rows one list field carries, counted so two entries can be compared row by row."""
    out = {}
    if fld == 'tables':
        for t in rec.get('tables') or []:
            for r in t.get('rows') or []:
                k = json.dumps(_content_row(r), sort_keys=True, ensure_ascii=False)
                out[k] = out.get(k, 0) + 1
    else:
        for r in rec.get(fld) or []:
            k = json.dumps(_content_row(r), sort_keys=True, ensure_ascii=False)
            out[k] = out.get(k, 0) + 1
    return out


def _row_counter(rec):
    """Every row an entry carries - tables for the standings, scorers and assists for the scorers file."""
    out = {}
    for fld in ('tables', 'scorers', 'assists'):
        for k, n in _rows_of(rec, fld).items():
            out[k] = out.get(k, 0) + n
    return out


def _absorb(comps, survivor, other, merged, kept_apart, conflicts=None):
    """Move one spelling of a competition into the entry that keeps it.

    The dropped spelling does not disappear. Its own record is kept under merged_entries on the survivor, and any row
    list it carries that the survivor does not carry byte for byte travels with it - so a spelling that holds a row
    existing nowhere else is not folded away, it is kept inside the entry that is drawn. Only a row list the survivor
    already carries exactly is left out of the nested record, because those rows are still in the file once.
    """
    if other == survivor or other not in comps or survivor not in comps:
        return False
    src, dst = comps[other], comps[survivor]
    # the whole record travels with the entry that absorbs it, rows included, so no field and no row of it leaves the
    # file: it is kept undrawn under merged_entries and the entry that is drawn is the one a screen reads
    kept = dict(src)
    for fld in ('merged_entries', 'merged_keys'):
        kept.pop(fld, None)
    for fld in ('tables', 'scorers', 'assists'):
        if fld not in kept:
            continue
        mine, have = _rows_of(src, fld), _rows_of(dst, fld)
        if not mine:
            continue
        same_list = json.dumps(src.get(fld), sort_keys=True, ensure_ascii=False) == \
            json.dumps(dst.get(fld), sort_keys=True, ensure_ascii=False)
        if same_list:
            kept[fld + '_kept_note'] = ('the same rows as the published entry, kept here as this spelling carried '
                                        'them; not drawn')
        elif all(have.get(r, 0) >= n for r, n in mine.items()):
            kept[fld + '_kept_note'] = ('the same rows as the published entry in a different shape (order, or a table '
                                        'field like the group name); kept here, not drawn')
        else:
            missing = {r: n - have.get(r, 0) for r, n in mine.items() if have.get(r, 0) < n}
            kept[fld + '_kept_note'] = ('this spelling carried rows the published entry does not carry; they are kept '
                                        'here so nothing is lost, and they are not drawn')
            if conflicts is not None:
                conflicts.append({'competition': survivor, 'spelling': other, 'field': fld,
                                  'rows_only_in_this_spelling': sum(missing.values()),
                                  'rows_shared_with_survivor': sum(mine.values()) - sum(missing.values()),
                                  'note': 'the two spellings of this competition do not carry the same rows. Nothing '
                                          'was merged row by row: the published entry keeps its own rows and these are '
                                          'kept inside it, undrawn. A row that exists only under this spelling is a '
                                          'conflict for a person to settle, not a duplicate.'})
    dst.setdefault('merged_entries', {})[other] = kept
    dst['merged_keys'] = sorted(set((dst.get('merged_keys') or []) + [other]))
    al = list(dst.get('aliases') or [])
    for a in [other] + list(src.get('aliases') or []):
        if a and _norm_key(a) != _norm_key(survivor) and a not in al:
            al.append(a)
    dst['aliases'] = al
    dst['duplicate_of'] = None
    dst['duplicate_note'] = ('%s and %s were the same competition (%s); the other spelling is kept under '
                             'merged_entries and in aliases and keys, and one entry is drawn'
                             % (survivor, other, src.get('canonical_id') or src.get('competition_id') or 'no id'))
    del comps[other]
    merged[other] = survivor
    return True


def apply_list_keys(doc):
    """One entry per competition, keyed by the name on his list, with every spelling in `keys`.

    Runs after annotate(), because it needs canonical_id and duplicate_of to know
    which spellings are the same competition, and before the file is written, because the key is what a screen
    looks up. The order is: absorb the duplicate spellings, then rename each survivor to his name for it, then give
    every entry its `keys` list.
    """
    his, alias_to_his, cid_of, canon_name = load_scope()
    comps = doc.get('competitions') or {}
    if not comps:
        return doc
    merged, kept_apart, renames, conflicts = {}, {}, {}, []
    by_cid = {}
    for key, rec in comps.items():
        cid = rec.get('canonical_id') or cid_of.get(key)
        if cid:
            by_cid.setdefault(cid, []).append(key)
    for cid, keys in sorted(by_cid.items()):
        if len(keys) < 2:
            continue
        # the spelling that is already the name he uses is the one that survives, so the key never has to move -
        # unless it is a pointer key carrying no rows, in which case the entry that carries them survives and is
        # renamed to his name afterwards. A survivor with no rows would empty the screen it exists to fill.
        named = [k for k in keys
                 if list_name_for(k, his, alias_to_his, cid_of)
                 and _norm_key(list_name_for(k, his, alias_to_his, cid_of)) == _norm_key(k)]
        with_rows = [k for k in keys if _row_counter(comps[k])]
        survivors = [k for k in keys if not comps[k].get('duplicate_of')]
        if len(named) == 1 and (named[0] in with_rows or not with_rows):
            survivor = named[0]
        elif len(with_rows) == 1:
            survivor = with_rows[0]
        elif len(survivors) == 1:
            survivor = survivors[0]
        else:
            survivor = one_published(cid, keys, comps, canon_name)
        for other in sorted(keys):
            if other != survivor:
                _absorb(comps, survivor, other, merged, kept_apart, conflicts)
    for key in sorted(comps):
        rec = comps[key]
        name = list_name_for(key, his, alias_to_his, cid_of)
        if not name or _norm_key(name) == _norm_key(key):
            continue
        if name in comps:
            _absorb(comps, name, key, merged, kept_apart, conflicts)
            continue
        al = [a for a in (rec.get('aliases') or []) + [key] if a and _norm_key(a) != _norm_key(name)]
        rec['aliases'] = al
        if rec.get('his_list_name') and _norm_key(rec['his_list_name']) != _norm_key(name):
            rec['his_list_name_display'] = rec['his_list_name']
        rec['his_list_name'] = name
        rec['key_source'] = 'his_list'
        comps[name] = rec
        del comps[key]
        renames[key] = name
    moved = dict(merged)
    moved.update(renames)
    for key, rec in comps.items():
        for fld in ('duplicate_of', 'alias_of'):
            if rec.get(fld) in moved:
                rec[fld] = moved[rec[fld]]
        if isinstance(rec.get('folded'), dict) and rec['folded'].get('identical_to') in moved:
            rec['folded']['identical_to'] = moved[rec['folded']['identical_to']]
        if rec.get('duplicate_keys'):
            rec['duplicate_keys'] = [moved.get(x, x) for x in rec['duplicate_keys']]
    for key, rec in comps.items():
        al = [a for a in (rec.get('aliases') or []) if a and _norm_key(a) != _norm_key(key)]
        rec['aliases'] = al
        rec['keys'] = [key] + [a for a in al if a != key]
    for old_key, new_key in list(merged.items()):
        merged[old_key] = moved.get(new_key, new_key)
    # An entry with no row of any kind is a panel a screen would draw empty. It is not removed - a key that leaves a
    # published file is content this file lost, and the guard that stops that is right to stop it - so it says so on
    # the row and a screen can skip it. Measured 2026-12-16: three keys carry no row (المباريات الودية للأندية,
    # مباراة ودية, الدوري السوداني الممتاز).
    for key, rec in comps.items():
        if _row_counter(rec):
            rec.pop('empty', None)
            rec.pop('empty_reason', None)
        else:
            rec['empty'] = True
            rec['empty_reason'] = ('no row of any kind in this build: the sources carried no table for this '
                                   'competition, so a screen must not draw an empty panel for it')
    doc['key_renames'] = renames
    doc['merged_duplicates'] = merged
    doc['unmerged_duplicates'] = kept_apart
    doc['row_conflicts'] = conflicts
    doc['keys_rule'] = ('one entry per competition; the key is the name on his list (data/competition_alias_table.json '
                        'followed) for the 34 he follows, and every other spelling that means the same competition '
                        'is in aliases and in keys, so a screen holding any of them finds the entry. A duplicate '
                        'spelling is absorbed into the entry that carries the rows and recorded under merged_entries '
                        'on it, never drawn beside it.')
    return doc


def annotate(docs, fill_missing=False, prefer=None):
    """Put in_his_list, his_list_name, canonical_id, aliases and duplicate_of on every entry of both files."""
    his, alias_to_his, cid_of, canon_name = load_scope()
    his_by_norm = {_norm_key(h): h for h in his}
    prefer = prefer or {}

    def his_name_for(key):
        if _norm_key(key) in his_by_norm:
            return his_by_norm[_norm_key(key)]
        for his_spelling, linked in HIS_SPELLING.items():
            if _norm_key(key) == _norm_key(linked) and _norm_key(his_spelling) in his_by_norm:
                return his_by_norm[_norm_key(his_spelling)]
        mapped = alias_to_his.get(key)
        if mapped and _norm_key(mapped) in his_by_norm:
            return his_by_norm[_norm_key(mapped)]
        cid = cid_of.get(key)
        if cid:
            for h in his:
                if cid_of.get(h) == cid:
                    return h
        return None

    centre_names = _centre_competition_names()
    for doc in docs:
        comps = doc.get('competitions') or {}
        by_cid = {}
        for key in comps:
            cid = cid_of.get(key) or map_cid(key) or standings_cid(key)
            if cid:
                by_cid.setdefault(cid, []).append(key)
        survivors = {}
        for cid, keys in by_cid.items():
            if len(keys) < 2:
                survivors[cid] = keys[0]
                continue
            chosen = prefer.get(cid)
            survivors[cid] = chosen if chosen in keys else one_published(cid, keys, comps, canon_name)
        for key, rec in comps.items():
            cid = cid_of.get(key) or map_cid(key) or standings_cid(key)
            hn = his_name_for(key)
            # the order is a name the feed and the centre both print, then his
            # list's own spelling, then the correction table - and the table applies to whichever of the two won,
            # not only to the names it lists. A his-list entry that reaches none of the three stops the build.
            _agreed = _agreed_name(cid, comps.keys(), centre_names, cid_of) if hn else None
            if hn and _norm_key(hn) in {_norm_key(k) for k in KEEP_HIS_NAME}:
                _shown, _src = HIS_SPELLING.get(hn, hn), 'his_list_kept'
            elif _agreed:
                _shown, _src = HIS_SPELLING.get(_agreed, _agreed), 'feed+centre'
            elif hn:
                _shown, _src = HIS_SPELLING.get(hn, hn), 'his_list'
            else:
                _shown, _src = None, None
            if hn and not _shown:
                raise SystemExit('competition %r is on his list and no display name could be decided for it' % key)
            rec['in_his_list'] = bool(hn)
            rec['his_list_name'] = _shown
            rec['his_list_name_source'] = _src
            if _src == 'his_list_kept':
                rec['his_list_name_reason'] = KEEP_HIS_NAME.get(hn)
            rec['canonical_id'] = cid
            al = []
            if cid:
                for other in by_cid.get(cid, []):
                    if other != key and other not in al:
                        al.append(other)
                for a, ac in cid_of.items():
                    if ac == cid and a != key and a not in al and _norm_key(a) != _norm_key(key):
                        al.append(a)
            if hn and hn != key and hn not in al:
                al.append(hn)
            rec['aliases'] = al
            survivor = survivors.get(cid) if cid else None
            in_group = bool(cid and len(by_cid.get(cid, [])) > 1)
            if in_group:
                rec['duplicate_of'] = None if key == survivor else survivor
                rec['duplicate_note'] = ('this key and %s are the same competition (%s); both stay because a screen '
                                         'may look either spelling up, and the surviving key is %s'
                                         % (', '.join(sorted(k for k in by_cid[cid] if k != key)), cid, survivor))
            if doc.get('block') == 'competition_standings':
                duplicate = in_group and key != survivor
                if in_group and key == survivor:
                    rec['duplicate_keys'] = sorted(k for k in by_cid[cid] if k != key)
                    rec['duplicate_note'] = ('%s is the same competition (%s) under another spelling; every spelling '
                                             'stays in the file so a search still finds it, and this is the one '
                                             'spelling that is published, so a screen that draws every entry draws '
                                             'the table once'
                                             % (', '.join(rec['duplicate_keys']), cid))
                if duplicate:
                    pt = rec.get('published_table')
                    if isinstance(pt, dict) and pt.get('published'):
                        pt['published'] = False
                        pt['note'] = ('the same competition (%s) is published under %s; this spelling carries the same '
                                      'rows but is not the published entry' % (cid, survivor))
                    rec['display_ar'] = None
                    rec['display_note'] = ('the same competition is published under %s; this spelling carries no name '
                                           'of its own, so a screen that draws every entry draws the table once'
                                           % survivor)
                else:
                    shown = competition_display.display_ar(key)
                    if shown and '|' in shown:
                        rec['display_ar'] = None
                        rec['display_ar_missing'] = True
                        rec['display_note'] = ('the feed carries this as one string with a pipe in it and no '
                                               'readable name is mapped for it; nothing is shown rather than the '
                                               'joined string')
                    else:
                        rec['display_ar'] = shown or None
            if (doc.get('block') == 'competition_standings' and in_group and key != survivor
                    and rec.get('status') == 'league'):
                # c365:1 was published three times in the standings file - three keys, each
                # with the same 24-row table. One published entry per competition is the rule the scorers file already
                # follows; here the table is folded into the surviving key and the counts are recorded so the guard
                # can tell this fold from a build that lost rows.
                src = comps.get(survivor) or {}
                mine = rec.get('tables') or []
                keep = {_table_key(t) for t in (src.get('tables') or [])}
                if mine and keep and all(_table_key(t) in keep for t in mine):
                    rec['folded'] = {'tables': len(mine),
                                     'rows': sum(len(t.get('rows') or []) for t in mine),
                                     'identical_to': survivor}
                    rec['status'] = 'alias'
                    rec['tables'] = []
                    rec['row_count'] = 0
                    rec['alias_of'] = survivor
                    pt = rec.get('published_table')
                    if isinstance(pt, dict):
                        pt['published'] = False
                    rec['reason'] = ('the same competition as %s, whose entry carries this table; nothing is drawn '
                                     'under this spelling so the same table is not drawn twice' % survivor)
                    rec['note'] = ('this spelling is the same competition (%s) as %s; its %d table row(s) are that '
                                   'entry\'s own rows, folded into it instead of being drawn a second time'
                                   % (cid, survivor, rec['folded']['rows']))
                    if '|' in key:
                        rec['display_ar'] = None
                        rec['display_ar_missing'] = True
                        rec['display_note'] = ('the feed carries this as one string with a pipe in it; nothing is '
                                               'shown for it and the competition is shown under %s' % survivor)
            if (doc.get('block') == 'competition_scorers' and in_group and key != survivor
                    and not rec.get('merged')):
                src = comps.get(survivor) or {}
                keep = {lst: set(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in (src.get(lst) or []))
                        for lst in ('scorers', 'assists')}
                mine = {lst: (rec.get(lst) or []) for lst in ('scorers', 'assists')}
                same = all(json.dumps(r, sort_keys=True, ensure_ascii=False) in keep[lst]
                           for lst in mine for r in mine[lst])
                if same and any(mine[lst] for lst in mine):
                    # c365:627 was drawn four times on the scorers screen - four keys, each
                    # carrying the same 20 scorer and 20 assist rows. Folding is only done where every row is the
                    # published entry's own row, so nothing that exists nowhere else is dropped, and the counts are
                    # recorded here so the thinning guard can tell this fold from a build that lost rows.
                    rec['folded'] = {'scorers': len(mine['scorers']), 'assists': len(mine['assists']),
                                     'identical_to': survivor}
                    # nine keys lost their rows to this fold and kept status ok, so the
                    # gate read them as nine complete records that went empty. A spelling whose rows are published
                    # under another key is an alias, not a competition with an empty list - it says so, and the
                    # reader is pointed at the key that holds the rows.
                    if '|' not in key:
                        rec['status'] = 'alias'
                        rec['reason'] = ('the same competition as %s, whose entry carries this list; nothing is drawn '
                                         'under this spelling so the same rows are not drawn twice' % survivor)
                    rec['scorers'] = []
                    rec['assists'] = []
                    rec['alias_of'] = survivor
                    rec['note'] = ('this spelling is the same competition (%s) as %s; its %d scorer row(s) and %d '
                                   'assist row(s) are that entry\'s own rows, folded into it instead of being drawn '
                                   'a second time'
                                   % (cid, survivor, rec['folded']['scorers'], rec['folded']['assists']))
                elif any(mine[lst] for lst in mine):
                    # c365:588 is one competition under two spellings carrying two different
                    # lists - 20 rows from 365 with a team, 15 from ys with none. Keeping both draws the competition
                    # twice; folding them as identical would be a lie. So a row missing from the published entry is
                    # merged into it only when its team is known, and every row that is not merged is moved to
                    # dropped_rows on this entry with its reason instead of being deleted: the screen reads scorers
                    # and assists, the file keeps what it had and a later reader can audit it.
                    have = {lst: set(_norm_key(r.get('player_ar')) for r in (src.get(lst) or []))
                            for lst in ('scorers', 'assists')}
                    counts = {'added': 0, 'already_in_published': 0, 'no_team': 0}
                    parked = {'scorers': [], 'assists': []}
                    for lst in ('scorers', 'assists'):
                        keep = list(src.get(lst) or [])
                        for r in mine[lst]:
                            nm = _norm_key(r.get('player_ar'))
                            if nm and nm in have[lst]:
                                counts['already_in_published'] += 1
                                parked[lst].append(dict(r, dropped_reason='already in %s' % survivor))
                                continue
                            if not (r.get('team_ar') or '').strip():
                                counts['no_team'] += 1
                                parked[lst].append(dict(r, dropped_reason='no team: a scorer row with no team is the '
                                                                        'defect this screen is being fixed for'))
                                continue
                            keep.append(r)
                            have[lst].add(nm)
                            counts['added'] += 1
                        # تصفيات كأس أمم أفريقيا published 1, 2x9, 11x10 and then 2x7,
                        # 13x3 - the published entry's ranks followed by the merged rows' own ranks. Rank is a
                        # property of the list, so the merged list is ranked again as one list.
                        src[lst] = rank_rows(keep)
                    rec['scorers'] = []
                    rec['assists'] = []
                    rec['alias_of'] = survivor
                    rec['merged'] = dict(counts, into=survivor)
                    rec['dropped_rows'] = parked
                    rec['note'] = ('this spelling is the same competition (%s) as %s with a different list: %d row(s) '
                                   'merged into %s, %d already there, %d dropped for carrying no team (kept in '
                                   'dropped_rows)' % (cid, survivor, counts['added'], survivor,
                                                      counts['already_in_published'], counts['no_team']))
            if '|' in key:
                rows_here = bool(rec.get('scorers')) or any((t.get('row_count') or 0) for t in (rec.get('tables') or []))
                if rows_here:
                    rec['bad_feed_string'] = True
                    continue
                rec['status'] = 'bad_feed_string'
                rec['reason'] = ('the feed carries this as one competition string with a pipe in it, which is a merge '
                                 'of two names rather than a competition; nothing is published under it because the '
                                 'id it would need cannot be confirmed, and guessing it from the halves is exactly '
                                 'how the wrong table gets attached to a right name')
                rec['tables'] = rec.get('tables') or []
        # every one of his 34 answers something, even when the answer is "nothing to serve"
        for h in (his if fill_missing else []):
            hit = next((k for k in comps if his_name_for(k) and _norm_key(his_name_for(k)) == _norm_key(h)), None)
            if hit:
                continue
            if h in ('مباراة ودية', 'المباريات الودية للأندية'):
                status, reason = 'no_table', ('friendlies: a friendly has no league table in any source this build '
                                              'reads, so the tab is empty by nature, not because a table was missed')
            else:
                status, reason = 'no_competition', (
                    'no competition by this name in the feed (no match_channels string carries it) and none on 365, '
                    'so nothing is published under it rather than a table guessed from a similar name')
            comps[h] = {
                'status': status, 'reason': reason,
                'in_his_list': True, 'his_list_name': h, 'canonical_id': cid_of.get(h),
                'aliases': [], 'tables': [], 'row_count': 0, 'source_url': None,
            }
        # keep the key order stable and the his-list entries last-but-sorted so a diff stays readable
        doc['competitions'] = {k: comps[k] for k in sorted(comps, key=lambda x: (not comps[x].get('in_his_list'), x))}
    return docs


def fill_scorers_scope(sc, st):
    """One entry per competition in his list, with the reason when there is no scorer list to serve."""
    seen = []
    for r in (st.get('competitions') or {}).values():
        n = r.get('his_list_name')
        if r.get('in_his_list') and n and n not in seen:
            seen.append(n)
    his = seen
    comps = sc.setdefault('competitions', {})
    for h in his:
        if h in comps:
            continue
        reason = ('no scorer or assist list exists for this competition in any source this build reads '
                  '(365 stats, the FotMob list, ysscores)')
        if h in ('مباراة ودية', 'المباريات الودية للأندية'):
            reason = 'friendlies carry no scorer or assist list in any source this build reads'
        elif h == 'كأس عاصمة مصر':
            reason = ('no competition by this name in the feed and none on 365, so there is nothing to read a list from')
        elif h == 'كأس السوبر الإيطالي':
            reason = ('365 answers id 23 as السوبر الإيطالي with no standings (a single-match cup has no table) but '
                      'it does have the competition\'s own scorer list: /web/stats/?competitions=23 answers 4 goals '
                      '(leader ديفيد نيريس) and 3 assists (leader أليساندرو باستوني) on 2026-12-07. It is not served '
                      'from here because competition_scorers.json reads league_scorers_ar.json, which does not carry '
                      'id 23 yet')
        elif h == 'دوري الأمم الأوروبية':
            reason = ('365 has this competition\'s list: /web/stats/?competitions=7016 answers 20 goals (list id 1, '
                      'الأهداف) and 20 assists (list id 3, صناعة) on 2026-12-07, and the four level keys this file '
                      'used to carry (المستوى A-D) were name-only. It is not served from here because '
                      'competition_scorers.json reads league_scorers_ar.json, which does not carry id 7016 yet')
        comps[h] = {'status': 'no_source', 'scorers': [], 'assists': [], 'sources': [],
                    'no_source_reason': reason, 'row_counts': {'scorers': 0, 'assists': 0},
                    'names_ar': False, 'primary_source': None}
    # a reason that was measured beats a reason that was assumed, on every entry, new or already there
    for h, reason in SCORER_LIST_NOT_SERVED.items():
        if h in comps and comps[h].get('status') == 'no_source':
            comps[h]['no_source_reason'] = reason
    return sc

def followed_alias_entries(comps, label='dedup'):
    """A key for every name on his followed list, pointing at the entry that carries the competition.

    Owner 2026-12-09 (parent): competition_standings_dedup.json keeps one key per 365 competition id, so a name on his
    list that is not the surviving spelling has no key at all and a screen searching it reads nothing. This adds that
    key as a pointer - `alias_of` plus the row count and the clean display name - and never a second copy of the rows,
    so the one-table-per-competition rule still holds in that file. The reader has to follow `alias_of`; the note on
    the entry says so.
    """
    his, alias_to_his, cid_of, _canon = load_scope()
    comps = comps or {}

    def cid_of_entry(rec):
        cid = rec.get('canonical_id')
        if cid:
            return cid
        cid = rec.get('competition_id')
        return 'c365:%s' % cid if cid not in (None, '') else None

    def cid_for(h):
        cid = cid_of.get(h)
        if cid:
            return cid
        linked = next((c for c, m in alias_to_his.items() if _norm_key(m) == _norm_key(h)), None)
        linked = linked or HIS_SPELLING.get(h) or alias_to_his.get(h)
        return cid_of.get(linked) if linked else None

    # the names the centre prints are searched by the same screen, so they answer the same way
    names = list(his)
    for centre in alias_to_his:
        if centre and centre not in names:
            names.append(centre)
    made = 0
    for h in names:
        if h in comps:
            continue
        cid = cid_for(h)
        holder = None
        if cid:
            holder = next((k for k, r in comps.items()
                           if cid_of_entry(r) == cid and (r.get('tables') or [])), None)
        if holder is None:
            # a name on his list still answers here, with the truth: no competition behind it, or no table for it in
            # this file. A missing key reads as "not found"; a key that says why reads as an answer.
            comps[h] = {
                'status': 'no_competition' if not cid else 'no_table',
                'reason': ('no competition by this name in the feed and none on 365, so there is nothing to point at'
                           if not cid else 'this file has no table for this competition'),
                'tables': [], 'row_count': 0, 'in_his_list': True, 'his_list_name': h,
                'canonical_id': cid,
            }
            made += 1
            continue
        src = comps[holder]
        # the screen matches on the name (CompetitionKey.of(nameAr, hisListName)) and has
        # no alias_of support, so a key that only points reads as "no table available". The key therefore carries the
        # rows as well as the pointer. This is permanent until the screen learns to follow alias_of, not a stopgap -
        # the copy is recorded (alias_of + rows_copied_from) so a later reader can see exactly what is a copy.
        comps[h] = {
            'status': 'alias', 'alias_of': holder, 'competition_id': src.get('competition_id'),
            'canonical_id': src.get('canonical_id'), 'display_ar': src.get('display_ar'),
            'row_count': src.get('row_count'),
            'tables': json.loads(json.dumps(src.get('tables') or [])),
            'in_his_list': True, 'his_list_name': src.get('his_list_name') or src.get('display_ar') or h,
            'his_list_name_source': src.get('his_list_name_source'),
            'rows_copied_from': holder,
            'note': ('%s is his list\'s own spelling for this competition, which this file keeps under %s. The rows '
                     'are that entry\'s own rows, carried here as well because the screen matches on the name and a key '
                     'with no tables reads as "no table available" - it has no alias_of support (permanent exception, '
                     '2026-12-09).' % (h, holder)),
        }
        made += 1
    print('  %s: %d followed name(s) added as an alias key pointing at the entry that carries the table'
          % (label, made))
    return made


def carry_followed(doc, payload_keys, label):
    """Every name on his followed list is a key of its own, carrying the competition's own rows.

    Owner 2026-12-09 (parent): the screen searches the name on his list. «دوري ORA» is on that list for c365:552,
    whose table is published under «الدوري المصري» - so the screen searched a key that did not exist, fell through to
    "no table", and told him a table he has was missing. A spelling the screen can search has to answer with the
    competition's rows, not with a pointer: an alias that only says `alias_of` still reads as empty to a reader that
    looks the name up. Spellings that are not on his list stay folded (see the fold in annotate), so a competition is
    not drawn twice for two spellings nobody searches.

    Returns (created, filled).
    """
    his, alias_to_his, cid_of, _canon = load_scope()
    comps = doc.get('competitions') or {}

    def has_rows(rec):
        return any(rec.get(k) for k in payload_keys)

    def cid_for(h):
        # his list carries his own spelling; the id hangs off the string the centre prints («الدوري المصري» ->
        # «دوري ORA» in the alias table), so the id is looked up through that link before giving up on the name.
        cid = cid_of.get(h) or (comps.get(h) or {}).get('canonical_id')
        if cid:
            return cid
        linked = next((c for c, m in alias_to_his.items() if _norm_key(m) == _norm_key(h)), None)
        linked = linked or HIS_SPELLING.get(h)
        return cid_of.get(linked) if linked else None

    # the names the centre prints are searched too: «الدوري الإنجليزي | الدرجة الأولى» is what match_center calls the
    # Championship, and in the scorers file that key existed with no list while the list sat under another spelling.
    names = list(his)
    for centre in alias_to_his:
        if centre and centre not in names:
            names.append(centre)
    created = filled = 0
    for h in names:
        cur = comps.get(h)
        if isinstance(cur, dict) and has_rows(cur):
            continue
        cid = cid_for(h)
        if not cid:
            linked = alias_to_his.get(h)
            cid = cid_for(linked) if linked else None
        if not cid:
            continue
        holder = next((k for k, r in comps.items()
                       if k != h and r.get('canonical_id') == cid and has_rows(r)), None)
        if holder is None:
            continue
        src = comps[holder]
        copy = json.loads(json.dumps(src))
        copy['alias_of'] = holder
        copy['carried_from'] = holder
        copy['in_his_list'] = True
        copy['his_list_name'] = src.get('his_list_name') or src.get('display_ar') or h
        copy['his_list_name_source'] = src.get('his_list_name_source')
        copy['note'] = ('%s is his list\'s own spelling for this competition (%s); the rows under this key are the '
                        'same rows, carried here so a screen that searches the name on his list gets the competition '
                        'instead of an empty entry' % (h, holder))
        comps[h] = copy
        if cur is None:
            created += 1
        else:
            filled += 1
    doc['competitions'] = {k: comps[k] for k in sorted(comps, key=lambda x: (not comps[x].get('in_his_list'), x))}
    print('  %s: %d followed name(s) now carry the competition\'s rows (%d created, %d filled over an empty entry)'
          % (label, created + filled, created, filled))
    return created, filled

# the four levels are the same competition as the parent key, which now carries the
# list, so they are folded into it rather than served as four keys with nothing behind them - on a scorers screen
# four empty keys read as four competitions we failed to fill. The fold is recorded on the parent, never silent,
# and this build never recreates a key it folded.
FOLDED_LEVEL_KEYS = {
    'دوري الأمم الأوروبية - المستوى A': 'دوري الأمم الأوروبية',
    'دوري الأمم الأوروبية - المستوى B': 'دوري الأمم الأوروبية',
    'دوري الأمم الأوروبية - المستوى C': 'دوري الأمم الأوروبية',
    'دوري الأمم الأوروبية - المستوى D': 'دوري الأمم الأوروبية',
}


def fold_level_keys(doc):
    """Fold a level key into the competition it belongs to and record the fold on that competition.

    A key is only removed when the parent it folds into is in the file, so a fold can never drop rows without a
    record of where they went.
    """
    comps = doc.get('competitions') or {}
    folded = {}
    for key, parent in FOLDED_LEVEL_KEYS.items():
        if key in comps and isinstance(comps.get(parent), dict):
            folded.setdefault(parent, []).append(key)
    for parent, keys in folded.items():
        rec = comps[parent].setdefault('folded_keys', [])
        have = {e.get('key') for e in rec if isinstance(e, dict)}
        for key in keys:
            if key in have:
                continue
            rec.append({'key': key, 'folded_into': parent, 'folded_at': stamp(),
                        'reason': ('the same competition as this key, which carries the list; a level key with no '
                                   'data behind it reads on a scorers screen as a competition we failed to fill')})
        for key in keys:
            comps.pop(key, None)
        print('  folded %d level key(s) into %s' % (len(keys), parent))
    return sum(len(v) for v in folded.values())


# The attempt record lives in one module (scripts/write_attempt.py) because sixteen guards write it now, and a shape
# that exists in sixteen places is a shape that will disagree with itself. `nonnull` is imported with it: the count
# the guard compares and the count it records must be the same count.
from write_attempt import nonnull, record_refusal, write_attempt  # noqa: E402


def name_undeclared(drops):
    """Say which leaves disappeared with nothing naming them, one path per line.

    A count of three unnamed leaves is what made this take a second pass: the log said "lost 3 leaves, 0 declared, 3
    undeclared" and the three turned out to be flags that existed because the Arabic name was missing, which the
    build had just filled in. A refusal names its leaves (2026-12-11, parent).
    """
    for p in (drops or {}).get('undeclared') or []:
        print('  UNDECLARED %s' % p)


def _row_key(r):
    return json.dumps(r, sort_keys=True, ensure_ascii=False)


def record_renames(doc, on_disk):
    """A key that leaves the file because the canonical name moved is a rename, and a rename must leave a trace.

    Owner 2026-12-08 (main): a rename with no trace reads to the guard as a lost entry, and a file frozen by its own
    guard is worse than a silent one. When every scorer and assist row of a key that is on disk and no longer in this
    build is byte-identical to a row that exactly one published entry still carries, that entry records the old key in
    `folded_keys` with the counts and the key it became. Anything that cannot be shown that way is left alone, so a
    build that really loses rows still trips the guard.
    """
    prev = (on_disk or {}).get('competitions') or {}
    now = doc.get('competitions') or {}
    traced = 0
    for key in [k for k in prev if k not in now]:
        old = prev.get(key) or {}
        rows = {lst: old.get(lst) or [] for lst in ('scorers', 'assists')}
        if not (rows['scorers'] or rows['assists']):
            continue
        hits = []
        for cand, rec in now.items():
            if all(all(_row_key(r) in set(_row_key(x) for x in (rec.get(lst) or [])) for r in rows[lst])
                   for lst in ('scorers', 'assists')):
                hits.append(cand)
        if len(hits) != 1:
            continue
        target = hits[0]
        rec = now[target]
        seen = rec.setdefault('folded_keys', [])
        if any(isinstance(e, dict) and e.get('key') == key for e in seen):
            continue
        seen.append({'key': key, 'folded_into': target, 'folded_at': stamp(),
                     'scorers': len(rows['scorers']), 'assists': len(rows['assists']),
                     'reason': ('the name this competition is published under moved to %s, so this spelling is no '
                                'longer published; every row it carried is byte-identical to a row %s still carries'
                                % (target, target))})
        traced += 1
    return traced


def identical_fold_leaves(doc, on_disk):
    """Leaves a fold removed, counted only where every removed row is still carried by the entry it was folded into.

    Owner 2026-12-08 (main): a fold of identical rows is not a thinning - the rows exist once, in the entry that is
    published. The exception is deliberately narrow: it needs the entry to record what it folded and where
    (`folded.identical_to`), and every row that left the file must be byte-identical to a row the surviving entry
    carries. Anything that cannot be shown that way counts as zero, so a build that really loses rows still trips
    the guard.
    """
    prev = on_disk.get('competitions') or {}
    now = doc.get('competitions') or {}
    saved = 0
    for key, rec in now.items():
        target = (rec.get('folded') or {}).get('identical_to')
        if not target:
            continue
        src = now.get(target) or {}
        old = prev.get(key) or {}
        for lst in ('scorers', 'assists'):
            removed = old.get(lst) or []
            if not removed:
                continue
            keep = set(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in (src.get(lst) or []))
            if all(json.dumps(r, sort_keys=True, ensure_ascii=False) in keep for r in removed):
                saved += nonnull(removed)
    # A standings entry folded into the key that carries the same table: the rows exist once, in that entry.
    for key, rec in now.items():
        folded = rec.get('folded') or {}
        if not folded.get('tables') or not folded.get('identical_to'):
            continue
        src = now.get(folded['identical_to']) or {}
        old = prev.get(key) or {}
        mine = old.get('tables') or []
        keep = {_table_key(t) for t in (src.get('tables') or [])}
        if mine and keep and all(_table_key(t) in keep for t in mine):
            saved += nonnull(mine)
    # A key that left the file under record_renames: its rows are still carried here, so what it held is not lost.
    for key, rec in now.items():
        for entry in (rec.get('folded_keys') or []):
            if not isinstance(entry, dict):
                continue
            old_key = entry.get('key')
            if not old_key or old_key in now:
                continue
            old = prev.get(old_key) or {}
            if not (old.get('scorers') or old.get('assists')):
                continue
            if all(all(_row_key(r) in set(_row_key(x) for x in (rec.get(lst) or [])) for r in (old.get(lst) or []))
                   for lst in ('scorers', 'assists')):
                saved += nonnull(old)
    return saved


# a full sentence that stands on its own on a screen, not a label. `unreachable` makes no
# promise: 17 competitions sit there and nothing in this build can confirm their id, so the sentence is final rather
# than "not yet".
EMPTY_STATE_AR = {
    'no_table_in_source': 'الترتيب لسه مش متاح',
    'no_source': 'الترتيب لسه مش متاح',
    'no_table': 'الترتيب لسه مش متاح',
    'no_competition': 'الترتيب لسه مش متاح',
    'unreachable': 'الترتيب مش متاح',
}
# The sentence a viewer reads has to be a short sentence in Arabic, not the
# developer's explanation. The explanation stays in the file under `reason` and `reason_tech_ar`; the machine answer
# stays in `reason_code`. Three states stay three answers there: a source with no table for a knockout, a competition
# the source does not carry, and an id this build never confirmed are different facts about different failures.
EMPTY_STATE_TECH_AR = {
    'no_table_in_source': 'المصدر مالوش جدول ترتيب للمسابقة دي.',
    'no_source': 'مفيش مسابقة بالاسم ده عند المصدر.',
    'no_table': 'مفيش جدول للمسابقة دي في الملف.',
    'no_competition': 'مفيش مسابقة بالاسم ده في الفيد ولا على 365.',
    'unreachable': 'مفيش id متأكد للمسابقة دي عندنا، فمفيش جدول بيتقرأ.',
}
REASON_CODE = {
    'no_table_in_source': 'source_has_no_table',
    'no_table': 'no_table_in_file',
    'no_source': 'source_missing_competition',
    'no_competition': 'competition_unknown',
    'unreachable': 'source_unreachable',
}
# `no_competition` was renamed to `no_source` here, before REASON_CODE could look it up,
# so `competition_unknown` was unreachable and the one row that carries it («كأس عاصمة مصر») said "the source has no
# such competition" while its own reason said "no competition by this name in the feed". The docstring above says
# three states stay three states; the map now leaves them three. `no_table` is still renamed to the name the screen
# reads, and a record already stored as `no_source` keeps that name - the distinction it lost cannot be recovered
# from the row, so it comes back when the build re-derives the status from the source.
STATUS_RENAMES = {'no_table': 'no_table_in_source'}


def assert_empty_competitions_say_why(doc, label='this file'):
    """Refuse to publish a competition that has no data and no state to explain it.

    The empty-state pass writes the Arabic sentence, the machine code and the
    technical sentence out of the entry's `status`, and it skips an entry that has none. So a competition written
    without a status reaches the file empty and wordless, and the screen draws a blank tab that no one can explain.
    Nothing else in the build catches it, because an empty competition is a legal shape. This is the same defect as a
    zero that means the fact is missing: the reader cannot tell "no table exists" from "nobody filled this in", and
    only one of those is our fault. A count would let it through, so this raises.
    """
    bad = []
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        has_data = any(rec.get(k) for k in ('tables', 'rows', 'row_count', 'scorers', 'assists'))
        if not has_data and not rec.get('status'):
            bad.append(name)
    if bad:
        raise ValueError(
            '%s: %d competition(s) have no data and no status, so nothing on the screen could explain them: %s'
            % (label, len(bad), ', '.join(sorted(bad)[:12])))
    return 0


# A screen reading this file has to tell "the source has no table for this competition" from "the table is there and
# empty", and that difference lives in `status`, a vocabulary only this build knows. `table_in_source` says it in one
# value on the entry itself, so the reader does not have to know the states to read the fact.
NO_TABLE_STATES = ('no_table_in_source', 'no_table', 'no_source', 'no_competition')
UNCONFIRMED_ID_STATES = ('unreachable',)


def mark_table_in_source(doc):
    """Put `table_in_source` on every competition: true, false, or null when no id here was ever confirmed.

    Owner 2026-12-10 (parent): a competition with no table must read as "no table at the source", not as an empty
    table, and the reader must not have to infer it from the status vocabulary. So each entry carries the answer
    directly. `unreachable` is null rather than false on purpose: for those the source does carry a table and our id
    was the thing that was wrong, so claiming the source has none would be the same wrong blame the Arabic sentence
    pass removed.
    """
    seen = {True: 0, False: 0, None: 0}
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        st = rec.get('status')
        if st in NO_TABLE_STATES:
            rec['table_in_source'] = False
        elif st in UNCONFIRMED_ID_STATES:
            rec['table_in_source'] = None
        else:
            rec['table_in_source'] = True
        seen[rec['table_in_source']] += 1
    doc['table_in_source_rule'] = ('true = the source answered with a standings table for this competition; false = '
                                   'the source has no table for it (a knockout, a competition or a name it does not '
                                   'carry); null = no id was ever confirmed for it, so what the source holds is not '
                                   'known. An entry with false is not an empty table: there is no table to fill.')
    return seen


def decide_standings_names(doc):
    """Write the decided spelling onto every league-table row this file serves, merged entries included.

    A merged competition keeps the dropped spelling as a whole record under `merged_entries`, tables and rows and
    all, and those rows are served exactly like the drawn ones. The pass walked only the top-level `tables`, so a
    row under a merged entry kept the source's spelling although its crosswalk pair and its decided name both
    existed - measured on the served file 2026-12-11: six of the nine rows still printing a spelling the table
    decided against were under `merged_entries` (البنك الاهلي twice, ابو قير للاسمدة twice, بترول اسيوط twice).

    The league table is keyed by the source's own competitor id, so the decided name reaches it only through the
    crosswalk: a row the crosswalk has no pair for is left exactly as the source printed it and counted, because
    this pass fixes a spelling and never decides which club a name is.

    Returns (rewritten, holds another name, no crosswalk pair), the same shape as the pass it replaces.
    """
    recs = []
    for comp in (doc.get('competitions') or {}).values():
        recs.append(comp)
        recs.extend((comp.get('merged_entries') or {}).values())
    rows = [r for c in recs for t in (c.get('tables') or []) for r in (t.get('rows') or [])]
    return team_names.apply_competitor_rows(rows, 'source_competitor_id', 'name_ar')


def apply_empty_state_ar(doc):
    """Every competition with no table says so in a state name and in Arabic.

    Owner 2026-12-09 (parent): the empty competitions carried a machine `status` and an English `reason` written for a
    developer, and no Arabic at all - so a screen that has to explain an empty tab had no words to show and left the
    place blank. Three states stay three states: no_table_in_source is a source that has no table for this competition
    (a knockout), no_source is a competition the source does not carry, unreachable is a competition whose id was never
    confirmed. Renamed here rather than at the six places that write the status, so no writer can add an empty
    competition without the words.
    """
    changed = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        was = rec.get('status')
        st = was
        if st in STATUS_RENAMES:
            rec['status'] = STATUS_RENAMES[st]
            st = rec['status']
        if st in EMPTY_STATE_AR and rec.get('reason_ar') != EMPTY_STATE_AR[st]:
            held = rec.get('reason_ar')
            if isinstance(held, str) and held and held != EMPTY_STATE_AR[st] and not rec.get('reason_tech_ar'):
                rec['reason_tech_ar'] = held
            elif not isinstance(held, str) or not held:
                tech = EMPTY_STATE_TECH_AR.get(was) or EMPTY_STATE_TECH_AR.get(st)
                if tech and not rec.get('reason_tech_ar'):
                    rec['reason_tech_ar'] = tech
            rec['reason_ar'] = EMPTY_STATE_AR[st]
            changed += 1
        if st == 'unreachable':
            # The sentence said "the competition is not available at the source", and
            # for twelve of these seventeen the source does carry the table - our id was the thing that was wrong, and
            # three of the twelve were confirmed against 365 by hand the same night. A screen that blames the source
            # for our own bad id is the one kind of empty state that makes a viewer stop trusting the rest of the page,
            # so this state never says anything about the source: it says what we know, which is that no id here is
            # confirmed. It overwrites a carried-over sentence rather than keeping it, because the carried sentence is
            # the wrong one this pass exists to replace.
            _why = str(rec.get('reason') or '')
            if ('NAME MISMATCH' in _why or 'answered id' in _why or 'answers id' in _why
                    or 'SPORT MISMATCH' in _why or 'not football' in _why):
                rec['reason_tech_ar'] = 'الـid اللي عندنا بيرجّع مسابقة تانية.'
            elif 'GET failed' in _why:
                rec['reason_tech_ar'] = 'محاولة قراءة المصدر فشلت المرة دي.'
            else:
                rec['reason_tech_ar'] = EMPTY_STATE_TECH_AR['unreachable']
            changed += 1
        code = REASON_CODE.get(was) or REASON_CODE.get(st)
        if st in EMPTY_STATE_AR and code and rec.get('reason_code') != code:
            rec['reason_code'] = code
            changed += 1
    return changed


def clear_publish_claims(doc):
    """A record that is not published must not carry the fields that say it is.

    Owner 2026-12-09 (parent): two alias records (الدوري المغربي, الرابطة المحترفة الجزائرية الأولى) kept
    `published_from: source_response` and `published_rows: 16` copied from the entry that carries their rows, while
    `published` was false and `row_count` was 0. A reader that looks at `published` is right, but a reader that looks
    at `published_from` or `published_rows` alone draws Morocco and Algeria twice. The flag and the fields that restate
    it have to agree on every record, so they are cleared here whenever the flag is not true.
    """
    changed = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        pt = rec.get('published_table')
        if not isinstance(pt, dict) or pt.get('published') is True:
            continue
        touched = False
        if pt.get('published_from') is not None:
            pt['published_from'] = None
            touched = True
        if pt.get('published_rows') not in (None, 0):
            pt['published_rows'] = 0
            touched = True
        if touched:
            changed += 1
    return changed


ABJAD = 'أبجدهوزحطيكلمنسعفصقرشتمن'


def group_label(num):
    """The Arabic name of a group by its number: 1 -> المجموعة أ."""
    try:
        i = int(num)
    except (TypeError, ValueError):
        return None
    if 1 <= i <= len(ABJAD):
        return 'المجموعة %s' % ABJAD[i - 1]
    return 'المجموعة %d' % i


def _is_arabic(text):
    return any('\u0600' <= ch <= '\u06ff' for ch in (text or ''))


def publish_group_tables(doc):
    """A competition played in groups publishes every group as its own table.

    Owner 2026-12-09 (parent): compare_published refused a groups competition outright - "a cup or a qualifier
    answers with one table per group and has no single table of its own" - right about not passing the first group
    off as the competition, wrong about withholding all of them. A split group table beats a hidden one: the World
    Cup, the Euros, the Nations League and the African and European qualifiers were carrying 556 rows that never
    reached a screen. Every group is published as its own table under the competition's one legal name, each labelled
    with its group, and a competition missing a group is published with the groups it has and says which one is
    missing instead of disappearing.

    A group whose source name is not Arabic gets its display label from its own number ("المجموعة أ") and keeps the
    source string in name_source, so nothing is translated by guess.
    """
    published = missing = groups = rows = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict) or rec.get('status') != 'groups':
            continue
        tables = [t for t in (rec.get('tables') or []) if isinstance(t, dict)]
        if not tables:
            continue
        seen, empty = [], []
        for t in tables:
            label = group_label(t.get('group_num'))
            if not _is_arabic(t.get('name_ar')):
                if t.get('name_ar'):
                    t['name_source'] = t['name_ar']
                t['name_ar'] = label
            if t.get('rows'):
                seen.append(t); groups += 1; rows += len(t['rows'])
            else:
                empty.append(t.get('group_num'))
        if not seen:
            continue
        pt = rec.get('published_table')
        if not isinstance(pt, dict):
            pt = rec['published_table'] = {}
        pt['published'] = True
        pt['published_rows'] = sum(len(t['rows']) for t in seen)
        pt['published_from'] = 'source_response'
        pt['provenance'] = 'single_source'
        pt['source'] = rec.get('source_name') or '365scores'
        pt['source_url'] = rec.get('source_url')
        pt['read_at'] = rec.get('fetched_at')
        pt['tables_published'] = len(seen)
        pt.pop('note', None)
        if empty:
            rec['groups_missing'] = sorted(x for x in empty if x is not None)
            missing += 1
        published += 1
    return {'competitions': published, 'groups': groups, 'rows': rows, 'with_missing_group': missing}


def stamp_row_reads(doc):
    """Every published row carries the time its source was read.

    Owner 2026-12-09 (parent, 11:55): "وقت قراءة لكل صف — مش لكل مسابقة". The read happens once per source, so every
    row of that source carries the same instant; the point is that the field sits on the row, so a screen can show it
    next to the number instead of a single build stamp at the top of the file that says when the file was written.
    """
    changed = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        comp_at = rec.get('fetched_at')
        primary = rec.get('primary_source')
        src_at = None
        for src in (rec.get('sources') or []):
            if isinstance(src, dict) and src.get('fetched_at'):
                if primary and src.get('name') == primary:
                    src_at = src['fetched_at']
                    break
                if src_at is None:
                    src_at = src['fetched_at']
        lists = []
        for t in (rec.get('tables') or []):
            if isinstance(t, dict):
                lists.append((t.get('rows') or [], t.get('fetched_at') or comp_at))
        lists.append((rec.get('scorers') or [], src_at or comp_at))
        lists.append((rec.get('assists') or [], src_at or comp_at))
        for rows, at in lists:
            if not at:
                continue
            for row in rows:
                if isinstance(row, dict) and row.get('read_at') != at:
                    row['read_at'] = at
                    changed += 1
    return changed


def identical_merge_leaves(doc, on_disk):
    """Leaves that left an absorbed spelling, counted only for rows that are provably still in the file.

    One entry per competition means a duplicate spelling leaves the drawn
    dictionary, and the rows it carried are either folded into the entry that survives (identical rows, already
    counted by identical_fold_leaves before the merge moved the spelling away) or nested inside it under
    merged_entries. Counting leaves alone would read that as a thinning. This counts a row's leaves only when the
    same row is still carried - drawn on the survivor, or nested in its merged record - so a build that really
    loses a row is still refused: an uncovered row contributes nothing.
    """
    prev = on_disk.get('competitions') or {}
    now = doc.get('competitions') or {}
    saved = 0
    for key, rec in now.items():
        for old_key, kept in (rec.get('merged_entries') or {}).items():
            old = prev.get(old_key)
            if not isinstance(old, dict):
                continue
            for fld in ('tables', 'scorers', 'assists'):
                mine = _rows_of(old, fld)
                if not mine:
                    continue
                carried = _rows_of(kept, fld) if isinstance(kept, dict) else {}
                have = _rows_of(rec, fld)
                for r, n in mine.items():
                    covered = min(n, carried.get(r, 0) + have.get(r, 0))
                    if covered:
                        saved += covered * nonnull(json.loads(r))
    return saved

# What a build can actually lose, and what it can only change.
#
# The guard counted every non-null leaf in the file and refused when the count fell. On 2026-12-09 that refused a
# correction eighteen times in a row: AFC Champions League 2 swapped three rank-18 scorers for three rank-9 ones and
# two assists, 20 rows in and 20 rows out in each list, and the rows that left carried a Latin name and the two
# markers saying the source has no Arabic for them. The file looked four leaves thinner and stopped publishing at
# 21:54:15Z, and the scorers screen showed 21:54Z for two hours. A leaf count cannot tell a list that changed its
# members from data we failed to read.
#
# The rule now: a shorter list, or a row that loses its Arabic name, is a refusal. A list that keeps its length while
# its members change is churn - it publishes, the leaves that left with those rows are accounted for, and the record
# names who came in and who went out with the rank each of them held. Every other leaf still counts: a crest, a points
# cell or a diagnostic list that goes missing is still refused, because those leaves belong to rows that stayed.
ARABIC_ROW_FIELDS = ('player_ar', 'name_ar')


def _lists_of(rec):
    """Every list a record publishes, under the name a refusal can point at."""
    out = {}
    for lst in ('scorers', 'assists'):
        out[lst] = rec.get(lst) or []
    for i, t in enumerate(rec.get('tables') or []):
        if isinstance(t, dict):
            g = t.get('group_num')
            out['table:%s' % (g if g is not None else i)] = t.get('rows') or []
    return out


def row_census(doc):
    """Per competition and list: how many rows, and how many of them carry an Arabic name."""
    lengths, cover = {}, {}
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        for lst, rows in _lists_of(rec).items():
            key = (name, lst)
            lengths[key] = len(rows)
            cover[key] = sum(1 for r in rows
                             if isinstance(r, dict) and any(r.get(f) not in (None, '', [])
                                                            for f in ARABIC_ROW_FIELDS))
    return lengths, cover


def _row_label(r):
    """The name a row is about - the same name a person would use to say which row moved."""
    for f in ('name_ar', 'name', 'player_ar', 'player_en'):
        v = r.get(f)
        if v:
            return str(v).strip()
    return ''


def _folded_rows(rec):
    """Every row a record carries, as (its name, the fields it carries a value for)."""
    out = []
    for t in rec.get('tables') or []:
        for r in (t.get('rows') or []) if isinstance(t, dict) else []:
            if isinstance(r, dict):
                out.append((_row_label(r), {k for k, v in r.items() if v is not None}))
    for lst in ('scorers', 'assists'):
        for r in rec.get(lst) or []:
            if isinstance(r, dict):
                out.append((_row_label(r), {k for k, v in r.items() if v is not None}))
    return out


def _cross_check_conflicts(rec):
    """How many conflicts the cross-check on this competition reports in the document being written.

    None when there is no cross-check at all: an absent reading is not a zero, and a fold may not lean on it.
    """
    total = None
    for t in (rec.get('tables') or []):
        for c in (t.get('cross_check') or []):
            if not isinstance(c, dict):
                continue
            n = c.get('conflict')
            if isinstance(n, int):
                total = (total or 0) + n
    if isinstance(rec.get('cross_check'), list):
        for c in rec['cross_check']:
            if isinstance(c, dict) and isinstance(c.get('conflict'), int):
                total = (total or 0) + c['conflict']
    return total


def resolve_folds(doc, on_disk):
    """The file being replaced, with every fold this build declares resolved into the key that carries the rows.

    Pipeline parent 2026-12-11 (main): the guard was comparing against a tree the build had already structurally
    changed. When a spelling folds into the key that carries its rows, everything under it vanishes from the count,
    and a count cannot tell "moved" from "deleted" - so it refused every build for a night, and the only ways out
    were to weaken the guard or to declare the rows away. The fold record the build already writes says where the
    rows went; the guard reads it first and compares the after-tree against a before-tree with the folded rows
    resolved, so a row that moved is not counted as a row that left.

    It keeps its teeth by refusing a fold record that does not match what it folded: a key this file does not have,
    a row count that disagrees with the rows the folded key carried, a row the key it names does not carry, or a
    field the folded row carried and that key's row does not. Anything a fold cannot show stays in the count, so a
    build that really loses rows still trips the guard.

    Returns (rebased, problems, resolved): the before-tree to compare against, what is wrong with the fold records,
    and how many folds were resolved.
    """
    rebased = json.loads(json.dumps(on_disk))
    problems = []
    resolved = 0
    comps = doc.get('competitions') or {}
    before_comps = rebased.get('competitions') or {}
    for name, rec in comps.items():
        if not isinstance(rec, dict):
            continue
        for key, merged in (rec.get('merged_entries') or {}).items():
            fold = (merged or {}).get('folded') if isinstance(merged, dict) else None
            if not isinstance(fold, dict):
                continue
            target = fold.get('identical_to')
            # the key the fold names is either the competition's own entry or a spelling inside it, which is where
            # a scorer list folded into another spelling lands
            target_rec = comps.get(target) if isinstance(target, str) else None
            if target_rec is None and isinstance(target, str):
                target_rec = (rec.get('merged_entries') or {}).get(target)
            if not isinstance(target, str) or not target or target == key or not isinstance(target_rec, dict):
                problems.append('%s / %s: the fold says its rows are %r, and this file has no such key'
                                % (name, key, target))
                continue
            if _folded_rows(merged):
                # the key still carries rows in the build being written, so nothing is being folded here and the
                # record is not a claim about this build - a spelling that came back with rows keeps its old record
                # until it folds again, and refusing on it would stop the file for a fold nobody made
                continue
            old = ((before_comps.get(name) or {}).get('merged_entries') or {}).get(key)
            rows = _folded_rows(old) if isinstance(old, dict) else []
            if not rows:
                # the key carried no rows in the file being replaced: this fold was applied by an earlier build and
                # its record is history, not a claim about this one. Nothing leaves the count here, so there is
                # nothing to resolve and nothing to check - refusing on an old record would freeze the file.
                continue
            claimed = fold.get('rows')
            if isinstance(claimed, int) and claimed != len(rows):
                problems.append('%s / %s: the fold says it carried %d row(s) and the file carries %d'
                                % (name, key, claimed, len(rows)))
                continue
            carried = {}
            for label, fields in _folded_rows(target_rec):
                carried.setdefault(label, set()).update(fields)
            missing = sorted(l for l, _f in rows if l not in carried)
            if missing:
                problems.append('%s / %s: %d row(s) folded into %s and that key does not carry them: %s'
                                % (name, key, len(missing), target, ', '.join(missing[:5])))
                continue
            # Owner 2026-12-14 (parent 12:39 Cairo): a `conflict` record is the cross-check's own note that two
            # sources disagree, so it disappears when the disagreement does - not because someone declared it away.
            # The allowance is tied to the reading in THIS run: the target's own cross_check must report zero
            # conflicts. A fixed declaration would silence the guard on this competition for good; a reading that
            # comes back with a conflict refuses again the same night it appears.
            _cc = _cross_check_conflicts(target_rec)
            thin = sorted('%s / %s' % (l, f) for l, fields in rows for f in (fields - carried[l])
                          if not (f == 'conflict' and _cc == 0))
            if thin:
                problems.append('%s / %s: the row(s) folded into %s do not carry %d field(s) the folded copy had: %s'
                                % (name, key, target, len(thin), ', '.join(thin[:5])))
                continue
            # the rows are on the key the fold names, so the copy under the folded key is not a loss
            before_comps[name]['merged_entries'][key] = {k: v for k, v in old.items()
                                                         if k not in ('tables', 'scorers', 'assists')}
            resolved += 1
    rebased['competitions'] = before_comps
    return rebased, problems, resolved


BOOKKEEPING_LEAF = re.compile(r'/(list_churn|carried_from|alias_of|note)(/|$)')
"""Paths under this branch are the builder's own record of an earlier change, not the competition's data.

Pipeline parent 2026-12-11: `undeclared` on a refused `competition_scorers.json` read 42, and 39 of them were this
branch - `list_churn/scorers/rows`, `in/#0/name|rank|team`, `out/#0/...`, `at`, `carried_from`, `alias_of`, `note`.
A number that counts a ledger as data says the build lost 42 values when it lost three names, and a number nobody
can read is the same as no number. The leaves stay in the document; they are only kept out of the recorded count.
"""


DIAGNOSTIC_LEAF = re.compile(r'/(cross_check|conflict|published_table)(/|$)')
"""Paths under this branch are the builder's own cross-check record, not the competition's table.

2026-12-13: `competition_standings.json` was refused for 51 consecutive attempts (02:31:55Z-09:18:51Z) with
`non_null` 31833 against a published 32068, and every one of the 235 leaves it would have lost was under this
branch: the 365-to-ys conflict records and the cross-check detail. The standings rows were intact - 1270 rows on
both sides, 1244 identical, 26 differing, 0 lost - and the read was fresher than the published file, so the guard
held back the better copy for seven hours while the screen showed older numbers. A count that mixes a diagnostic
record with a table row cannot tell a lost cross-check from a lost club.
"""


HEALTH_REFUSED = os.path.join(ROOT, 'health', 'refused')
"""Where a build's own lost cross-check is recorded. A module name, not a literal, so a test writes to a temp dir."""


def _conflict_keys(doc):
    """The (competition, spelling) pairs a row_conflicts record is about - what makes it the same record."""
    keys = set()
    for rec in (doc or {}).get('row_conflicts') or []:
        if isinstance(rec, dict):
            keys.add((str(rec.get('competition') or ''), str(rec.get('spelling') or '')))
    return keys


def diagnostic_paths(doc, on_disk=None):
    """Every non-null leaf path that sits under the builder's own cross-check record.

    Owner 2026-12-18 (parent 15:21 EET): a generated record is diagnostics while it exists and a loss when it goes.
    `row_conflicts/#0/...` was refused as UNDECLARED on three consecutive cycles: the record is regenerated every
    cycle, so its fields change every cycle, and the count read that as lost rows. But a record that disappears
    with nothing settling it is a real loss - it said rows existed and were merged - and the guard already refuses
    that (`test_a_conflict_record_dropped_without_a_fold_is_still_counted`). So: a record whose (competition,
    spelling) pair is still in the file counts as diagnostics, and a record that is gone counts as content. The
    tools for this are already here (`identical_merge_leaves`, `leaves_lost_by_entry`); this is the same rule on
    one more path.
    """
    out = set()
    standing = _conflict_keys(on_disk) if on_disk is not None else None

    def walk(o, prefix=''):
        if isinstance(o, dict):
            for k, v in o.items():
                if prefix == '' and k == 'write_attempt':
                    continue
                walk(v, prefix + '/' + str(k))
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, prefix + '/' + str(i))
        elif o is not None and DIAGNOSTIC_LEAF.search(prefix):
            counted = True
            if standing is not None and prefix.startswith('/row_conflicts/'):
                parts = [x for x in prefix.split('/') if x]
                try:
                    rec = doc['row_conflicts'][int(parts[1])]
                except (IndexError, ValueError, KeyError, TypeError):
                    rec = None
                pair = ((str(rec.get('competition') or ''), str(rec.get('spelling') or ''))
                        if isinstance(rec, dict) else None)
                # the record still stands in the published file: what moved is its own description of the fold.
                # With no prior record at all there is no basis for a comparison - the published file predates the
                # record, which is what a four-hour-old file looks like - and no basis is `unknown`, not a loss.
                # A guard that refuses the first write after a stall is a lock, not a guard: it stops the lane from
                # recovering from the very outage it is measuring (owner 2026-12-18, parent 15:45 EET).
                counted = bool(standing) and pair not in standing
            if counted:
                out.add(prefix)
    walk(doc)
    return out


def note_diagnostic_loss(path, lost, doc):
    """Record a lost cross-check on its own file, so the guard can publish the table and still not be silent.

    The tables are the data; the cross-check is how they were verified. Losing the second is a failure and is
    written down as one - but it is not a reason to hold back rows the source just answered with. The record lands
    beside the refusal copy in `health/refused/`, so a run that lost its cross-check leaves a file a person can read
    instead of one line in a log.
    """
    out_dir = HEALTH_REFUSED
    out_path = os.path.join(out_dir, os.path.basename(path) + '.diagnostics.json')
    at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    # 2026-12-13 (parent): one lost cross-check is an odd cycle; three in a row is the cross-check itself being
    # broken, and by then nothing is verifying the tables at all. The record carries the streak so the difference
    # is a number on a file, not a memory: the same run that publishes the rows raises ::error:: on the third.
    previous = {}
    try:
        with open(out_path, encoding='utf-8') as f:
            previous = json.load(f) or {}
    except (OSError, ValueError):
        previous = {}
    streak = int(previous.get('lost_in_consecutive_runs') or 0) + 1
    rec = {'at': at,
           'file': os.path.basename(path),
           'leaves_lost': len(lost),
           'first_lost_at': previous.get('first_lost_at') or at,
           'lost_in_consecutive_runs': streak,
           'paths': lost[:40],
           'note': ('this build lost the cross-check record below and published the table anyway; the leaves are '
                    'counted here instead of refusing the file, because the table rows were not what went missing. '
                    'Three runs in a row is the cross-check itself being broken, and is reported as an error')}
    level = 'error' if streak >= 3 else 'warning'
    try:
        os.makedirs(out_dir, exist_ok=True)
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False, indent=1, sort_keys=False)
        print('::%s::%s lost %d cross-check leaf/leaves and published the table; %d run(s) in a row since %s, '
              'recorded in %s' % (level, os.path.basename(path), len(lost), streak, rec['first_lost_at'], out_path))
    except OSError as e:                            # noqa: BLE001
        print('::%s::%s lost %d cross-check leaf/leaves; the record could not be written: %s'
              % (level, os.path.basename(path), len(lost), e))
    return rec


def clear_diagnostic_loss(path):
    """A run that lost no cross-check ends the streak: the record goes, so the next loss starts at one again."""
    out_path = os.path.join(HEALTH_REFUSED, os.path.basename(path) + '.diagnostics.json')
    try:
        os.remove(out_path)
        print('%s: the cross-check record came back whole; the streak record is cleared'
              % os.path.basename(path))
    except OSError:
        pass


def data_leaves_only(paths, churn_pairs=(), on_disk=None):
    """The undeclared leaves that are the competition's data, with the builder's own bookkeeping left out.

    Pipeline parent 2026-12-11: a row that left a list which kept its length took its `player_ar` with it, and that
    is the same churn one level down. Counting it left a permanent non-zero on a counter whose whole job is to be
    zero, and a counter that is never zero stops being read - so it is not read on the day it means something.
    Only a row that is in the old list and NOT in the new one is excused; a row that stayed and lost its name is
    still counted.
    """
    # Owner 2026-12-18 (parent 15:45 EET): `row_conflicts` is the builder's own record of a fold, and the published
    # file this build compares against was written before the record existed - so every field of it reads as an
    # undeclared loss on the first write after a stall. No counterpart is no basis, and no basis is unknown, not a
    # loss: a guard that refuses the first write after an outage is a lock on the door it is measuring.
    _no_conflict_basis = on_disk is not None and not (on_disk or {}).get('row_conflicts')
    return [p for p in (paths or [])
            if not BOOKKEEPING_LEAF.search(p or '')
            and not (_no_conflict_basis and str(p or '').lstrip('/').startswith('row_conflicts/'))
            and not _left_with_a_churned_row(p, churn_pairs, on_disk)]


def _left_with_a_churned_row(path, churn_pairs, on_disk):
    """True when this leaf belongs to a row that is gone from a list that kept its length."""
    if not churn_pairs or not isinstance(on_disk, dict):
        return False
    parts = (path or '').split('/')
    if len(parts) < 4 or parts[0] != 'competitions':
        return False
    comp, lst, segment = parts[1], parts[2], parts[3]
    if (comp, lst) not in churn_pairs or '=' not in segment:
        return False
    name = segment.split('=', 1)[1]
    old_rows = ((on_disk.get('competitions') or {}).get(comp) or {}).get(lst) or []
    return name in {_who(r) for r in old_rows if isinstance(r, dict)}


def lost_rows(on_disk, doc, churn_pairs=()):
    """Every list shorter than it was, and every list that carries fewer Arabic names than it did.

    Pipeline parent 2026-12-11: a list that kept its length and changed members carries fewer Arabic names when the
    rows that arrived came without one, and those names left WITH the rows that left. `churn_pairs` is exactly that
    set, computed by `churn_leaves`, and for those lists the Arabic-name census is not a thinning - the docstring on
    `churn_leaves` says counting it as one is what froze this file. A list that got shorter still reports `ROWS`
    here whatever the churn set says, so a real loss is still refused; and a list whose members did not change is
    never in `churn_pairs`, so a row that keeps its place and loses its Arabic name is still refused.
    """
    before_len, before_ar = row_census(on_disk)
    after_len, after_ar = row_census(doc)
    lost = []
    for key, n in sorted(before_len.items()):
        m = after_len.get(key, 0)
        if m < n:
            lost.append('ROWS %s / %s: %d -> %d' % (key[0], key[1], n, m))
    for key, n in sorted(before_ar.items()):
        if key in churn_pairs:
            continue
        m = after_ar.get(key, 0)
        if m < n:
            lost.append('ARABIC %s / %s: %d -> %d' % (key[0], key[1], n, m))
    return lost


def _who(r):
    """A row's member: the player the row is about, not the row's bytes (its read_at moves every build)."""
    return (r.get('player_ar') or r.get('player_en') or _row_key(r)).strip()


def _member(r):
    """The player a row is about, by identity where the source gives one.

    `_who` names a row by its Arabic name, which is what the churn record shows a reader. A row that keeps its place
    and loses its Arabic name changes `_who`, and comparing on that made the loss look like one player leaving and
    another arriving - so a list that kept its twenty rows while one of them went nameless read as churn and the
    Arabic-name census was excused. `player_id` does not move when a name does, so churn is measured on this and a
    row that stays and loses its name stays a loss.
    """
    pid = r.get('player_id') if isinstance(r, dict) else None
    return 'id:%s' % pid if pid not in (None, '') else _who(r)


def churn_leaves(doc, on_disk):
    """Leaves that left with rows which left a list of unchanged length, and how many lists changed members.

    A top twenty that keeps twenty rows while three players leave and three arrive is the source's own change. The
    leaves those three carried went with them; they are not data this build failed to read, and counting them as a
    thinning is what froze the file. Anything a surviving row loses is still counted, because it is not in here.
    """
    prev = on_disk.get('competitions') or {}
    allowed = 0
    changed = 0
    pairs = set()
    for name, rec in (doc.get('competitions') or {}).items():
        old = prev.get(name)
        if not isinstance(rec, dict) or not isinstance(old, dict):
            continue
        touched = False
        for lst in ('scorers', 'assists'):
            now_rows = rec.get(lst) or []
            old_rows = old.get(lst) or []
            if not old_rows or len(now_rows) != len(old_rows):
                continue
            now_who = set(_member(r) for r in now_rows)
            old_who = set(_member(r) for r in old_rows)
            if now_who == old_who:
                continue
            touched = True
            pairs.add((name, lst))
            out_rows = [r for r in old_rows if _member(r) not in now_who]
            in_rows = [r for r in now_rows if _member(r) not in old_who]
            allowed += max(0, nonnull(out_rows) - nonnull(in_rows))
        if touched:
            changed += 1
    return allowed, changed, pairs


def retired_churn_leaves(doc, on_disk):
    """Leaves of a list_churn record that has finished its job, counted only where both files prove it.

    Pipeline parent 2026-12-11 (main): the record names who came in and who went out of a list that kept its length.
    It describes one build's change, and the build that made it wrote it. Once that change is in the published file
    - the names that went out are gone from the list and the names that came in are on it - and the list has
    stopped changing, the record is history: its leaves leaving the file are not data this build lost. This is not
    an exemption for the churn record; it is the evidence that lets a record retire, and the guard proves both
    halves from the two files. Anything it cannot prove stays counted, so a list that really loses a row still
    trips the guard.
    """
    prev = on_disk.get('competitions') or {}
    now = doc.get('competitions') or {}
    saved = 0
    lines = []
    for name, rec in now.items():
        old = prev.get(name)
        if not isinstance(rec, dict) or not isinstance(old, dict):
            continue
        record = old.get('list_churn')
        if not isinstance(record, dict) or rec.get('list_churn'):
            continue
        proven = True
        described = False
        for lst in ('scorers', 'assists'):
            change = record.get(lst)
            if not isinstance(change, dict):
                continue
            now_who = {_who(r) for r in (rec.get(lst) or []) if isinstance(r, dict)}
            old_who = {_who(r) for r in (old.get(lst) or []) if isinstance(r, dict)}
            out_names = {(e.get('name') or '').strip() for e in (change.get('out') or []) if isinstance(e, dict)}
            in_names = {(e.get('name') or '').strip() for e in (change.get('in') or []) if isinstance(e, dict)}
            out_names.discard('')
            in_names.discard('')
            if not out_names and not in_names:
                proven = False
                break
            described = True
            # the change it describes is in the published list: the names that left are gone, the names that
            # arrived are there; and the list carries the same members as the file being replaced, so it stopped
            if out_names & now_who or (in_names - now_who) or old_who != now_who:
                proven = False
                break
        if proven and described:
            saved += nonnull(record)
            said = []
            for lst in ('scorers', 'assists'):
                change = record.get(lst)
                if not isinstance(change, dict):
                    continue
                out_names = [(e.get('name') or '').strip() for e in (change.get('out') or []) if isinstance(e, dict)]
                in_names = [(e.get('name') or '').strip() for e in (change.get('in') or []) if isinstance(e, dict)]
                said.append('%s: %s left, %s arrived' % (lst, ', '.join(n for n in out_names if n) or 'nobody',
                                                         ', '.join(n for n in in_names if n) or 'nobody'))
            lines.append('%s: retired its list_churn record (%d leaf/leaves) - it said %s; the list carries the '
                         'names that arrived and not the names that left, and its members have not changed since'
                         % (name, nonnull(record), '; '.join(said)))
    return saved, lines


def retired_conflict_leaves(doc, on_disk):
    """Leaves of a row_conflicts record the fold has refuted, counted only where the fold proves it.

    Pipeline parent 2026-12-11 (main): a row_conflicts record says a spelling carries rows the published entry does
    not - "2 rows only in this spelling, 14 shared" - and leaves a person to settle it. When that spelling folds
    into the key that carries its rows, the fold's own evidence refutes the claim: every row the spelling carried is
    on that key, and every field the folded row carried is on that key's row. Then the record has finished its job
    and its leaves leaving the file are not a loss. Nothing the fold cannot show is retired, so a conflict that is
    still real stays counted, and every retirement prints what it retired and the evidence that refuted it.
    """
    prev = on_disk.get('row_conflicts') or []
    now = doc.get('row_conflicts') or []
    if not prev:
        return 0, []
    kept = {json.dumps(r, sort_keys=True, ensure_ascii=False) for r in now if isinstance(r, dict)}
    comps = doc.get('competitions') or {}
    before_comps = on_disk.get('competitions') or {}
    saved = 0
    lines = []
    for rec in prev:
        if not isinstance(rec, dict):
            continue
        if json.dumps(rec, sort_keys=True, ensure_ascii=False) in kept:
            continue
        name, spelling = rec.get('competition'), rec.get('spelling')
        crec = comps.get(name) or {}
        merged = (crec.get('merged_entries') or {}).get(spelling) or {}
        fold = merged.get('folded') if isinstance(merged, dict) else None
        target = (fold or {}).get('identical_to') if isinstance(fold, dict) else None
        target_rec = comps.get(target) if isinstance(target, str) else None
        if target_rec is None and isinstance(target, str):
            target_rec = (crec.get('merged_entries') or {}).get(target)
        old_rec = ((before_comps.get(name) or {}).get('merged_entries') or {}).get(spelling)
        rows = _folded_rows(old_rec) if isinstance(old_rec, dict) else []
        if not isinstance(target_rec, dict) or not rows:
            continue
        carried = {}
        for label, fields in _folded_rows(target_rec):
            carried.setdefault(label, set()).update(fields)
        if any(l not in carried or (fields - carried[l]) for l, fields in rows):
            continue
        saved += nonnull(rec)
        lines.append('%s: retired its row_conflicts record for %s (%d leaf/leaves) - it said %s row(s) existed '
                     'only under that spelling; the fold shows all %d row(s) on %s with every field they carried'
                     % (name, spelling, nonnull(rec), rec.get('rows_only_in_this_spelling'), len(rows), target))
    return saved, lines


def record_list_churn(doc, on_disk):
    """A list that kept its length but changed members says who came in and who went out.

    A player entering or leaving a top twenty is the source's own change and is not a loss, but it is also not
    nothing: a reader comparing two builds should see it named instead of working it out from the sizes. A member is
    the player, not the row - the row's read_at moves on every build, and a full-row comparison named 36 lists as
    changed when one had.
    """
    prev = on_disk.get('competitions') or {}
    changed = 0
    for name, rec in (doc.get('competitions') or {}).items():
        old = prev.get(name)
        if not isinstance(rec, dict) or not isinstance(old, dict):
            continue
        churn = {}
        for lst in ('scorers', 'assists'):
            now_rows = rec.get(lst) or []
            old_rows = old.get(lst) or []
            if not old_rows or len(now_rows) != len(old_rows):
                continue
            now_who = set(_who(r) for r in now_rows)
            old_who = set(_who(r) for r in old_rows)
            if now_who == old_who:
                continue

            def named(rows, keep_out):
                out = []
                for r in rows:
                    if _who(r) in keep_out:
                        continue
                    out.append({'name': r.get('player_ar') or r.get('player_en'), 'rank': r.get('rank'),
                                'team': r.get('team_ar') or r.get('team')})
                return out[:12]

            churn[lst] = {'rows': len(now_rows), 'in': named(now_rows, old_who),
                          'out': named(old_rows, now_who)}
        if churn:
            rec['list_churn'] = dict(churn, at=stamp())
            changed += 1
    return changed


HOLD_READS = 3


def _tables_of_record(rec):
    """2026-12-11 (parent): this was a second `_tables_of`, defined 2,700 lines after the first, so it silently
    replaced it at import and every call to the two-argument one raised TypeError - the tables build refused
    every file for hours while the run said only "refused at least one file". Two functions, two names.
    """
    """Every table list a competition record publishes: its own, then each merged spelling's copy.

    The same row is published under the competition and under every spelling merged into it, so a leaf that leaves
    one of them leaves all four and `declared_drops` names each path separately. A hold that only repaired `tables`
    would leave three undeclared paths behind and the file would still be refused.
    """
    out = []
    if isinstance(rec, dict):
        out.append(rec.get('tables') or [])
        for entry in (rec.get('merged_entries') or {}).values():
            if isinstance(entry, dict):
                out.append(entry.get('tables') or [])
    return out


def _keep_the_longer_held_value(row, prior, was):
    """The held copy may not shrink just because the row it was taken from did.

    2026-12-19 (parent 03:26): `competition_standings.json` was refused on every run for 150 minutes over ten leaves
    under one entry - الدوري الليبي / المجموعة ب / التحدي / form_held/value/#4. The held copy carried five results and
    the row it was rebuilt from carried four, so the record of the longer window was replaced by the shorter one and
    `declared_drops` saw a loss. The published file kept its old stamp while the standings screen sat two and a half
    hours old.

    The rule the parent set: a row whose source prints a shorter list keeps the longer published value and says so;
    a row the source does not print at all is an absence and still stops the file. `form_shortened_from_source`
    carries both lists and both lengths, so the hold is a fact a reader can check, not a silent repair.
    """
    held_before = prior.get('value') if isinstance(prior.get('value'), list) else None
    keep = list(held_before) if held_before and len(held_before) > len(was or []) else list(was or [])
    if held_before and len(held_before) > len(was or []):
        row['form_shortened_from_source'] = {
            'published': list(held_before), 'from_source': list(was or []),
            'lengths': [len(held_before), len(was or [])], 'at': row.get('read_at'),
            'note': ('the source printed a shorter list than the one already published; the longer value is kept and '
                     'this field says both, so the difference is a recorded fact and not a missing leaf')}
    return keep


def hold_shorter_forms(doc, on_disk):
    """Keep the longer published `form` when a read comes back shorter, and say that it was held.

    Owner 2026-12-11 (parent): a rolling window may not shrink in a single read. `form` is a last-N list, so its
    length is a property of how many matches the source returned, not of what happened on the pitch - two chips
    becoming one is not the oldest entry dropping off a rolling window, it is the source returning less than it did
    last time, which is a partial read far more often than it is news. The published value is written back and the
    row records that it held, with the read time it came from and how many consecutive reads have come back short.
    After three consecutive shorter reads the new value is accepted and the hold is cleared, because by then it is
    the source's new truth and not a bad afternoon.

    The refusal machinery is untouched: because the leaf is restored before `declared_drops.check` runs, nothing is
    missing, the file publishes, and `refusals` stops climbing on a file whose only change was one team's form chips.
    `form` is the only rolling-window field in this file (measured 2026-12-11: 908 rows carry it, and no other
    row-level list exists), so the general case - any shorter leaf holds instead of refusing - is a separate change.
    """
    if not isinstance(on_disk, dict):
        return 0
    old_comps = on_disk.get('competitions') or {}
    held = 0
    for name, rec in (doc.get('competitions') or {}).items():
        old = old_comps.get(name)
        if not isinstance(rec, dict) or not isinstance(old, dict):
            continue
        for new_tables, old_tables in zip(_tables_of_record(rec), _tables_of_record(old)):
            by_name = {t.get('name_ar'): t for t in old_tables if isinstance(t, dict)}
            for table in new_tables:
                if not isinstance(table, dict):
                    continue
                prev_table = by_name.get(table.get('name_ar'))
                if not isinstance(prev_table, dict):
                    continue
                prev_rows = {r.get('name_ar'): r for r in (prev_table.get('rows') or []) if isinstance(r, dict)}
                for row in (table.get('rows') or []):
                    if not isinstance(row, dict):
                        continue
                    before = prev_rows.get(row.get('name_ar'))
                    if not isinstance(before, dict):
                        continue
                    now, was = row.get('form'), before.get('form')
                    if not isinstance(was, list) or not was:
                        continue
                    prior = before.get('form_held') if isinstance(before.get('form_held'), dict) else {}
                    as_of = prior.get('as_of') or prior.get('since') or before.get('read_at')
                    if not isinstance(now, list) or not now:
                        # The standings row was read, but its form was not. A missing
                        # form is not a shorter window confirmed by the provider.
                        row['form'] = list(was)
                        if before.get('form_source') is not None:
                            row['form_source'] = before['form_source']
                        else:
                            row.pop('form_source', None)
                        row['form_held'] = {
                            'value': _keep_the_longer_held_value(row, prior, was), 'reads': 0, 'as_of': as_of,
                            'since': prior.get('since') or row.get('read_at'), 'at': row.get('read_at'),
                            'reason': 'source_form_absent',
                        }
                        held += 1
                        continue
                    if len(now) >= len(was):
                        # The window came back to its length: whatever was held is no longer being held. The block
                        # stays on the row with `released: true` rather than being removed - 2026-12-19, the same
                        # refusal: dropping it removed ten leaves (`form_held` and its five values) that the
                        # published file carried, so `declared_drops` refused the file and the standings screen sat
                        # 150 minutes old. A record that says the hold ended is worth more than a hole where it was.
                        if isinstance(prior, dict) and prior:
                            released = dict(prior)
                            released['released'] = True
                            released['released_at'] = row.get('read_at')
                            released['why'] = ('the source came back to the published length, so nothing is held; '
                                               'the block stays so the record of the hold is not lost')
                            row['form_held'] = released
                        else:
                            row.pop('form_held', None)
                        continue
                    reads = int(prior.get('reads') or 0) + 1
                    if reads >= HOLD_READS:
                        row['form_short_accepted'] = {
                            'value': list(now), 'reads': reads, 'at': row.get('read_at'),
                            'note': ('the source has returned this shorter form on %d consecutive reads, so it is '
                                     'published as the source states it; the longer value it replaced is in '
                                     'form_held_before' % reads)}
                        row['form_held_before'] = list(was)
                        row.pop('form_held', None)
                        continue
                    row['form'] = list(was)
                    if before.get('form_source') is not None:
                        row['form_source'] = before['form_source']
                    else:
                        row.pop('form_source', None)
                    row['form_held'] = {
                        'value': _keep_the_longer_held_value(row, prior, was), 'reads': reads, 'as_of': as_of,
                        'since': prior.get('since') or row.get('read_at') or before.get('read_at'),
                        'at': row.get('read_at'),
                        'note': ('this read came back shorter than the published form; the published value is kept '
                                 'and a third consecutive shorter read publishes the source as it states it')}
                    held += 1
    return held


def standings_form_losses(on_disk, doc, approved):
    """Count identifiable standings rows with a form and require a declaration for vanished forms."""
    def forms(d):
        paths = {}
        for path in declared_drops.leaves(d):
            if path.startswith('competitions/') and '/tables/' in path and '/rows/' in path and '/form/' in path:
                owner = path.rsplit('/form/', 1)[0]
                paths.setdefault(owner, []).append(path)
        return paths

    before, after = forms(on_disk), forms(doc)
    declared = {entry['path'].strip() for entry in approved}
    missing = sorted(path for key in before.keys() - after.keys() for path in before[key] if path not in declared)
    return len(before), len(after), missing


def propose_standings_removals(path, on_disk, undeclared):
    """Print exact proposed removals for review without creating a manifest or authorizing a removal."""
    values = declared_drops.leaves(on_disk)
    for leaf in sorted(set(undeclared)):
        if '/form/' in leaf or leaf.endswith('/form_source'):
            reason = 'not carried by this build; absence does not prove removal from the source'
        elif '/goals_unbalanced/' in leaf or '/points_unexplained' in leaf:
            reason = 'derived diagnostic not emitted; verify the source arithmetic before approving'
        else:
            reason = 'not carried by this build; removal reason not yet verified'
        print('PROPOSED removed: %s %s value=%s reason=%s' %
              (os.path.basename(path), leaf, json.dumps(values.get(leaf), ensure_ascii=False), reason))


def shorter_lists(on_disk, doc):
    """The entries whose list got shorter, by key, with both lengths.

    Parent 2026-12-14: the refusal said `22 -> 14` and named nothing, so nobody reading the log could tell which
    competition lost its members. A guard that reports a number without a place stops a build and blocks the
    question it exists to ask.
    """
    out = []
    if not isinstance(on_disk, dict) or not isinstance(doc, dict):
        return out
    before = on_disk.get('competitions') or {}
    after = doc.get('competitions') or {}
    for key, old in before.items():
        new = after.get(key)
        if not isinstance(old, dict) or not isinstance(new, dict):
            continue
        for field in ('scorers', 'assists', 'tables', 'rows'):
            a = old.get(field)
            b = new.get(field)
            if isinstance(a, list) and isinstance(b, list) and len(b) < len(a):
                out.append((key, field, len(a), len(b)))
    return sorted(out)


def leaves_lost_by_entry(on_disk, doc):
    """Every leaf the published file carries and this document does not, with the entry that owned it.

    Parent 2026-12-14: the refusal printed `22 -> 14` for the whole file and named nothing, and a count without a
    place cannot be acted on. This answers both questions in one line: which leaf, and under which competition.
    """
    out = []

    def _paths(o, prefix='', top=True):
        found = set()
        if isinstance(o, dict):
            for k, v in o.items():
                if top and k == 'write_attempt':
                    continue
                found |= _paths(v, prefix + '/' + str(k), False)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                found |= _paths(v, prefix + '/%d' % i, False)
        elif o is not None:
            found.add(prefix)
        return found

    try:
        gone = ((_paths(on_disk) - diagnostic_paths(on_disk, on_disk))
                - (_paths(doc) - diagnostic_paths(doc, on_disk)))
    except (TypeError, AttributeError):
        return out
    for path in sorted(gone):
        parts = [x for x in str(path).split('/') if x]
        entry = parts[1] if len(parts) > 1 and parts[0] == 'competitions' else (parts[0] if parts else '')
        out.append((entry, str(path)))
    return out


def write(path, doc, guard=True):
    # 2026-12-13 (parent): every file this script publishes is read by the app, and the app measures its age by
    # generated_utc. The stamp is written here, once, for every output rather than beside each json.dump.
    feed_stamp.stamp_generated(doc)
    on_disk = None
    diag_lost = []                  # guard=False (a test seeding a file) has no on-disk copy to lose a leaf from
    if guard and os.path.exists(path):
        on_disk = json.load(open(path, encoding='utf-8'))
        # 2026-12-13 (parent): the stamp is a leaf like any other, so it has to be on both sides of the comparison or
        # on neither. Stamping only the new document made every build one leaf bigger than the file it replaced, and
        # one lost crest or one emptied stat cell stopped being a loss: the guard returned True on documents it used
        # to refuse (test_a_team_that_loses_its_crest_is_refused, test_a_lost_stat_cell_is_still_refused). A file
        # written before the stamp existed carries none, so it gets the same stamp here and the two sides line up.
        feed_stamp.stamp_generated(on_disk)
        # 2026-12-13 (parent): the stamp is a leaf like any other, so it has to be on both sides of the comparison or
        # on neither. Stamping only the new document made every build one leaf bigger than the file it replaced, and
        # one lost crest or one emptied stat cell stopped being a loss: the guard returned True on documents it used
        # to refuse (test_a_team_that_loses_its_crest_is_refused, test_a_lost_stat_cell_is_still_refused). A file
        # written before the stamp existed carries none, so it gets the same stamp here and the two sides line up.
        feed_stamp.stamp_generated(on_disk)
        renamed = record_renames(doc, on_disk)
        if renamed:
            print('%s: %d key(s) renamed, and the entry that carries their rows says so'
                  % (os.path.basename(path), renamed))
    _groups = publish_group_tables(doc)
    if _groups['competitions']:
        print('%s: %d groups competition(s) published as %d group table(s), %d row(s)%s'
              % (os.path.basename(path), _groups['competitions'], _groups['groups'], _groups['rows'],
                 (', %d with a missing group named' % _groups['with_missing_group'])
                 if _groups['with_missing_group'] else ''))
    _cleared = clear_publish_claims(doc)
    if _cleared:
        print('%s: %d unpublished record(s) no longer claim a published row count'
              % (os.path.basename(path), _cleared))
    _stamped = stamp_row_reads(doc)
    if _stamped:
        print('%s: %d row(s) carry the time their source was read'
              % (os.path.basename(path), _stamped))
    _held = hold_shorter_forms(doc, on_disk)
    if _held:
        print('%s: %d form(s) held at their published length this read - a shorter rolling window is read as a '
              'short read until a third consecutive one accepts it' % (os.path.basename(path), _held))
    _stated = apply_empty_state_ar(doc)
    if _stated:
        print('%s: %d empty competition(s) carry a state and an Arabic reason'
              % (os.path.basename(path), _stated))
    after = nonnull(doc)
    # A declared drop is checked per leaf, before the totals, because the totals cannot tell a correction from a
    # loss: a build may shrink only by the leaves its manifest names, for a reason already in data/drop_rules.json,
    # and a leaf that disappears with nothing naming it is refused however the arithmetic comes out.
    _drops = declared_drops.check(path, on_disk, doc) if on_disk is not None else None
    _churn = churn_leaves(doc, on_disk) if on_disk is not None else (0, 0, set())
    if _drops is not None:
        _drops['undeclared'] = data_leaves_only(_drops.get('undeclared'), _churn[2], on_disk)
        for line in declared_drops.describe(_drops):
            print(line)
    # Owner 2026-12-18 (parent 15:46 EET): a record the published file has never carried has no counterpart to be
    # compared against - which is what a file written before the record existed looks like - and that is `unknown`,
    # named here rather than left to be inferred from a missing line.
    _no_basis = bool(doc.get('row_conflicts')) and on_disk is not None and not (on_disk or {}).get('row_conflicts')
    if _no_basis:
        print('%s: row_conflicts is new to this file - no prior snapshot, so the record is not compared '
              '(no_prior_snapshot: unknown, not a loss)' % os.path.basename(path))
    write_attempt(doc, after, False, drops=_drops, path=path,
                  why='no_prior_snapshot' if _no_basis else None)
    if on_disk is not None:
        raw_before = nonnull(on_disk)
        on_disk_raw = on_disk          # the file as it stands, before the folds are resolved into it: the conflict
                                       # records are about what that file carried, so they are read from this copy
        on_disk, fold_problems, folds = resolve_folds(doc, on_disk)
        if fold_problems:
            for line in fold_problems:
                print('  %s' % line)
            print('REFUSING to write %s: a fold record does not match what it folded' % path)
            record_refusal(path, doc, raw_before, after)
            return False
        before = nonnull(on_disk)
        # 2026-12-13: the totals above are recorded, but the refusal is decided on the table rows alone. The
        # cross-check leaves are counted and reported by note_diagnostic_loss below; counting them here refused a
        # build whose standings rows were all present because its verification record came back thinner.
        diag_before = diagnostic_paths(on_disk, on_disk)
        diag_after = diagnostic_paths(doc, on_disk)
        data_before = before - len(diag_before)
        data_after = after - len(diag_after)
        diag_lost = sorted(diag_before - diag_after)
        if folds:
            print('%s: %d folded key(s) resolved into the key that carries their rows before the guard counted '
                  '(%d -> %d leaves)' % (os.path.basename(path), folds, raw_before, before))
        # 2026-12-11 (parent): the manifest's own integrity is refused here, on its own terms - a declaration with no
        # path, a rule that is not on main, a value that does not match the file, a declared leaf that is still
        # present. The leaves it does NOT name are not refused here: the allowances below run first, because they are
        # what tells a correction from a loss. Measured on the row that gains its Arabic name: it drops
        # name_ar_missing, no_source_ar and player_en, three flags that existed because the name was missing, and
        # refusing on those turned a correction into a freeze. A leaf that is still gone once the allowances have
        # spoken is refused below, by name.
        if _drops['malformed'] or _drops['unknown_rule'] or _drops['mismatched'] or _drops['unfired']:
            print('REFUSING to write %s: %s' % (os.path.basename(path), _drops['reason']))
            record_refusal(path, doc, before, after, drops=_drops)
            return False
        accounted = []
        if os.path.basename(path) == 'competition_standings.json':
            # Parent 2026-12-18 (11:00 EET): a renamed team and a resolved diagnostic are not losses, and both are
            # declared from the source read itself rather than written by hand. A declaration only counts for a leaf
            # the guard actually named, and it is printed with the value it moved from and the instant it was read.
            generated = renamed_rows(on_disk_raw, doc) + verified_corrections(on_disk_raw, doc)
            wanted = [leaf['path'] for rec in generated if rec['kind'] == 'renamed' for leaf in rec['leaves']]
            wanted += [rec['path'] for rec in generated if rec['kind'] == 'corrected']
            accounted = [leaf for leaf in wanted if leaf in _drops['undeclared']]
            for rec in generated:
                print('declared: ' + json.dumps(rec, ensure_ascii=False, sort_keys=True))
                if rec.get('unaccounted'):
                    print('renamed but not fully accounted: %s %s -> %s id=%s, %d leaf/leaves: %s'
                          % (rec.get('competition'), rec.get('old_name'), rec.get('new_name'),
                             rec.get('source_competitor_id'), len(rec['unaccounted']),
                             '; '.join('%s %s -> %s' % (leaf['path'].rsplit('/', 1)[-1],
                                                        json.dumps(leaf['old_value'], ensure_ascii=False)[:40],
                                                        json.dumps(leaf['new_value'], ensure_ascii=False)[:40])
                                       for leaf in rec['unaccounted'][:5])))
            keep = set(accounted)
            _drops['undeclared'] = [leaf for leaf in _drops['undeclared'] if leaf not in keep]
            form_before, form_after, missing_forms = standings_form_losses(on_disk, doc, _drops['entries'])
            missing_forms = [leaf for leaf in missing_forms if leaf not in keep]
            print('standings rows with form: %d -> %d; undeclared vanished form leaves: %d' %
                  (form_before, form_after, len(missing_forms)))
            propose_standings_removals(path, on_disk_raw, set(_drops['undeclared']) | set(missing_forms))
            if missing_forms:
                print('REFUSING to write competition_standings.json: standings rows lost their form without a declaration')
                record_refusal(path, doc, before, after, drops=_drops, keep_refused=True)
                return False
        print('%s non-null %d -> %d (%+d); table rows %d -> %d (%+d), cross-check %d -> %d'
              % (os.path.basename(path), before, after, after - before,
                 data_before, data_after, data_after - data_before, len(diag_before), len(diag_after)))
        # a shorter list or a row that lost its Arabic name is a loss; a list that only changed members is churn
        # Pipeline parent 2026-12-11: churn is measured BEFORE the refusal decision, not in the branch that runs
        # once nothing was lost. It used to run only in the else, so a list that kept its length while three named
        # players left and three unnamed ones arrived reported a lost Arabic name, refused, and the churn exception
        # written for exactly that case - its docstring says counting it as thinning is what froze this file - never
        # executed once. It was refusing a build 348 values larger than the file it would not replace. Same shape as
        # a branch that returns before the check that would have caught it.
        churn_leaves_allowed, churn_lists, churn_pairs = _churn
        churn_records_retired, churn_lines = retired_churn_leaves(doc, on_disk)
        conflicts_retired, conflict_lines = retired_conflict_leaves(doc, on_disk_raw)
        lost = lost_rows(on_disk, doc, churn_pairs)
        if lost:
            # 2026-12-18 (parent 10:27 Cairo): `conflicts_retired` was computed above and counted in the branch
            # BELOW - and left out here. So a build that lost rows AND retired a row_conflicts record declared
            # neither, and the content guard refused it: measured on refresh-competition-tables run 3696,
            # `competition_standings.json lost 6 leaf/leaves, 0 declared, 5 undeclared`, the undeclared ones being
            # `row_conflicts/#0/competition` and `/#0/spelling`. The record's retirement is proved by the fold (see
            # retired_conflict_leaves), and the proof has to reach the count that answers the guard.
            saved = (identical_fold_leaves(doc, on_disk) + identical_merge_leaves(doc, on_disk)
                     + conflicts_retired + _drops['declared_leaves'])
            if saved and data_after + saved >= data_before:
                print('%s: %d leaf/leaves lighter (%d -> %d), and %d of those belong to rows that are byte-identical '
                      'to a row the surviving entry still carries, so this is not a thinning'
                      % (os.path.basename(path), before - after, before, after, min(saved, before - after)))
            else:
                for line in lost[:20]:
                    print('  %s' % line)
                name_undeclared(_drops)
                record_refusal(path, doc, before, after, drops=_drops, keep_refused=True)
                return False
        else:
            for line in churn_lines + conflict_lines:
                print('%s: %s' % (os.path.basename(path), line))
            if (data_after < data_before
                    and data_after + churn_leaves_allowed + churn_records_retired + conflicts_retired
                    + identical_fold_leaves(doc, on_disk) + identical_merge_leaves(doc, on_disk)
                    + _drops['declared_leaves']
                    + (len(accounted) if not _drops['undeclared'] else 0) < data_before):
                print('  a list lost more than the rows that left it carried: %d -> %d, %d accounted by churn, '
                      '%d by a retired churn record, %d by a retired conflict record'
                      % (data_before, data_after, churn_leaves_allowed, churn_records_retired,
                         conflicts_retired))
                _short = shorter_lists(on_disk, doc)
                if _short:
                    for _key, _field, _a, _b in _short[:20]:
                        print('  SHORTER %s: %s %d -> %d (-%d)' % (_key, _field, _a, _b, _a - _b))
                else:
                    print('  SHORTER: no entry list shrank - the loss is inside an entry, not in a list length')
                _gone = leaves_lost_by_entry(on_disk, doc)
                _entries = sorted({e for e, _p in _gone})
                print('  LOST %d leaf/leaves under %d entry/entries' % (len(_gone), len(_entries)))
                for _entry, _path in _gone[:40]:
                    print('  LOST %s: %s' % (_entry, _path))
                name_undeclared(_drops)
                record_refusal(path, doc, before, after, drops=_drops, keep_refused=True)
                return False
            if churn_lists:
                named = record_list_churn(doc, on_disk)
                print('%s: %d list(s) kept their length and changed members (%d leaf/leaves accounted for); '
                      'named in list_churn' % (os.path.basename(path), churn_lists, churn_leaves_allowed))
    if diag_lost:
        note_diagnostic_loss(path, diag_lost, doc)
    elif on_disk is not None:
        clear_diagnostic_loss(path)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=False)
    os.replace(tmp, path)
    if _drops is not None and _drops.get('entries'):
        declared_drops.consume(path, _drops, declared_drops.commit_sha())
    print('written', path)
    return True


def _slug(name):
    """A name as 365 writes it in nameForURL: lower case, accents dropped, everything else joined by hyphens."""
    import unicodedata
    s = unicodedata.normalize('NFKD', str(name or ''))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", '-', s).strip('-')
    return s


def fill_missing_photos(doc, fetcher=None):
    """Give a row the photo 365 already has for that athlete, without inventing one.

    Three competitions reach the file through a carrier whose rows carry no athlete
    id, so `photo` was built as null for all 60 of their rows while 365 was sending id and imageVersion for every
    named athlete in the same competition - the English Championship's ويل لانكشير is athlete 177214, imageVersion 11,
    and the derived URL answers HTTP 200. A null photo is only honest when the source has none, so this reads the
    competition's own athlete tables and fills the photo of a row whose athlete it can identify.

    Identification is the narrow rule: the athlete's name and the row's club both match, or the name matches and
    appears exactly once in the competition. Anything else is left null - a wrong face under a player's name is worse
    than an empty place. No id is written onto the row: the URL is the only thing added, and `photo_source` says
    where it came from.
    """
    fetch = fetcher or stats_365
    filled = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        rows = [r for key in ('scorers', 'assists') for r in (rec.get(key) or [])]
        need = [r for r in rows if isinstance(r, dict) and not r.get('photo')]
        if not need:
            continue
        cid = rec.get('competition_id')
        if cid in (None, '', 'None'):
            # these three carry the id only as canonical_id (c365:1 on the English Championship): the entry reached
            # the file through a carrier that never set competition_id, which is the same reason its rows carry no
            # athlete id. The canonical id is a verified 365 id, so it is enough to ask 365 for the athlete tables.
            canon = str(rec.get('canonical_id') or '')
            cid = canon.split(':', 1)[1] if canon.startswith('c365:') and canon[5:].isdigit() else None
        if cid in (None, '', 'None'):
            continue
        try:
            tables, comps, _url = fetch(cid)
        except Exception:                           # noqa: BLE001  (a failed fetch fills nothing, never guesses)
            continue
        by_pair, by_name = {}, {}
        for t in tables:
            for row in (t.get('rows') or []):
                ent = row.get('entity') or {}
                aid, iv = ent.get('id'), ent.get('imageVersion')
                if not ent.get('name') or not aid or not iv:
                    continue
                club = comps.get(ent.get('competitorId'))
                # the carrier's spelling and 365's spelling of the same player can differ, so both of 365's names
                # are offered: the full Arabic name and the short one the row may have been built from.
                for nm in (ent.get('name'), ent.get('shortName')):
                    if not nm:
                        continue
                    by_pair[(nm, club)] = aid
                    by_name.setdefault(nm, []).append(aid)
                # 365 also sends nameForURL, a Latin slug of the same athlete (will-lankshear). The carrier often
                # carries the player's Latin name while 365's name is Arabic, so the slug is the bridge between the
                # two spellings and the only Latin key that is still the source's own.
                slug = ent.get('nameForURL')
                if slug:
                    by_pair[('slug:' + str(slug).lower(), club)] = aid
                    by_name.setdefault('slug:' + str(slug).lower(), []).append(aid)
        for r in need:
            aid = (by_pair.get((r.get('player_ar'), r.get('team_ar')))
                   or by_pair.get((r.get('player_en'), r.get('team_ar')))
                   or by_pair.get(('slug:' + _slug(r.get('player_en') or ''), r.get('team_ar'))))
            if not aid:
                for nm in (r.get('player_ar'), r.get('player_en'), 'slug:' + _slug(r.get('player_en') or '')):
                    got = by_name.get(nm) or []
                    if nm and len(set(got)) == 1:
                        aid = got[0]
                        break
            if not aid:
                continue
            r['photo'] = ATHLETE_365 % aid
            r['photo_source'] = '365scores athlete id, matched on name and club in the same cycle'
            filled += 1
        if filled:
            rec['photos_filled'] = sum(1 for r in rows if r.get('photo_source'))
    if filled:
        print('photos: %d row(s) given the photo 365 already carries for that athlete' % filled)
    mark_photo_absent(doc)
    return filled


def mark_photo_absent(doc):
    """Every scorer entry with no photo says why it has none.

    Parent 2026-12-13: 28 entries published with `photo: null` and nothing on the row to say whether the source has
    no picture, the lookup was never made, or the name could not be matched - so a reader cannot tell an absence the
    source owes us from one we owe. The field is written on the entry itself, and it is a word, not a guess:
    `not_in_source` when the competition's athlete tables were read this cycle and did not name the player,
    `name_not_matched` when they were read and the player is there under a name this build could not join.
    """
    absent = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        looked = bool(rec.get('photos_filled') is not None or rec.get('competition_id')
                      or str(rec.get('canonical_id') or '').startswith('c365:'))
        for key in ('scorers', 'assists'):
            for r in (rec.get(key) or []):
                if not isinstance(r, dict) or r.get('photo'):
                    if isinstance(r, dict):
                        r.pop('photo_absent', None)
                    continue
                r['photo_absent'] = ('not_in_source' if looked else 'not_looked_up')
                absent += 1
    if absent:
        print('photos: %d scorer entr(ies) carry no photo and now say why' % absent)
    doc['photos_absent'] = absent
    return absent


YS_PLAYER_PAGE = 'https://www.ysscores.com/ar/player/%s/x'
YS_PLAYER_IMG = 'imgs.ysscores.com/player/'
YS_PHOTO_CACHE = os.path.join(ROOT, 'data', 'ys_player_photos.json')
YS_PHOTO_MISS_RETRY_S = 7 * 24 * 3600


def ys_player_photo(pid, page=None):
    """The photo ysscores carries for one athlete id, or None when it carries none.

    The athlete page prints its own picture as og:image, keyed by the id in the url. Measured 2026-12-12 on seven ids
    across the three competitions that reach this file through ysscores: every page's og:image answered HTTP 200
    (23,190 to 620,432 bytes) and its <title> named the same player the row names. A placeholder is not a photo, so
    `no_player` is refused exactly as `photo_or_none` refuses it.
    """
    pid = str(pid or '').strip()
    if not pid.isdigit():
        return None
    if page is None:
        try:
            req = urllib.request.Request(quote_url(YS_PLAYER_PAGE % pid),
                                         headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
            with urllib.request.urlopen(req, timeout=30) as r:
                page = r.read().decode('utf-8', 'replace')
        except Exception:                       # noqa: BLE001  a page that does not answer fills nothing
            return None
    m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', page or '')
    url = (m.group(1).strip() if m else '')
    if YS_PLAYER_IMG not in url:
        return None
    return photo_or_none(url)


def load_ys_photo_cache():
    try:
        d = json.load(open(YS_PHOTO_CACHE, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def save_ys_photo_cache(cache):
    try:
        os.makedirs(os.path.dirname(YS_PHOTO_CACHE), exist_ok=True)
        tmp = YS_PHOTO_CACHE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False, sort_keys=True, indent=1)
        os.replace(tmp, YS_PHOTO_CACHE)
    except (IOError, OSError):
        pass


def fill_photos_from_ys(doc, fetcher=None, cache=None, now=None):
    """Give a row the photo its own source carries, for the athlete id the row came from.

    Three competitions reach this file through ysscores and carry no 365 athlete id - كأس ألمانيا, كأس العالم تحت
    17 سنة and دوري البطولة الإنجليزي - so `fill_missing_photos` has nothing to look up on 365: measured
    2026-12-12, stats_365(28) answers no athlete table at all and the other two answer tables whose names are spelled
    differently from the carrier's, so a name-and-club match fills none of their 47 published rows while every one of
    those rows carries the ysscores id it arrived with. That id's page answers with the player's own photo, so the
    photo is read from the id rather than guessed from a name.

    Nothing is invented: a row with no ysscores id, a page that does not answer, a placeholder, or an id that is not a
    number leaves `photo` exactly as it was. A miss is remembered for a week so a player the source has no picture of
    does not cost a request every cycle, and the cache lives beside the other build state in data/.
    """
    fetch = fetcher or ys_player_photo
    cache = load_ys_photo_cache() if cache is None else cache
    stamp = int(now if now is not None else time.time())
    filled = 0
    touched = False
    for _name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        for key in ('scorers', 'assists'):
            for r in (rec.get(key) or []):
                if not isinstance(r, dict) or r.get('photo'):
                    continue
                pid = str(r.get('ys_player_id') or '').strip()
                if not pid.isdigit():
                    continue
                hit = cache.get(pid)
                if isinstance(hit, dict) and hit.get('photo'):
                    url = photo_or_none(hit['photo'])
                    if url:
                        r['photo'] = url
                        r['photo_source'] = 'ysscores athlete page, the id the row arrived with'
                        filled += 1
                    continue
                if isinstance(hit, dict) and hit.get('miss_at'):
                    if stamp - int(hit['miss_at']) < YS_PHOTO_MISS_RETRY_S:
                        continue
                try:
                    url = photo_or_none(fetch(pid))
                except Exception:               # noqa: BLE001
                    url = None
                touched = True
                if url:
                    r['photo'] = url
                    r['photo_source'] = 'ysscores athlete page, the id the row arrived with'
                    cache[pid] = {'photo': url, 'read_at': stamp}
                    filled += 1
                else:
                    cache[pid] = {'miss_at': stamp}
        if filled and 'scorers' in rec:
            rec['photos_filled'] = sum(1 for x in (rec.get('scorers') or [])
                                       if isinstance(x, dict) and x.get('photo_source'))
    if cache is not None and touched:
        save_ys_photo_cache(cache)
    if filled:
        print('photos: %d row(s) given the photo ysscores carries for the id they arrived with' % filled)
    return filled


def fix_unattributed_source(doc, fetcher=None):
    """A row that names a source must come from a URL of that source that names the competition.

    كأس ألمانيا publishes 20 rows labelled `source: 365scores` while the record's own
    365 url ends at `competitions=` with nothing after it, and 365 answers no athlete table for the id we hold (28).
    The rows therefore did not come from a 365 competition read at all. A row that names a source it did not come
    from is worse than a row that says it does not know: every reader downstream builds on the attribution. So the
    label becomes `unknown` with the reason, and the entry records that its competition id contradicts its rows.
    Nothing is re-attributed and no id is guessed - the honest answer here is that the provenance is broken.
    """
    changed = 0
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        broken = []
        for src in (rec.get('sources') or []):
            if not isinstance(src, dict):
                continue
            if '365scores' not in str(src.get('name') or ''):
                continue
            url = str(src.get('url') or '')
            if 'competitions=' in url and not url.split('competitions=', 1)[1].split('&')[0].strip():
                broken.append(url)
        if not broken:
            continue
        # The empty url alone is not proof: the English Championship and the U17 World Cup carry the same empty url
        # and their rows are demonstrably 365's - every athlete the photo pass filled came out of 365's own athlete
        # table for the id we hold. Attribution is broken only when the id we hold answers no athlete table at all,
        # which is the case for the German Cup (28). Checked, never assumed.
        cid = rec.get('competition_id')
        if cid in (None, '', 'None'):
            canon = str(rec.get('canonical_id') or '')
            cid = canon.split(':', 1)[1] if canon.startswith('c365:') and canon[5:].isdigit() else None
        if cid in (None, '', 'None'):
            continue
        try:
            tables, _comps, _url = (fetcher or stats_365)(cid)
        except Exception:                            # noqa: BLE001  (cannot check, so nothing is relabelled)
            continue
        if any(((t.get('rows') or []) and any((r.get('entity') or {}).get('id') for r in t['rows']))
               for t in tables):
            continue
        note = ('الصف ده مش جاي من قراءة مسابقة على 365: الرابط المسجل بيخلص عند competitions= من غير رقم، '
                # 2026-12-19 (parent): Latin digits everywhere except Qur'anic content - a number the screen
                # prints is 365, not ٣٦٥. The rule is about what a reader sees, and a note is read too.
                
                'والـid اللي عندنا مابيرجّعش جدول لاعبين. المصدر الحقيقي مش معروف.')
        touched = 0
        for key in ('scorers', 'assists'):
            for r in (rec.get(key) or []):
                if not isinstance(r, dict):
                    continue
                if str(r.get('source') or '') == '365scores':
                    r['source'] = 'unknown'
                    r['source_note_ar'] = note
                    touched += 1
        if touched:
            rec['source_attribution'] = {'status': 'broken', 'reason_ar': note, 'rows_relabelled': touched,
                                         'recorded_urls': broken}
            rec['competition_id_conflict'] = {
                'reason_ar': ('الـid اللي عندنا (%s) مابيرجّعش جدول لاعبين على ٣٦٥، فمش هو الـid اللي جابت الصفوف.'
                              % rec.get('canonical_id')),
                'verified': 'stats_365(%s) answers no athlete table' % rec.get('canonical_id')}
            changed += touched
    if changed:
        print('source: %d row(s) relabelled unknown - their 365 url names no competition' % changed)
    return changed


def count_photo_absence(doc):
    """Who has no photo, who has no 365 id, and in which competition - counted from the rows, at write time.

    Owner 2026-12-19 (parent 17:37 EET): the file published `photos_absent: 103` while not one of its 1,369 rows
    lacked a photo. The number was written by `mark_photo_absent` in the 365 pass and then made wrong by
    `fill_photos_from_ys`, which fills photos after it - a counter describing what the writer thought at one moment
    rather than what the document says. The owner's rule: a number without a list is not published. So the count is
    taken here, after every fill, and it carries the rows it counts.

    `player_id_absent_by_competition` is the number behind the owner's question: the rows the ys path feeds carry a
    photo built from `ys_player_id` but no `player_365_id`, so a reader cannot rebuild the 365 link from the row.
    """
    absent, no_pid, by_comp, pid_by_comp = [], [], {}, {}
    for name, rec in (doc.get('competitions') or {}).items():
        if not isinstance(rec, dict):
            continue
        for key in ('scorers', 'assists'):
            for r in (rec.get(key) or []):
                if not isinstance(r, dict):
                    continue
                player = r.get('player_ar') or r.get('player_en') or ''
                if not r.get('photo'):
                    absent.append({'competition': name, 'player': player,
                                   'why': r.get('photo_absent') or 'no_photo_and_no_reason',
                                   'list': key})
                    by_comp[name] = by_comp.get(name, 0) + 1
                if not (r.get('player_id') or r.get('player_365_id')):
                    no_pid.append({'competition': name, 'player': player, 'list': key,
                                   'ys_player_id': r.get('ys_player_id')})
                    pid_by_comp[name] = pid_by_comp.get(name, 0) + 1
    doc['photos_absent'] = absent
    doc['photos_absent_n'] = len(absent)
    doc['photos_absent_by_competition'] = dict(sorted(by_comp.items(), key=lambda kv: (-kv[1], kv[0])))
    doc['player_id_absent_n'] = len(no_pid)
    doc['player_id_absent_by_competition'] = dict(sorted(pid_by_comp.items(), key=lambda kv: (-kv[1], kv[0])))
    print('photos: %d row(s) carry no photo (%d competition(s)); %d row(s) carry no 365 id (%d competition(s))'
          % (len(absent), len(by_comp), len(no_pid), len(pid_by_comp)))
    return len(absent), len(no_pid)


def main():
    write_mode = '--write' in sys.argv
    only = []
    if '--only' in sys.argv:
        only = sys.argv[sys.argv.index('--only') + 1:]
    print('== standings')
    st = build_standings(only)
    print('== scorers')
    sc = build_scorers(only)
    annotate([st], fill_missing=True)
    # the standings decide which spelling is published; the scorers file keeps the same key for the same competition
    pref = survivor_map(st)
    annotate([sc], prefer=pref)
    fill_missing_photos(sc)
    fill_photos_from_ys(sc)
    fix_unattributed_source(sc)
    made, filled = mirror_aliases(sc)
    print('aliases: %d spelling(s) given a competition\'s rows, %d empty entry(ies) filled' % (made, filled))
    fold_level_keys(sc)
    fill_scorers_scope(sc, st)
    mark_conflicts(sc)
    count_photo_absence(sc)
    # Owner 2026-12-19 (parent 17:46 EET): the correction table says the Arabic name on the row is wrong, not what
    # the right one is - and the wrong one came from 365, so reading 365 again returns it. A matched row publishes
    # name_ar: null with the reason and the Latin name the row already carries; an unmatched correction is counted
    # and writes nothing, because there is no row to write on.
    _corr = scorer_name_corrections.load(os.path.join(ROOT, 'data', 'scorer_name_corrections.json'))
    if _corr:
        _cands = []
        for _name, _rec in (sc.get('competitions') or {}).items():
            if not isinstance(_rec, dict):
                continue
            for _key in ('scorers', 'assists'):
                for _r in (_rec.get(_key) or []):
                    if isinstance(_r, dict):
                        _cands.append({'player_id': _r.get('player_id'), 'player_latin': _r.get('player_en'),
                                       'competition': _name, '_row': _r})
        _rep = scorer_name_corrections.apply(
            _corr, _cands, lambda cand, corr: scorer_name_corrections.suppress_the_arabic_name(cand['_row'], corr))
        sc['scorer_name_corrections'] = {'applied': _rep['applied'],
                                         'unmatched:no_row': _rep['unmatched:no_row'],
                                         'unmatched:ambiguous': _rep['unmatched:ambiguous'],
                                         'rows': _rep['rows']}
        print('scorer names: %d row(s) had a wrong Arabic name and now publish the Latin one; %d correction(s) named '
              'no row and wrote nothing; %d ambiguous'
              % (_rep['applied'], _rep['unmatched:no_row'], _rep['unmatched:ambiguous']))
    annotate([sc], prefer=pref)
    # last, so the fold above cannot empty a name the screen searches
    carry_followed(st, ('tables',), 'standings')
    carry_followed(sc, ('scorers', 'assists'), 'scorers')
    # last, because carry_followed and the alias keys add empty competitions after the earlier pass
    apply_empty_state_ar(st)
    apply_empty_state_ar(sc)
    apply_list_keys(st)
    apply_list_keys(sc)
    # last, on the documents that are about to be written: an empty competition with no state is a blank tab with no
    # words, and it is the one shape a screen cannot explain to a viewer.
    for _label, _doc in (('competition_standings.json', st), ('competition_scorers.json', sc)):
        _seen = mark_table_in_source(_doc)
        print('%s: table in source - yes %d / no %d / id unconfirmed %d'
              % (_label, _seen[True], _seen[False], _seen[None]))
    assert_empty_competitions_say_why(st, 'competition_standings.json')
    assert_empty_competitions_say_why(sc, 'competition_scorers.json')
    # The league table is keyed by the source's own competitor id, so the decided spelling in data/team_names.json
    # reaches it only through the crosswalk. A row the crosswalk has no pair for is left exactly as the source
    # printed it and counted here: this pass fixes a spelling, it never decides which club a name is.
    _fixed, _other, _unknown = decide_standings_names(st)
    print('standings names: %d rewritten to the decided spelling, %d hold another name, %d with no crosswalk pair'
          % (_fixed, _other, _unknown))
    ok = True
    if write_mode:
        ok = write(OUT_STANDINGS, st) and ok
        # the scorers entry takes the name the standings entry decided, in the same write: a name written by hand
        # after the build is a snapshot and the next run drops it (parent 2026-12-14). A disagreement fails here.
        import scorers_display_ar as _sda
        _changed, _problems = _sda.apply(sc, st)
        _bad = _sda.disagreements(sc, st)
        print('scorers display_ar: %d written, %d problems, %d disagreements' % (len(_changed), len(_problems), len(_bad)))
        if _problems or _bad:
            for _line in list(_problems) + ['%s: %r / %r' % b for b in _bad]:
                print('SCORERS NAME PROBLEM %s' % _line)
            raise SystemExit(1)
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
