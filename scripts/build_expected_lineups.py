#!/usr/bin/env python3
"""Write expected_lineups.json: the predicted-XI source the lineup shards read.

2026-12-07: the day shards read a predicted XI from expected_lineups.json and nothing in this repo
wrote it, so 20 of 32 fixtures on 2026-12-07 published `unavailable` with nobody to blame. This is that writer.

Sources, in order: match_center.json for the fixtures (the feed's own list, never the index's), the 365scores day
listing for the game id of each fixture, and the 365scores game page for the XI itself.

A fixture the listing cannot resolve, and a game that carries no XI, are both written with their state and their
reason rather than skipped. A reader has to be able to tell "the source has no XI for this match" from "we never
read it", and the gate fails a predicted side with no players, so silence is not an option.

The shape is the one the shards and the gate already read (schema expected-lineups/1): per fixture match_key,
kickoff_utc, competition_ar, home_name_ar, away_name_ar, game_365_id, state, checked_at, source_has_lineups,
reason_ar, home, away; per side team_name_ar, team_id, status, status_label_ar, status_source_ar, formation,
has_field_positions, source, source_url, first_seen_utc, sources_seen, single_source, starters, bench; per player
player_id, name_ar, name_latin, name_ar_source, position, position_ar, shirt_number, photo, x, y.

first_seen_utc is carried from the previous file for a side that was already there, so a predicted XI keeps the
time it was first seen instead of looking new on every build.
"""
import argparse
import collections
import copy
import datetime as dt
import json
import feed_stamp
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import backfill_scores as b365  # noqa: E402  (get_json, pick_game, ALLSCORES, C365, parse helpers)
import fixture_match  # noqa: E402  the shared name reading: this lane adds one tolerance on top of it, below
import formation_pitch  # noqa: E402
import name_script  # noqa: E402  which script a published name is written in
import lineup_carry  # noqa: E402  a resolved match keeps its game id
import listing_ttl  # noqa: E402  how long a day's listing may be reused
import unmapped_coverage  # noqa: E402  why a fixture is unmapped: name, kickoff, or coverage
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import tempfile

GAME = 'https://webws.365scores.com/web/game/?' + b365.C365 + '&gameId=%s'
SCHEMA = 'expected-lineups/1'
POSITION = {1: ('GK', 'حارس مرمى'), 2: ('DF', 'الدفاع'), 3: ('MF', 'الوسط'), 4: ('FW', 'الهجوم')}
PHOTO = 'https://imagecache.365scores.com/image/upload/v%s/Athletes/%s'
# this sentence was «المصدر لا يحمل تشكيلة متوقعة لهذه المباراة», a claim about the
# SOURCE, written on rows whose only evidence was our own file: `competition_has_no_xi_in_file` means no other fixture
# of the same competition in THIS file carries an XI. A label may say what was measured and nothing more, so there are
# two now - what our file holds, and whether the competition was checked at all. A sentence about the source needs a
# registry row that measured the source (data/lineup_competition_coverage.json), and this writer makes none.
# ONE sentence for every row that has no lineup, and it is about the match: the lineup has not come down yet.
# 2026-12-11: the screen is not the place for our plumbing. A reader wants to know whether the sheet is there, not
# which source was asked, when it was asked, how many times, or what a day listing carries. Every one of those
# facts stays in the published row as a field - `waiting`, `waiting_why`, `checks_without_xi`, `checked_at`,
# `coverage`, `coverage_evidence`, `unmapped[].reason` - because they are how this lane tells a competition the
# source does not cover from a read that was simply too early. Lanes read them; the screen never draws them.
NO_LINEUP_AR = 'التشكيلة لسه ما نزلتش'
# kept as names because the writer and its tests use them; all three are the one sentence now.
NO_XI_AR = NO_LINEUP_AR
# the sentence a row draws when its fixture never matched a page. Not a wait: nothing is late, the row is
# unmatched, and the sentence is returned by `not_mapped_reason_ar` so it cannot be written beside the state.
NOT_MAPPED_AR = 'المباراة مش متطابقة مع المصدر'
NO_PAGE_AR = NO_LINEUP_AR
SOURCE_NOT_COVERED_AR = NO_LINEUP_AR
COVERAGE_PATH = os.path.join(ROOT, 'data', 'lineup_competition_coverage.json')
# `checks_without_xi` is how many of this lane's own reads of a fixture's page came back with no XI, this cycle's
# included, `checked_at` is the last of them, and `checks_without_xi_since` is the read that opened the count.
# Measured on the published file of 2026-12-10T22:35Z: one row had been read and found empty in 54 consecutive
# builds - but the field itself starts at 1 in the first build that writes it, so the row says where its counting
# began instead of implying it covers a history it never saw. All three are fields on the row, never a sentence.
CAIRO = dt.timezone(dt.timedelta(hours=2))

# `side()` returned None for two different worlds - a source that has not
# published an XI, and a page this builder read that yielded zero players. The published file called both `none`,
# so a parse defect read as "nothing yet". On the 05:33Z file all 34 `none` fixtures carried zero members on their
# game page, so the label was true that day; the condition is live, not hypothetical. The three states are named,
# and an empty parse gets its own row state so it can never be counted as `none`.
XI_NOT_PUBLISHED = 'not_published'
XI_READ_ZERO = 'read_zero'
XI_PARSED = 'parsed'
# a page that called men starting and yielded no player is a defect of ours, not an absence of theirs, and it keeps
# its own sentence: tests/test_expected_lineups_xi_state pins that the two states never share a reason, because a
# parse failure that reads as "no lineup yet" is the failure this state exists to prevent.
READ_ZERO_AR = ('قُرئت صفحة المصدر وفيها لاعبون معلَنون كأساسيين ولم يُستخرج منهم ولا لاعب: '
                'ده خلل في القراءة عندنا، مش غياب تشكيلة')
# 2026-12-15 (parent, this lane): a side with fewer than eleven named starters is not a team sheet. `confirmed`
# means "we have the eleven"; three players is not an eleven, and a claim that reads as a sheet is worse than an
# absence - the screen drew a pitch with three men on it and no sentence saying why. The side is therefore not
# published at all, the row says how short it was, and a player with neither an Arabic nor a Latin name is not
# printed. Measured on a build of 2026-12-15 21:28Z: three sides published as `both`/`confirmed` with 3, 5 and 1
# starters, two of the three rows carrying players with no name in either script.
XI_PARTIAL = 'partial_sheet'
# the share of the source's own confirmed sides that may come back short before the run is red: above this
# it is the source's shape that broke, not one row, and a document built on it is not worth publishing.
PARTIAL_CEILING_SHARE = 0.25
PARTIAL_AR = 'التشكيلة ناقصة: %d من 11 لاعب'
ONE_SIDE_PARTIAL_AR = 'تشكيلة الفريق الآخر ناقصة: %d من 11 لاعب'


def partial_count(how):
    """How short a side was, or None when it was not a partial sheet.

    The count rides in the state string (`partial_sheet:3`) so `side()` keeps its two-value return: eleven call
    sites in the tree unpack it that way, and a signature change here would edit tests that belong to other rules.
    """
    s = str(how or '')
    if not s.startswith(XI_PARTIAL):
        return None
    try:
        return int(s.split(':', 1)[1])
    except (IndexError, ValueError):
        return 0

# 2026-12-10: one row must not freeze the whole file. A fixture whose page this cycle could not read keeps the XI
# the published file already carries, so a single read_error does not stand the whole document still - on 2026-12-10
# one such row froze the served file for 5.9 hours. The numbers are the centre quarantine's, two rows and six hours:
# past either the row is left as this cycle built it and the guard refuses the build, so a source that is wrong
# everywhere still stops the lane.
# Owner 2026-12-16 (parent 16:50 Cairo): the row cap was an absolute 2 on a file of 131 fixtures - 2 of 131 is
# nothing and 2 of 3 is the whole file, so the number said nothing about what it was protecting. What it protects is
# that a cycle where the reads mostly failed cannot republish a mostly-old file as if it were fresh, and that is a
# SHARE of the rows that were eligible to be carried. The age cap stays the real limit on one row's staleness.
CARRY_MAX_SHARE = 0.25
CARRY_MAX_HOURS = 6
CARRY_AR = 'التشكيلة من قراءة أقدم · اتشيك %s (القاهرة) · تعذرت قراءتها هذه الدورة'
# 2026-12-12 (parent): `one_side` was the one state that carried no sentence, so a fixture the app draws with one
# team's eleven said nothing about the other team at all. Measured on the served file at 13:12:45Z: 17 of the 74
# fixtures carried a null side, 16 of them with both sides null and `التشكيلة لسه ما نزلتش`, and exactly one - the
# Liverpool x Leeds fixture - with one side and `reason_ar: None`. The state that is hardest to explain was the only
# one that did not try.
ONE_SIDE_AR = ('جهة واحدة نزلت والجهة التانية لسه: الصفحة نشرت تشكيلة فريق واحد فقط، '
               'والتانية تتقرا لما تنزل')
# what this cycle carried, so the run can say it and the budget is counted over one build
CARRY = {'rows': [], 'fixtures': 0, 'eligible': 0, 'refused_share': 0, 'refused_age': 0}
def page_cache(gid):
    """The cached game page for one game id."""
    return os.path.join(b365.CACHE, 'game_%s.json' % gid)


def read_game_page(gid, kickoff, now, refresh):
    """Read one game page, and say when it was really read.

    2026-12-09 07:30 Cairo: the builder asked backfill_scores.get_json for a game page, and that
    function serves its cache file forever - it has no TTL at all - while the row was stamped `checked_at = now`.
    So the published file claimed a fresh read of a page that could be hours old, and a lineup published after the
    first cache write never appeared on the card. The rows that read as carried from a previous build were not only
    carried mappings: their pages came out of that cache.

    The day listing already has the rule this needs (listing_ttl): a day whose fixture is inside the near-kickoff
    window is read every cycle, any other day keeps six hours. The same rule now applies to the page, and the read
    time this returns is the page's own, never the build clock.
    """
    path = page_cache(gid)
    ttl = listing_ttl.ttl_for_day(kickoff.date(), [kickoff], now)
    exists = os.path.exists(path)
    stale = (not exists) or ttl == 0 or (now.timestamp() - os.path.getmtime(path) > ttl)
    fresh = bool(refresh) or stale
    page = b365.get_json(GAME % gid, 'game_%s.json' % gid, fresh)
    # `read_at = now` stamped every fresh page with the build clock, so 87 of 87
    # rows carried the same microsecond as generated_at. A field that says "read" has to say when THIS page came back.
    # The clock is taken after the GET returned, never before it, and a cached page keeps the cache file's own mtime.
    read_at = _clock() if fresh else dt.datetime.fromtimestamp(os.path.getmtime(path), dt.timezone.utc)
    return page, read_at, ('live' if fresh else 'cache')


def _clock():
    return dt.datetime.now(dt.timezone.utc)


ALIAS_PATH = os.path.join(ROOT, 'data', 'team_spellings_365.json')
ALIASES = {}
try:
    ALIASES = {k: v for k, v in (json.load(open(ALIAS_PATH, encoding='utf-8')).get('aliases') or {}).items() if k and v}
except (OSError, ValueError):
    ALIASES = {}

# How a fixture was resolved to a game, in the order the resolver tries. Recorded on every fixture, so a reader can
# tell an exact id pair from a name that merely looked close, and so the next person can see which rule carried the
# day. 32 unmapped against 44 resolved is not a tail, so the buckets have to be visible.
BY_PAIR_ANY_TIME = 'crosswalk_pair_any_time'      # both ys ids resolve and one game in the day carries that pair
# 2026-12-13 (parent): the eleven is announced 60-75 minutes before kickoff. A source's «مؤكد» read further
# out than this is an expected XI wearing the word, and it is served as متوقعة (see side()).
CONFIRMED_MAX_LEAD_MINUTES = 360

BY_PAIR_AT_KICKOFF = 'crosswalk_pair_at_kickoff'  # the same, and the kickoff also agrees
BY_NAMES_AT_KICKOFF = 'names_at_kickoff'          # both names agree at that minute and the competition agrees
BY_NAMES_COMP_OFF = 'names_at_kickoff_competition_differs'  # unique, strong names at that minute, other league label
BY_ONE_SIDE_AT_KICKOFF = 'one_side_at_kickoff_in_same_competition'  # one name agrees, one minute, one league candidate
BY_NAMES_SAME_DAY = 'names_same_day_kickoff_differs'  # both teams agree on the day, the source lists another minute
BY_VERIFIED_PAIR = 'verified_pair_in_listing'  # the pair written down in lineup_alias_evidence.json, found by
                                               # the source's own two names on that day


def carried_rule(prev_row):
    """The rule that resolved this fixture, from a row that already has a game id.

    The previous document may only record that the id was carried (`lineup_carry.REASON`), because until now the
    carry overwrote the rule. That string is not a rule and is not published as one: a row whose rule was never
    recorded says `None`, and `game_id_source: previous_build` says why the id is there.
    """
    how = (prev_row or {}).get('resolved_by')
    if not how or how == lineup_carry.REASON:
        return None
    return how


def resolve(row, games, cross):
    """The one game that is this fixture, with how it was found, or (None, why).

    Exact ids first: when both sides resolve through the crosswalk and exactly one game in the day carries that
    pair, that pair is the evidence and the kickoff does not have to agree - a source that lists the fixture at
    another minute is a time disagreement to record, not a reason to lose the fixture. Then the shared matcher
    (names at the kickoff, competition agreeing). Then, only when the two names agree strongly and exactly one
    game sits at that minute, that game with the league label recorded as differing: the Championship is
    'تشامبيونشيب' to the source and 'الدوري الإنجليزي | الدرجة الأولى' to us, and that is a naming difference,
    not a different fixture.
    """
    t = b365.parse_iso(row.get('kickoff_utc'))
    h, a = b365.canon_ids(row)
    ch, ca = cross.get(h), cross.get(a)
    if ch and ca:
        exact = [g for g in games
                 if str((g.get('homeCompetitor') or {}).get('id')) == str(ch)
                 and str((g.get('awayCompetitor') or {}).get('id')) == str(ca)]
        if len(exact) == 1:
            g = exact[0]
            gu = b365.game_utc(g)
            agree = bool(gu and t and abs((gu - t).total_seconds()) <= b365.KICK_WINDOW_MIN * 60)
            return g, (BY_PAIR_AT_KICKOFF if agree else BY_PAIR_ANY_TIME)
    g, why, ev = b365.pick_game(row, games, cross)
    if g:
        delta = ev.get('kickoff_delta_minutes') if isinstance(ev, dict) else None
        if delta:
            # The shared matcher decided on a kickoff difference, so the row carries the difference it was decided
            # on. Recording it is the point: the correction chain works on the row instead of the match quietly
            # pretending the two sources agreed on the time.
            gu = b365.game_utc(g)
            g = dict(g)
            g['_kickoff_differs'] = (row.get('kickoff_utc'),
                                     gu.isoformat().replace('+00:00', 'Z') if gu else None,
                                     ev.get('score'))
        g = dict(g)
        # a side the word score admitted says so on the row, and nothing is
        # decided differently by it. See `fixture_match.weak_name_sides`.
        weak = fixture_match.weak_name_sides(row, g, ev.get('orientation') if isinstance(ev, dict) else None)
        if weak:
            g['_weak_name'] = weak
        return g, (BY_NAMES_SAME_DAY if delta else BY_NAMES_AT_KICKOFF)
    # The minute is confirmation, not identity. A unique pair on the day whose
    # kickoff disagrees is that game, and the difference is written on the row; see `day_pair` for why this sits here
    # and not in the shared matcher.
    best, tie = day_pair(row, games)
    if best:
        g = dict(best['game'])
        gu = b365.game_utc(g)
        g['_kickoff_differs'] = (row.get('kickoff_utc'),
                                 gu.isoformat().replace('+00:00', 'Z') if gu else None, best['score'])
        weak = fixture_match.weak_name_sides(row, g, best.get('orientation'))
        if weak:
            g['_weak_name'] = weak
        return g, BY_NAMES_SAME_DAY
    if tie:
        return None, tie
    # The lane's own three rules lived here - names at the minute with the league label ignored, one side at the
    # minute in an agreeing league, both names on the day at another hour. They are the shared matcher's rules now
    # (scripts/fixture_match.py), in the order the registry lists them and with the competition decided by it, so a lane
    # that kept scoring here would answer the same question a second way. Measured on the 36 fixtures of
    # 2026-12-08 before the removal: these blocks decided none of them, and the lane and the shared matcher agreed
    # on all 27 games both resolved.
    # A verified pair is a match, and the game is looked up by the two names the source itself uses, never by a
    # score. The evidence was only ever read to explain the refusal, so a fixture whose answer was already written
    # down stayed unmapped.
    verified = verified_pair_game(row, games)
    if verified is not None:
        return verified, BY_VERIFIED_PAIR
    return None, why


def verified_pair_game(row, games):
    """The game this fixture is, when the pair is one a person verified against that day's listing.

    Reads `lineup_alias_evidence.json` - the same file `unmapped_coverage.classify` reads - and requires exactly one
    game on the day whose own two names are the pair's two names and whose kickoff is the recorded one. Anything
    else returns None: an unverified pair, two candidates, or a listing that does not carry it is a refusal, never a
    guess.
    """
    if not games:
        return None
    try:
        verdict = unmapped_coverage.load_aliases().get(
            unmapped_coverage.key(row.get('home_ar'), row.get('away_ar')))
    except Exception:  # a registry that will not load is a refusal, not a crash
        return None
    if not verdict:
        return None
    want = (unmapped_coverage.norm(verdict.get('source_home_ar')),
            unmapped_coverage.norm(verdict.get('source_away_ar')))
    if not all(want):
        return None
    t = b365.parse_iso(verdict.get('source_kickoff_utc'))
    hits = []
    for g in games:
        sh, sa = unmapped_coverage.source_pair(g)
        if (unmapped_coverage.norm(sh), unmapped_coverage.norm(sa)) != want:
            continue
        gu = b365.game_utc(g)
        if t and gu and abs((gu - t).total_seconds()) > unmapped_coverage.NEAR_KICKOFF * 60:
            continue
        hits.append(g)
    if len(hits) != 1:
        return None
    g = dict(hits[0])
    ours = b365.parse_iso(row.get('kickoff_utc'))
    gu = b365.game_utc(g)
    if ours and gu and abs((gu - ours).total_seconds()) > b365.KICK_WINDOW_MIN * 60:
        # the same game at another minute is the game, and the disagreement is written on the row, not hidden
        g['_kickoff_differs'] = (row.get('kickoff_utc'), gu.isoformat().replace('+00:00', 'Z'), 'verified_pair')
    return g


# Arabic orthographic folding, for COMPARISON ONLY. fold one way, and never publish the
# folded spelling - the row keeps the name it was given. The point is that a source writing Persian letters or a
# different hamza is naming the same club: تراکتورسازي against تراكتور, غوز تبة against جوزتيبي, فيسوا بووتسك
# against فيسلا بلوك. Folding is a normalization, not a lowered threshold, so two different clubs stay different.
FOLD = str.maketrans({
    '\u06a9': '\u0643',  # persian kaf -> arabic kaf
    '\u06af': '\u0643',  # gaf -> kaf (both are the /g/ the source transliterates)
    '\u0686': '\u062c',  # tcheh -> jeem
    '\u067e': '\u0628',  # peh -> beh
    '\u0698': '\u0632',  # jeh -> zain
    '\u0623': '\u0627', '\u0625': '\u0627', '\u0622': '\u0627',  # hamza forms -> alef
    '\u0629': '\u0647',  # teh marbuta -> heh
    '\u0649': '\u064a',  # alef maksura -> yeh
    '\u0626': '\u064a', '\u0624': '\u0648',
})
TASHKEEL = dict.fromkeys(range(0x064B, 0x0653))


def fold(s):
    t = ar.fold(s, form=None, marks=ar.MARKS, keep='all', lower=False,            letters=('\u06a9\u06af\u0686\u067e\u0698\u0623\u0625\u0622\u0629\u0649\u0626\u0624',
                         '\u0643\u0643\u062c\u0628\u0632\u0627\u0627\u0627\u0647\u064a\u064a\u0648'))
    return ' '.join(t.split())


def alias(name):
    """A recorded spelling of a club, keyed on the source's own name, with the competitor id that proves it.

    READ THIS BEFORE ADDING AN ENTRY. The obvious candidates are not all the same club. 365scores prints the senior
    name for the under-17 sides: إيطاليا, إسبانيا, البرازيل and مالي all appeared as candidates for the centre's
    "إيطاليا تحت 17" and friends. Recording those spellings would merge a youth team into the senior team and the
    card would show the wrong squad under the right badge - a wrong club, not a spelling difference. Four of them
    were refused on 2026-12-07 for exactly this reason.

    An entry needs the id proof: the ys id resolves through ys_365_crosswalk to a competitor id and that competitor
    prints this name. A similarity, a fixture that looks right, or a name that reads the same is not proof. If you
    cannot prove it, leave the fixture unresolved - an unresolved fixture is a missing sheet, a merged one is a lie.
    """
    return ALIASES.get(str(name or '').strip())


def sim(ours, theirs):
    """Similarity between our name and the source's, folding both and honouring a recorded alias.

    A recorded alias is proof, not a hint: when the source's spelling is recorded as another name for the club we
    are holding, the two are the same club and the similarity is 1.0. Folding alone cannot do that (مالقا against
    مالاجا differ by a letter, not by an orthographic convention), which is why the alias exists.
    """
    if not ours or not theirs:
        return 0.0
    recorded = alias(theirs)
    if recorded and fold(recorded) == fold(ours):
        return 1.0
    return max(b365.team_sim(fold(recorded or ours), fold(theirs)), b365.team_sim(fold(ours), fold(theirs)))


def kickoff_conflict_sources(row, differs, day, now):
    """Both times on one row, each with the page it came from and when that page was read.

    2026-12-08: the row that keeps its XI says on itself that the two sources disagree about the
    minute, and names both - ours from the record the centre already carries, the source's from the day listing this
    run read. The shape is the one the centre publishes (`kickoff_sources`), so nothing new has to be learned to read
    it. Our own side is written as `unrecorded` when the centre row has no record behind it, because a value with no
    read is exactly that and must not borrow the other side's page.
    """
    ours = [x for x in (row.get('kickoff_sources') or []) if isinstance(x, dict) and x.get('value_utc')]
    if ours:
        mine = dict(ours[0])
    else:
        mine = {'kind': 'unrecorded', 'url': row.get('kickoff_source') or None,
                'read_at_utc': row.get('kickoff_source_read_at') or None}
        if not mine['url'] or not mine['read_at_utc']:
            mine = {'kind': 'unrecorded'}
        mine['value_utc'] = differs[0]
    ds = '%s/%s/%s' % (day[8:10], day[5:7], day[0:4])
    theirs = {'kind': 'listing_read', 'feed': '365_day', 'url': b365.ALLSCORES % (ds, ds),
              'read_at_utc': now.isoformat(), 'value_utc': differs[1]}
    return [mine, theirs]


def kickoff_mismatch_minutes(differs):
    """How far the source's kickoff sits from ours, in minutes, on the row that keeps its XI.

    2026-12-09 05:22 Cairo: the disagreement is recorded where it can be seen and is never used for
    display - the app shows the centre's time, and the wrong number stays visible instead of being smoothed over.
    Positive means the source lists the game later than the centre does; `None` when one side has no time.
    """
    differs = differs or (None, None)
    ours = b365.parse_iso(differs[0])
    theirs = b365.parse_iso(differs[1])
    if not ours or not theirs:
        return None
    return int(round((theirs - ours).total_seconds() / 60.0))


def day_pair(row, games):
    """(candidate, None) for the one game on the fixture's own Cairo day that carries both names, or (None, why).

    2026-12-09 05:22 Cairo: the two clubs are the identity and the minute is only confirmation. When
    exactly one game on the day carries both names, the fixture is that game and the clock is the thing that is wrong
    - refusing here loses a real lineup to a number, which is what happened to eight fixtures when the day listing
    moved them three hours. The fence is uniqueness on the day: two games between the same clubs is a real ambiguity
    and stays refused, because there the minute is the only thing that tells them apart. A pair whose names share no
    word is not carried by this rule at all (`words=True`): the alias table may confirm a name at the kickoff, but a
    pair that cannot be read as the same name needs the minute.

    This tolerance lives in the lane and not in the shared matcher on purpose. The matcher's written rule - another
    kickoff is not the fixture - is the identity contract of the day listing, the crosswalk and the legacy key, and
    five of their tests pin it; the lane is the one place where a fixture is already known and only its page is
    missing, so it is the one place where a clock disagreement can be accepted and recorded.
    """
    cands = fixture_match.same_day_candidates(row, games, fixture_match.NAME_MIN, words=True)
    if len(cands) == 1:
        return cands[0], None
    if len(cands) > 1:
        return None, 'two games on the day carry both names'
    return None, None


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


COVERAGE_REASON = {
    'source_does_not_cover': 'source_does_not_cover',
    'name_variant': 'name_variant_in_listing',
    'kickoff_disagrees': 'kickoff_disagrees_with_listing',
    # A row the classifier could not place is not evidence that the two names disagree. It used to fall through to
    # the matcher's own sentence and publish `names_disagree_at_kickoff`, which sends the next reader to compare two
    # club names that were never the problem. The class says what it is: unclassified.
    'unclassified': 'unclassified',
    'listing_not_read': 'listing_not_read',
}


def _reason_class(detail, coverage=None):
    """A coarse bucket for an unmapped fixture: the verdict first, the matcher's own words only as a fallback.

    2026-12-09: this read the matcher's sentence alone, so five fixtures in a competition the
    source does not carry were published as `names_disagree_at_kickoff` - a label that sends the next reader to
    compare two club names that belong to two different competitions. `unmapped_coverage.classify` already knows
    which of the three worlds the row is in; the sentence is worth reading only when the verdict is unclassified.
    """
    verdict = COVERAGE_REASON.get(str(coverage or ''))
    if verdict:
        return verdict
    d = str(detail or '')
    if 'within' in d and 'listing' in d:
        return 'no_game_near_kickoff'
    if 'both names matching' in d:
        return 'names_disagree_at_kickoff'
    if 'carry both names' in d:
        return 'two_candidates'
    if 'plays in' in d:
        return 'competition_differs'
    if 'equally well' in d:
        return 'two_candidates'
    return 'unresolved'


def unmapped_reason(detail, coverage):
    """The published reason for an unmapped fixture, with the coverage verdict taking precedence.

    2026-12-09 07:33 Cairo: five fixtures the source does not carry at all were published as
    `names_disagree_at_kickoff`, which reads as a fault in our names. No name was ever compared: the day listing
    holds no game from that competition. The two labels mean different things - a name disagreement is our defect,
    a competition the source does not carry is not - and a reader downstream builds on whichever one is published.
    """
    reason = _reason_class(detail)
    if (coverage or {}).get('coverage') == 'source_does_not_cover' and reason == 'names_disagree_at_kickoff':
        return 'source_does_not_cover'
    return reason


# one sentence for seven rows in three different worlds. The app draws this string
# on the match screen (MatchDetailScreen.kt:1255), so a fixture the source does not carry at all told the reader
# "no source page has been assigned yet" - a promise that somebody is about to do it. The class was already computed
# beside the row, in `unmapped[].reason`; the sentence follows it now, and only a class with nothing better to say
# keeps the old words.
def not_mapped_reason_ar(reason):
    """The sentence the screen draws for a fixture with no source page: one sentence, not seven.

    02:32 Cairo (parent): the seven class sentences described our own matcher - names that
    disagree, a kickoff that moved, a competition that differs - and one of them named the competition's absence
    from the day listing. A match row cannot speak for a competition, and the reader wants one thing from it:
    whether there is a sheet. The class is still computed and still published in `unmapped[].reason`, for whoever
    repairs the mapping; the sentence the screen draws no longer changes with it.

    One class is not a failure to reach a page: a competition the source does not carry has no page to reach,
    and a row that says we could not reach it reports a failure at something that was never there. 2026-12-11: the
    screen draws one sentence for all of them - it is about the match, not about which of the seven worlds we are
    in - and the class stays in the row's own `reason`, where the lane that repairs the mapping reads it.
    """
    # Owner 2026-12-16 (parent 18:55 Cairo): an unmatched fixture is not a waiting one, so it does not borrow
    # the wait sentence. The sentence is returned from here, which is why a row cannot carry the other one
    # without this function changing first.
    return NOT_MAPPED_AR


def _bucket(rows, field='reason'):
    """Rows counted by one field, so a run publishes its own coverage instead of leaving it to be discovered."""
    counts = {}
    for r in rows:
        k = str(r.get(field) or 'unknown')
        counts[k] = counts.get(k, 0) + 1
    return counts


LINE_FROM_Y = 'computed_y'
LINE_FROM_SOURCE = 'source'
POSITION_FROM_LINE = 'computed_line'
def lines_by_formation(ys, want):
    """The line each starter stands on, or None when the coordinates do not fit the formation they came with.

    A line does not arrive as one number: the source places players on a pitch, so its y values differ by a few
    units inside the same line. Read as exact values, one such line splits in two and the counts stop matching the
    formation. Measured on the published file of 2026-12-10T22:33Z, two sides carried positions and no line for
    exactly this: 2026-12-10|17:45|ys:480291|ys:8687 is a 3-3-1-3 whose three midfielders sit on 50, 60 and 60, and
    2026-12-10|17:45|ys:8391|ys:7896 is a 3-1-4-2 with its four on 60, 60, 75 and 75.

    So the formation decides the grouping instead of a tolerance deciding it: the sorted y values are cut into
    [keeper] + the formation's own numbers, in order, and the cut is accepted only when every line's count matches
    exactly. No gap constant can move a player into a line the formation did not ask for, and six players on one
    line still do not become a 4-2-3-1.
    """
    if not want:
        return None
    order = sorted(set(ys))
    counts = {y: ys.count(y) for y in order}
    groups, i = [], 0
    for size in [1] + list(want):
        group, total = [], 0
        while i < len(order) and total < size:
            group.append(order[i])
            total += counts[order[i]]
            i += 1
        if total != size:
            return None
        groups.append(group)
    if i != len(order):
        return None
    rank = {y: gi for gi, group in enumerate(groups) for y in group}
    return [rank[y] for y in ys]


def lines_from_y(side):
    """The line each starter stands on, or None when this side's own coordinates do not establish them.

    `line` counts from the back: 0 is the keeper, 1..n the outfield lines. It is the rank of a player's y among
    that side's distinct y values, never y/25 - a three-line formation sits on 33/66/99 and a fixed divisor would
    drop those rows into the wrong bands.

    Read from `y`, not from the formation string: a formation string can be right while the rows are wrong, and
    `y` is what the pitch screen already draws. Measured on the published 2026-12-09T12:23 file first: for all 108
    sides whose own source sent pitch positions the y bands are exactly [keeper] + the formation's numbers, in
    order, 108 of 108 with no mismatch, and every formation produces one y multiset across every side that uses it.

    Written only when the eleven is complete, its bands equal the formation's own numbers, and the positions are
    the source's own (`has_field_positions`). A coordinate we synthesized from the formation string would make
    `line` a restatement of that string wearing a measurement's name, so such a side gets None and its
    `has_field_positions` says why.
    """
    starters = side.get('starters') or []
    if len(starters) != 11 or not side.get('has_field_positions'):
        return None
    ys = [p.get('y') for p in starters]
    if any(p.get('x') is None for p in starters) or any(y is None for y in ys):
        return None
    want = formation_pitch.rows_of(side.get('formation'))
    if not want:
        # a source that sends a pitch and no shape. The rows it drew are the distinct y values it placed players on,
        # and nothing here invents one: measured on the published file of 2026-12-17T10:47:57Z,
        # 2026-12-17|20:00|ys:189689|ys:8633 away sits on 0, 25x4, 50x2, 75x3, 100 and carried positions with no line
        # and no formation, so the pitch was drawn and the list under it was empty. Accepted only when the bands are a
        # shape a team can stand in - one keeper, at most five outfield lines, none wider than five - so a source that
        # sends a continuous y still gets None instead of a line it did not draw.
        bands = [n for _y, n in sorted(collections.Counter(ys).items())]
        if bands[0] != 1 or len(bands) > 6 or any(n > 5 for n in bands[1:]):
            return None
        want = bands[1:]
    exact = lines_by_formation(ys, want)
    if exact is not None:
        return exact
    # the bands do not sit on exact values: a predicted side's coordinates are averages of measured ones, and the
    # same row can average to 66.0 and 67.8. Owner 2026-12-17 (measured on the 17:42:41Z file,
    # 2026-12-24|15:00|ys:101766|ys:585662 home: a 4-2-3-1 whose rows average to 10, 29.2, 48.5, 66.0, 67.8): the
    # rows are still ordered back to front, so the shape is read from that order - the deepest player is the keeper,
    # then the formation's own sizes in order - and nothing is invented but the cut points. A side whose depth order
    # cannot carry the formation is still None.
    if len(ys) != 1 + sum(want):
        return None
    order = sorted(range(len(ys)), key=lambda i: (ys[i], i))
    keeper, rest = order[0], order[1:]
    lines = [None] * len(ys)
    lines[keeper] = 0
    cut = 0
    rows = []
    for row_index, size in enumerate(want, start=1):
        row = rest[cut:cut + size]
        for i in row:
            lines[i] = row_index
        rows.append(row)
        cut += size
    # a row is a row only if the players in it stand at the same depth: the tolerance covers a rounding difference,
    # not a shape. Six players spread over 25 and 50 are two rows, and calling them one row is the lie this function
    # was written to refuse (`test_bands_that_do_not_match_the_formation_get_no_line`).
    if any(max(ys[i] for i in row) - min(ys[i] for i in row) > 5 for row in rows if row):
        # the averages drift across a row boundary: a defender averages to 50 and a midfielder to 58, so the depth
        # order cannot separate the rows. The side's own position words can, and they are the source's: a predicted
        # side that says GK/DF/DF/DF/DF/DF/MF/MF/MF/FW/FW is a 5-3-2 whoever the averages belong to. Accepted only
        # when the groups are exactly the formation's own sizes - measured on the published file of 21:32:44Z, both
        # sides that carried positions and no line are that case (2026-12-24|18:00|ys:103017|ys:797212, home 5-3-2
        # and away 4-4-2).
        return lines_by_position(starters, want)
    return lines


def lines_by_position(starters, want):
    """The rows a side's own GK/DF/MF/FW words describe, or None when they are not exactly the formation.

    Owner 2026-12-17: a line is read from the pitch first (`lines_by_formation`), then from the depth order, and
    last from the position words the source sent. Every one of the three is a measurement of something the row
    carries; none of them invents a shape the row does not say.
    """
    groups = {code: [] for code in ('GK', 'DF', 'MF', 'FW')}
    for i, p in enumerate(starters):
        code = str(p.get('position') or '').upper()
        if code not in groups:
            return None
        groups[code].append(i)
    if len(groups['GK']) != 1:
        return None
    sizes = [len(groups[c]) for c in ('DF', 'MF', 'FW') if groups[c]]
    if sizes != list(want):
        return None
    lines = [None] * len(starters)
    lines[groups['GK'][0]] = 0
    for row_index, code in enumerate([c for c in ('DF', 'MF', 'FW') if groups[c]], start=1):
        for i in groups[code]:
            lines[i] = row_index
    return lines


def place_overlay_sides(fixtures):
    """Give a side the overlay added a drawn pitch, and leave `line` absent on it.

    2026-12-09 14:35 Cairo: formation_pitch.place() is called inside side(), which runs before the
    overlay, and the overlay replaces the side dict - so the four sides the SofaScore payload adds carry a
    formation, eleven names and no coordinates, and the pitch screen draws an empty field for them. Those four
    sides are the two Egyptian fixtures, which the owner watches.

    The coordinates are computed from the formation string so the screen can draw. `line` stays None on them and
    `has_field_positions` stays False, because a line read off a pitch we drew is the formation string wearing a
    measurement's name: the two fields differ, and this is the place that keeps them apart.

    Scoped to sides the overlay owns (`source` sofascore). A 365scores side is already placed inside side(), and a
    365scores side missing a coordinate is a read defect that must not be papered over with a drawn one.
    """
    placed = 0
    for f in fixtures:
        for s in ('home', 'away'):
            side = f.get(s) or {}
            if (side.get('source') == 'sofascore' and side.get('starters')
                    and not side.get('has_field_positions')):
                n, _approx = formation_pitch.place(side)
                placed += 1 if n else 0
    return placed


def position_from_line(line, last):
    """The coarse code for a player standing on `line`, the same line the pitch is drawn from.

    `last` is the index of the outfield line nearest the opponent's goal. The keeper is line 0, the first outfield
    line is the defence, the last is the attack, and everything between is midfield - so a 4-2-3-1 reads DF 4,
    MF 5, FW 1, exactly the numbers its formation states.
    """
    if line is None or last is None:
        return None, None
    if line == 0:
        return POSITION[1]
    if line == 1:
        return POSITION[2]
    if line >= last:
        return POSITION[4]
    return POSITION[3]


def attach_lines(fixtures):
    """Write `line` and `line_source` on every starter in the file. Returns (sides with a line, sides without).

    `line_source` is `computed_y` for a value derived here, None when it could not be derived, and `source` is
    reserved for a source that states the line itself. Nothing writes `source` today, and it must not be used as a
    synonym for "we think it is right": the three values are three different worlds.
    """
    with_line = without = 0
    for f in fixtures:
        for s in ('home', 'away'):
            side = f.get(s) or {}
            starters = side.get('starters') or []
            if not starters:
                continue
            if len(starters) != 11:
                # a line is written only for a complete eleven, so a partial side is neither one that has a line nor
                # one that is missing it. Counted as missing, it made the counters disagree with the rule they
                # measure: the published file of 2026-12-10T22:33Z carries one side with a single starter and
                # `has_field_positions: true`, and that is a different defect - a partial side published as a sheet.
                for p in starters:
                    p['line'] = None
                    p['line_source'] = None
                continue
            lines = lines_from_y(side)
            last = len(set(lines)) - 1 if lines else None
            for i, p in enumerate(starters):
                p['line'] = lines[i] if lines else None
                p['line_source'] = LINE_FROM_Y if lines else None
                # 2026-12-12 15:55 Cairo: the shape and the code under each name came from two different fields and
                # disagreed on 115 of 130 sides in the served file (measured 13:52:13Z): the formation matched the
                # source's own lines 130 of 130, while `position` came from `member.position.id` and matched only 15.
                # The screen prints `position_ar` under the player, so a right pitch carried wrong words. A field
                # that describes the shape is now derived from the field the shape is drawn from.
                if lines:
                    p['position'], p['position_ar'] = position_from_line(lines[i], last)
                    p['position_source'] = POSITION_FROM_LINE
            if lines:
                with_line += 1
            else:
                without += 1
    return with_line, without


def rows_of(side):
    """(rows, why) for one side: the row sizes a screen draws, built from the same `line` the players carry.

    The reader says: `LineupsSection.kt:316-326` reads exactly one thing
    inside each row object - `count` - and nothing else. So a row is `{"count": n}` and the whole row is that.
    `row_index`, `position` and `label_ar` were proposed here and are not written: none of them has a reader, and a
    field nothing reads is the defect family this lane has been deleting all day.

    Two things in that reader fail the whole list rather than one row, and both are why the shape is this narrow:
    a non-object element returns `emptyList()`, and a missing or zero `count` returns `emptyList()`. One bad row does
    not degrade the screen, it empties it. Every element here is a dict built from at least one player, so `count` is
    always a positive int by construction, and the tests assert it anyway because the guard is about the array.

    `rows` was never built before this: `export_lineups.py:84` copies `sd.get('rows')`, so the published document
    carried sides with an eleven and no rows on any of them and every screen rebuilt the partition itself. One fact,
    one field: the builder that owns `line` owns the rows.

    A side whose starters have no line of the source's own gets None, not a partition: the four overlay sides are
    exactly that case, their pitch drawn from their formation, and a row read off a pitch we drew would be the
    formation string wearing a coordinate's clothes. The count of those sides is printed by the run; the note stays
    out of the document until something reads it.
    """
    starters = side.get('starters') or []
    if len(starters) != 11:
        return None, None
    lines = [p.get('line') for p in starters]
    if any(not isinstance(v, int) or isinstance(v, bool) for v in lines):
        return None, 'no_source_rows'
    counts = {}
    for v in lines:
        counts[v] = counts.get(v, 0) + 1
    return [{'count': counts[k]} for k in sorted(counts)], None


def attach_rows(fixtures):
    """Write `rows` on every side that has an eleven. Returns (sides with rows, sides with an eleven and none) so the
    run says the number instead of assuming it."""
    with_rows = without = 0
    for f in fixtures:
        for s in ('home', 'away'):
            side = f.get(s) or {}
            if not side.get('starters'):
                continue
            rows, why = rows_of(side)
            side['rows'] = rows
            if rows:
                with_rows += 1
            else:
                without += 1
    return with_rows, without


def by_source_counts(sides):
    """Sides, starters and sides with a line, counted per source the file itself names.

    2026-12-09 14:30 Cairo: the published counts had no key for the SofaScore payload, so the only
    way to read "two sides came from the payload" was fixture by fixture. A number per source belongs in the file.
    """
    out = {}
    for side in sides:
        src = str(side.get('source') or 'unknown')
        b = out.setdefault(src, {'sides': 0, 'starters': 0, 'with_line': 0})
        b['sides'] += 1
        starters = side.get('starters') or []
        b['starters'] += len(starters)
        if any(p.get('line') is not None for p in starters):
            b['with_line'] += 1
    return dict(sorted(out.items()))


def cairo_day(iso):
    t = b365.parse_iso(iso)
    return (t + dt.timedelta(hours=2)).strftime('%Y-%m-%d') if t else None


def yard_coords(m):
    """The pitch position 365scores sends with a lineup member, or (None, None) when the page carries none.

    2026-12-08: the page already carries `yardFormation` - `fieldSide` is the width, `fieldLine` the
    depth from the side's own goal line, both 0..100, which is exactly the card's contract. This builder used to
    write None over it, so a source that sent positions was served as if it had not. Reading it is not a guess;
    computing a pitch from the formation is the fallback for the sources that send no positions at all.
    """
    yf = m.get('yardFormation') or {}
    if not isinstance(yf, dict):
        return None, None
    x, y = yf.get('fieldSide'), yf.get('fieldLine')

    def on_pitch(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100

    return (x, y) if on_pitch(x) and on_pitch(y) else (None, None)


def text(value):
    """A text field from the source, where an empty string is not a shorter way of saying "not known".

    2026-12-09 15:12 Cairo: the central guard on the published document flagged four `empty_string`
    cases - fixtures[31] and [32], both sides, `formation` - on the 13:03Z build. That build filled those two
    fixtures for the first time (22 players, 0 -> 11 a side) and 365 sent `formation: ""`: it knew the XI and not the
    shape. `null` means "we do not know"; `""` means "we know it is empty", and this builder never knows that. The
    two reach a screen as different values, and a title built from `formation` renders the empty one as a blank line.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    return value.strip() or None


def player(m, photo_by_id):
    pos = POSITION.get((m.get('position') or {}).get('id'))
    if not pos:
        return None
    a = photo_by_id.get(m.get('id')) or {}
    x, y = yard_coords(m)
    # owner rule 2026-12-11: a field named `_ar` never carries a Latin spelling. 365 answers in Latin for the
    # leagues it does not localise, and that answer used to be written straight into `name_ar`; it belongs in
    # `name_latin`, with the row saying the Arabic is missing.
    raw = text(a.get('name'))
    name_ar = raw if name_script.script_of(raw) == 'ar' else None
    name_latin = None if name_ar else raw
    # Owner 2026-12-15 01:51 Cairo: the player rating the screen shows is 365's `ranking` on the lineup member
    # (7.1 on the keeper of the game measured that night). It is read here, in the builder, because this file is
    # rewritten every cycle: a rating added by a script afterwards is gone by the next build. 365 answers 0 for a
    # man it has not rated yet, and 0 is not a rating - it is "not known" written as a fact, the same defect as
    # jerseyNumber 0 above, so only a positive number is published.
    _rank = m.get('ranking')
    ranking = round(float(_rank), 1) if isinstance(_rank, (int, float)) and _rank > 0 else None
    return {
        'player_id': m.get('id'),
        'name_ar': name_ar,
        'name_latin': name_latin,
        'name_needs_arabic': bool(name_latin),
        # 2026-12-12 (parent): 'missing' is not a state - it says a value is absent and not why, and the test that
        # holds every published row to a declared state refused 82 rows on the runner for it. A row whose printed
        # name is the Latin one says exactly that: name_script says which script the printed name is in, and
        # name_ar_absent says the Arabic is not in the map. Both are facts the row carries; neither is a guess.
        'name_script': 'ar' if name_ar else 'latin',
        'name_ar_source': '365scores' if name_ar else 'latin',
        'name_ar_absent': None if name_ar else 'not_in_map',
        'position': pos[0],
        'position_ar': pos[1],
        # 365 answers jerseyNumber 0 when it does not know the number,
        # and 0 is not a shirt number - it is a "not known" written as if it were a fact. The published file
        # carried 117 such rows on 2026-12-09 (107 of them bench players), and the fill count below read them
        # as known. null is the only "not known" this document carries.
        'shirt_number': a.get('jerseyNumber') or None,
        'photo': (PHOTO % (a.get('imageVersion'), a.get('athleteId'))) if a.get('athleteId') else None,
        'x': x,
        'y': y,
        'ranking': ranking,
        'has_stats': bool(m.get('hasStats')),
    }


def side(competitor, members, prev, ever_prev=None, kickoff=None, read_at=None):
    """One side's XI from the game page: (lineup, how), and how says which of three worlds this is.

    `parsed` - men the page calls starting became player rows. `not_published` - the page carries no row it calls
    starting, so there is no XI to draw yet. `read_zero` - the page DOES call rows starting and not one of them
    became a player (a position id this builder cannot place, a member with no athlete): that is this builder's
    defect, and it must never publish as "no XI yet".
    """
    lu = (competitor or {}).get('lineups') or {}
    rows = lu.get('members') or []
    photo_by_id = {m.get('id'): m for m in members or []}
    starters, bench = [], []
    called_starting = 0
    for m in rows:
        label = str(m.get('statusText') or '').lower()
        if label == 'starting':
            called_starting += 1
        p = player(m, photo_by_id)
        if not p:
            continue
        if label == 'starting':
            starters.append(p)
        elif label == 'substitute':
            bench.append(p)
    if not starters:
        # The page said these men are starting and none of them parsed: our defect, not an absent XI.
        return None, (XI_READ_ZERO if called_starting else XI_NOT_PUBLISHED)
    # a row with no name in either script prints `null` on the pitch; it is not a player the reader can use
    named = [p for p in starters if (p.get('name_ar') or p.get('name_latin'))]
    if len(named) != len(starters):
        starters = named
    if len(starters) < 11:
        # eleven or nothing: a short side is not a sheet, and it must not be drawn as one. The count goes into the
        # state so the row can say how short it was instead of publishing three men under a `confirmed` label.
        return None, '%s:%d' % (XI_PARTIAL, len(starters))
    # 365 writes "مؤكد" for a confirmed XI and "ليس مؤكد" for an expected one. The second string CONTAINS the
    # first, so a substring test calls every expected XI confirmed - which is how a predicted side would be served
    # as a team sheet. Only the exact word is confirmed.
    confirmed = str(lu.get('status') or '').strip() == 'مؤكد'
    # 2026-12-13 (parent): the word is the source's, and a source that calls a sheet مؤكد hours before kickoff is
    # not stating a team sheet - the eleven is announced 60-75 minutes before the whistle. Measured on the served
    # Egyptian fixtures: two sides carried status "confirmed" read 707 minutes before kickoff, which is not a sheet
    # anyone had named. A confirmed side read more than CONFIRMED_MAX_LEAD_MINUTES before kickoff is therefore served
    # as متوقعة, and the downgrade keeps its numbers on the side instead of being dropped quietly.
    status_downgraded = None
    if confirmed and kickoff and read_at:
        lead = (kickoff - read_at).total_seconds() / 60.0
        if lead > CONFIRMED_MAX_LEAD_MINUTES:
            confirmed = False
            status_downgraded = {
                'from': 'confirmed', 'to': 'predicted', 'source_word_ar': 'مؤكد', 'lead_minutes': round(lead),
                'reason_ar': 'قرأناها «مؤكدة» قبل الصافرة بـ%d دقيقة، والتشكيل الرسمي يُعلن قبل الصافرة بـ60-75 '
                             'دقيقة، فتُعرض «متوقعة»' % round(lead)}
    _now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    first_seen = (prev or {}).get('first_seen_utc') or _now_iso
    # 2026-12-12 (parent): `first_seen_utc` says when we first SAW a sheet, and the owner measured what that is worth:
    # a sheet first seen 44 hours before kickoff still carried the same eleven names at full time, and the source's own
    # `مؤكد` word never arrives before the whistle. So neither stamp tells a reader when the sheet BECAME the eleven
    # that will play. This one does: it moves only when the names or the formation change, and it is inherited from the
    # previous build when they do not, so a sheet that has stood still for six hours says so.
    # a player is identified by his id, and by his name only where the source gave no id: the Arabic name is filled
    # from a map, so a comparison on names alone calls two different elevens the same when neither has one yet.
    def _ident(p):
        return p.get('player_id') or p.get('name_latin') or p.get('name_ar')

    _prev_names = [_ident(p) for p in ((prev or {}).get('starters') or [])]
    _now_names = [_ident(p) for p in starters]
    _now_formation = text(lu.get('formation'))
    if prev and _prev_names == _now_names and (prev.get('formation') == _now_formation):
        sheet_last_changed = (prev.get('sheet_last_changed_utc') or prev.get('first_seen_utc') or first_seen)
    else:
        sheet_last_changed = _now_iso
    # `first_seen_utc` describes the sheet that is on the screen now, not the club.
    # It resets when a sheet is withdrawn and comes back - which `prev` already gives us, because a side absent from
    # the last build has no `prev` to inherit from. The oldest sighting ever is kept beside it and never reset: the
    # row carries it for a side missing from this build, so a sheet that returns after a withdrawal still has its
    # history, and a screen can tell a two-minute-old sheet from a six-hour-old one.
    first_seen_ever = (ever_prev or (prev or {}).get('first_seen_ever_utc')
                       or (prev or {}).get('first_seen_utc') or first_seen)
    out = {
        'team_name_ar': text((competitor or {}).get('name')),
        'team_id': (competitor or {}).get('id'),
        'status': 'confirmed' if confirmed else 'predicted',
        'status_label_ar': 'مؤكدة' if confirmed else 'متوقعة',
        'status_source_ar': 'مؤكد' if confirmed else 'ليس مؤكد',
        'status_downgraded': status_downgraded,
        'formation': text(lu.get('formation')),
        'has_field_positions': bool(lu.get('hasFieldPositions')),
        'source': '365scores',
        'source_url': None,
        'source_page_url': None,
        'first_seen_utc': first_seen,
        'sheet_last_changed_utc': sheet_last_changed,
        'first_seen_ever_utc': first_seen_ever,
        'sources_seen': ['365scores'],
        'single_source': True,
        'starters': starters,
        'bench': bench,
    }
    # a source that publishes a formation and no positions still gets a pitch, because
    # the card draws from x/y alone and an unplaced starter is served as a column.
    formation_pitch.place(out)
    return out, XI_PARSED


def _xi_state_word(how):
    """The state word without the count, so `by_xi_state` keeps counting states and not sizes."""
    return XI_PARTIAL if partial_count(how) is not None else how


def xi_row_state(h, aw, how_h, how_aw):
    """(state, reason_ar) for one fixture, from its two sides and how each of them was read.

    A page that calls men starting and yields no player is `read_zero`, never `none`: the row has to say that this
    builder failed to read an XI the source published, because "no XI yet" is a wait and this is a defect.
    """
    ph, pa = partial_count(how_h), partial_count(how_aw)
    if h and aw:
        return 'both', None
    if h or aw:
        short = ph if ph is not None else pa
        if short is not None:
            return 'one_side', ONE_SIDE_PARTIAL_AR % short
        return 'one_side', ONE_SIDE_AR
    if ph is not None or pa is not None:
        return 'none', PARTIAL_AR % (ph if ph is not None else pa)
    if XI_READ_ZERO in (how_h, how_aw):
        return XI_READ_ZERO, READ_ZERO_AR
    # this row carries no XI here, and nothing more: `mark_waiting` replaces the sentence for a row whose page was
    # read (with the read time) or that has no page at all. Neither string claims anything about the source.
    return 'none', NO_XI_AR


def side_is_full(side):
    """True when this side carries an eleven: the only thing `both`/`one_side`/`none` were ever meant to say."""
    return len(((side or {}).get('starters')) or []) >= 11


def sides_shape(row):
    """What the row CARRIES: 'both', 'one_side', 'none', or 'partial' when a side has players but not eleven."""
    h, a = side_is_full((row or {}).get('home')), side_is_full((row or {}).get('away'))
    if h and a:
        return 'both'
    if h or a:
        return 'one_side'
    counts = [len((((row or {}).get(s)) or {}).get('starters') or []) for s in ('home', 'away')]
    return 'none' if counts == [0, 0] else 'partial'


# the states that assert a shape. Everything else (read_error, not_read, not_mapped, read_zero) says why the row has
# no XI, and is checked by the other rule instead.
SHAPE_STATES = {'both': 'both', 'confirmed': 'both', 'one_side': 'one_side', 'none': 'none'}


def player_has_position(p):
    """True when this player carries a real x and y inside the pitch the app draws (0-100)."""
    return (isinstance(p.get('x'), (int, float)) and not isinstance(p.get('x'), bool) and 0 <= p.get('x') <= 100
            and isinstance(p.get('y'), (int, float)) and not isinstance(p.get('y'), bool) and 0 <= p.get('y') <= 100)


def restate_states(fixtures):
    """Make every row's `state` and sentence describe what the row carries, not what it carried when it was written.

    Owner 2026-12-16 (parent 18:49 Cairo): "state وreason_ar يتولّدوا من محتوى الصف، مش يتكتبوا جنبه... اللي بيقول
    «التشكيلة لسه ما نزلتش» وصفه فيه ١١ لاعب - ده مش وصف ناقص، ده كلام غلط على الشاشة."

    Measured on the published file of 16:44:45Z: five rows from 2026-12-15 said `none` with «التشكيلة لسه ما نزلتش»
    and carried eleven starters on one side, and one `not_mapped` row carried that same sentence although the reason
    it has no XI is that the fixture never matched a page. Seven rows in a file of 130, and the counter above them
    read 98 for 99 fixtures that carry both sides.

    Owner 2026-12-16 (parent 19:45 Cairo): "باتشك صلّح الكاتب، ومصلحش البيانات المكتوبة قبل كده... الـrestate يبقى
    للعلم زي ما هو للحالة." A carried side is copied out of the published file whole, so a `has_field_positions:
    true` written by the old code travelled with it: the 17:24 run refused on 17 such rows and the published file
    stood still. The flag is now recomputed from the row's own coordinates on every row, carried or read.

    Returns the rows it rewrote, so the run can name them instead of printing a number.
    """
    fixed = []
    for f in fixtures:
        # the flag first, before the state branches below can `continue` past it
        for side_name in ('home', 'away'):
            side = f.get(side_name) or {}
            starters = side.get('starters') or []
            if not starters:
                continue
            # a coordinate outside 0-100 is not a place on the app's pitch, and this builder does not rescale a
            # number it cannot prove the scale of (owner 2026-12-16 22:41). It is cleared; the player keeps his name.
            _cleared = 0
            for p in starters:
                if (p.get('x') is not None or p.get('y') is not None) and not player_has_position(p):
                    p['x'] = None
                    p['y'] = None
                    _cleared += 1
            if _cleared:
                fixed.append((f.get('match_key'), '%s coordinates' % side_name,
                              '%d player(s) outside 0-100 cleared, name kept' % _cleared))
            n_pos = sum(1 for p in starters if player_has_position(p))
            # owner 2026-12-17 11:47: "has_field_positions = any(coord not in (0, 0))" - a side standing on one
            # corner has coordinates and no pitch, and the flag must say it cannot be drawn.
            _spread = any((float(p.get('x')), float(p.get('y'))) != (0.0, 0.0)
                          for p in starters if player_has_position(p))
            want_flag = (n_pos == len(starters)) and _spread
            # only a flag that MOVES is a fix worth naming: `field_positions_n` is new, so counting a side
            # that gains the field and keeps `true` would name 220 sides and bury the 25 that were wrong.
            if side.get('has_field_positions') != want_flag:
                fixed.append((f.get('match_key'), '%s field positions' % side_name,
                              '%s->%s (%d of %d carry x/y)'
                              % (str(side.get('has_field_positions')).lower(), str(want_flag).lower(),
                                 n_pos, len(starters))))
            side['has_field_positions'] = want_flag
            side['field_positions_n'] = n_pos
        shape = sides_shape(f)
        state = f.get('state')
        want = SHAPE_STATES.get(state)
        if want is not None and want != shape and shape != 'partial':
            f['state'] = shape
            f['reason_ar'] = None if shape == 'both' else (ONE_SIDE_AR if shape == 'one_side' else NO_XI_AR)
            fixed.append((f.get('match_key'), state, shape))
            continue
        # an unmatched fixture is not a fixture waiting for a sheet (owner 18:55): its sentence comes from the state
        if state == 'not_mapped' and str(f.get('reason_ar') or '').startswith(NO_LINEUP_AR):
            f['reason_ar'] = not_mapped_reason_ar(f.get('unmapped_reason') or 'unmapped')
            fixed.append((f.get('match_key'), state, 'not_mapped_sentence'))
            continue
        # a row that carries an eleven must never say there is no sheet, whatever word its state uses
        if shape in ('both', 'one_side') and state not in SHAPE_STATES:
            f['state'] = shape
            f['reason_ar'] = None if shape == 'both' else ONE_SIDE_AR
            fixed.append((f.get('match_key'), state, shape))
            continue
    return fixed


def carry_from_prev(base, prev_row, prev_doc, now):
    """Keep the XI the published file already carries when this cycle could not read one.

    Returns the number of sides carried. The row keeps three fields so a consumer can tell an older read from a
    fresh one without guessing: `carried_from` is the published document this XI came from, `carried_read_at` is
    when that XI was actually read, and `carry_cause` is why this cycle has no read of its own. `checked_at` is left
    as this cycle wrote it - the row did not read its page, and saying it did is the defect this field exists to
    prevent.

    The budget is two rows and six hours. A row past either is not carried: it stays as this cycle built it, the
    reason is printed, and the guard refuses the build the way it did before.
    """
    if not prev_row:
        return 0
    if any((base.get(s) or {}).get('starters') for s in ('home', 'away')):
        return 0                     # this row has an XI of its own; there is nothing to carry
    sides = [s for s in ('home', 'away') if (prev_row.get(s) or {}).get('starters')]
    if not sides:
        return 0
    CARRY['eligible'] += 1
    read_at = b365.parse_iso(prev_row.get('checked_at'))
    if read_at is None or (now - read_at) > dt.timedelta(hours=CARRY_MAX_HOURS):
        CARRY['refused_age'] += 1
        return 0
    # Owner 2026-12-16 (parent 16:50 Cairo): "carried <= 25% من المباريات اللي عندها XI". The denominator is the
    # fixtures this build writes, which is the smallest denominator the rule can mean, so the cap is a strict upper
    # bound on the share the parent asked for.
    # A build of fewer than four fixtures carries NOTHING, by design: int(0.25 * 3) is 0, and one carried row of
    # three is the whole document wearing an older read's clothes. Written here because it is a deliberate zero and
    # not an arithmetic accident - the summary line prints "cap 0 rows" on such a build, and a reader who sees that
    # should find this sentence, not work it out.
    if len(CARRY['rows']) >= int(CARRY_MAX_SHARE * CARRY['fixtures']):
        CARRY['refused_share'] += 1
        return 0
    cause = base.get('state')
    for s in sides:
        base[s] = copy.deepcopy(prev_row[s])
    base['state'] = 'both' if all((base.get(s) or {}).get('starters') for s in ('home', 'away')) else 'one_side'
    base['carried_from'] = (prev_doc or {}).get('generated_at')
    base['carried_read_at'] = prev_row.get('checked_at')
    base['carry_cause'] = cause
    base['reason_ar'] = CARRY_AR % read_at.astimezone(CAIRO).strftime('%d/%m الساعة %H:%M')
    CARRY['rows'].append(base.get('match_key'))
    return len(sides)


def measured_competitions(path=COVERAGE_PATH):
    """The competitions whose own listing was read and counted, with the read recorded on the row.

    2026-12-09 19:35: a registry row that says "measured" without saying when, and over how many
    matches, is the same unevidenced claim the label used to make. So an entry without `read_at`, or without an
    integer `listing_matches`, is not a measurement: it is skipped, the competition falls back to "not checked",
    and no row ever claims the source was measured when the file does not show it.
    """
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for e in doc.get('measured') or []:
        if not isinstance(e, dict):
            continue
        comp = e.get('competition_ar')
        n = e.get('listing_matches')
        if not comp or not e.get('read_at') or not isinstance(n, int) or isinstance(n, bool):
            continue
        out[comp] = e
    return out


def count_read_without_xi(base, prev_row, state):
    """How many of this lane's own reads of this fixture's page came back with no XI, this cycle's included.

    The count is carried on the row and incremented only by a build that read the page in that cycle: a row that
    was carried (no read) keeps the number it had, and a row that carries an XI has no count at all. It answers the
    one question a `none` row could not: is the source still empty after 54 looks, or did we look once and stop.

    `checks_without_xi_since` is the read that opened the count, because a count that begins with this field is not
    a count of the row's whole history. A row first seen at 13:00Z whose count reads 1 with a `since` of 22:48Z says
    exactly that: it was looked at once, and the looking started at 22:48Z. When the count is carried, the `since`
    it started at is carried with it; a count inherited from a file written before the field existed keeps no
    `since` rather than borrowing one, so the row states where the counting began and never guesses.
    """
    if state != 'none':
        return 0
    try:
        prev_n = int((prev_row or {}).get('checks_without_xi') or 0)
    except (TypeError, ValueError):
        prev_n = 0
    n = prev_n + 1
    base['checks_without_xi'] = n
    prev_since = (prev_row or {}).get('checks_without_xi_since')
    if prev_n >= 1:
        base['checks_without_xi_since'] = prev_since if isinstance(prev_since, str) and prev_since else None
    else:
        base['checks_without_xi_since'] = base.get('checked_at')
    return n


def mark_waiting(fixtures, now, measured=None):
    """Give every `none` row a `waiting` bool, the reason it is not a sheet, and the read time behind it.

    `waiting` answers one question: will this builder look at this fixture again? It is true when the kickoff is
    still ahead AND this row's own source page was read and carried no starting XI.

    the flag used to be decided by a fact about OUR FILE - does another
    fixture of the same competition in this same file carry an XI - and the sentence that followed it was a fact
    about the SOURCE ("this competition has not been checked at the source yet"). Measured on the published file of
    2026-12-09T23:08Z: all 46 `none` rows carry a `game_365_id`, a live page read of their own (`checked_at` per
    row, `read_mode: live`) and `xi_state: not_published` on both sides. The source was read, once per fixture, and
    the row said nobody had read the competition. The measurement is on the row, so the sentence comes from it.

    The screen is drawn one sentence - `NO_LINEUP_AR` - and nothing else. 2026-12-11: the reader is told whether the
    sheet is there; the read time, the read count and the coverage verdict stay in the row's own fields, where the
    lanes that decide what to read next can use them.

    `waiting_why` keeps its own value per branch so a false is never silent: `kickoff_passed`, `page_not_read`,
    `competition_not_in_listing`, `kickoff_unreadable`, `competition_unknown`.
    """
    measured = measured or {}
    out = {'waiting': 0, 'not_waiting': 0}
    for f in fixtures:
        if f.get('state') != 'none':
            continue
        t = b365.parse_iso(f.get('kickoff_utc'))
        comp = f.get('competition_ar')
        # a page was read for THIS fixture: the read time and how it was obtained are both on the row
        page_read = bool(f.get('checked_at')) and str(f.get('read_mode') or '') in ('live', 'cache')
        if not t:
            why = 'kickoff_unreadable'
        elif not comp:
            why = 'competition_unknown'
        elif page_read:
            verdict = str((measured.get(comp) or {}).get('verdict') or '')
            if verdict == 'listing_does_not_carry_this_competition':
                # the registry's verdict measures the day listing and nothing else, so the row carries the
                # measurement it was drawn from. It is a field, not a sentence: the screen is not told what a
                # day listing carries.
                why = 'source_does_not_cover'
                f['coverage'] = 'source_does_not_cover'
                f['coverage_evidence'] = {
                    'measured_from': 'today_listing',
                    'read_at': (measured.get(comp) or {}).get('read_at'),
                    'listing_matches': (measured.get(comp) or {}).get('listing_matches'),
                }
            else:
                why = None if t > now else 'kickoff_passed'
        else:
            # the registry still separates the two reasons a row has no page, and it never writes a sentence:
            # a competition the day listing does not carry cannot be reached by any build, and a fixture we simply
            # did not get to can. The reader is told the same thing either way.
            why = ('competition_not_in_listing'
                   if str((measured.get(comp) or {}).get('verdict') or '') == 'listing_does_not_carry_this_competition'
                   else 'page_not_read')
        f['waiting'] = why is None
        f['waiting_why'] = why
        # one sentence, whichever branch decided the fields above
        f['reason_ar'] = NO_LINEUP_AR
        out['waiting' if why is None else 'not_waiting'] += 1
    return out


def competition_counts(fixtures, unmapped):
    """Per competition: how many fixtures we carry, how many reached a source page, how many carry an XI.

    "the source does not cover this competition" was being concluded from our own file
    and published as a fact about the source. The evidence belongs beside the conclusion, so the verdict is written
    per competition with the counts that produced it:

      source_covers_with_xi    at least one fixture of it carries an XI
      source_covers_no_xi_yet  at least one fixture reached a source page, none carries an XI yet
      not_mapped               no fixture of it reached a source page at all

    `mapped` counts rows carrying a `game_365_id`: that id is the proof the source carries the match, and it is the
    one fact the listing-based registry in data/lineup_competition_coverage.json does not measure.
    """
    out = {}
    def bucket(comp):
        return out.setdefault(str(comp or 'unknown'), {
            'fixtures': 0, 'mapped': 0, 'with_xi': 0, 'none_read': 0, 'unmapped': 0,
            'last_read_at': None, 'verdict': 'not_mapped'})
    for f in fixtures:
        b = bucket(f.get('competition_ar'))
        b['fixtures'] += 1
        if f.get('game_365_id'):
            b['mapped'] += 1
        if any((f.get(s) or {}).get('starters') for s in ('home', 'away')):
            b['with_xi'] += 1
        if f.get('state') == 'none' and f.get('checked_at'):
            b['none_read'] += 1
        stamp = f.get('checked_at')
        if stamp and (b['last_read_at'] is None or str(stamp) > str(b['last_read_at'])):
            b['last_read_at'] = stamp
    for u in unmapped or []:
        b = bucket(u.get('competition_ar'))
        b['unmapped'] += 1
    for b in out.values():
        if b['with_xi']:
            b['verdict'] = 'source_covers_with_xi'
        elif b['mapped']:
            b['verdict'] = 'source_covers_no_xi_yet'
        else:
            b['verdict'] = 'not_mapped'
    return dict(sorted(out.items()))


ZERO_YIELD_MIN_FIXTURES = 2
ZERO_YIELD_MIN_READS_EACH = 2
ZERO_YIELD_REREAD_HOURS = 6


def zero_yield_competitions(prev_fixtures):
    """{competition: evidence} for a competition the source has never published an XI for.

    Owner 2026-12-15 (parent 14:25 Cairo): «اعمل الحكم على مستوى المسابقة ... `zero_yield` تبقى قيمة معلنة في الملف
    - مش صمت ... إعادة القراية مرة كل ٦ ساعات ... وأول ما مسابقة تطلع من `zero_yield` الحكم يتشال تلقائيًا.»

    Measured the same hour on the published `expected_lineups.json`: 44 of the 70 `none` rows sit in five
    competitions with no XI on any fixture (كأس ملك إسبانيا 16 · الدوري المصري 10 · كأس الكونفيدرالية 8 ·
    دوري أبطال أفريقيا 8 · كأس السوبر السعودي 2), and the 365 page for a finished Egyptian-league match
    (`gameId=4804782`, سموحة × الزمالك) answers with `lineups: []` - so one row's 159 reads could never have found a
    sheet. The verdict is taken from the lane's own reads of the previous document, never from a guess, and it
    disappears the moment one fixture of that competition carries an XI.
    """
    seen = {}
    for f in prev_fixtures or []:
        comp = str((f or {}).get('competition_ar') or '').strip()
        if not comp:
            continue
        e = seen.setdefault(comp, {'fixtures': 0, 'with_xi': 0, 'reads': 0, 'min_reads': None, 'since': None})
        e['fixtures'] += 1
        if str(f.get('state')) in ('both', 'confirmed', 'one_side'):
            e['with_xi'] += 1
        try:
            n = int(f.get('checks_without_xi') or 0)
        except (TypeError, ValueError):
            n = 0
        e['reads'] += n
        e['min_reads'] = n if e['min_reads'] is None else min(e['min_reads'], n)
        s = f.get('checks_without_xi_since')
        if isinstance(s, str) and s and (e['since'] is None or s < e['since']):
            e['since'] = s
    out = {}
    for comp, e in seen.items():
        if (e['with_xi'] == 0 and e['fixtures'] >= ZERO_YIELD_MIN_FIXTURES
                and (e['min_reads'] or 0) >= ZERO_YIELD_MIN_READS_EACH):
            out[comp] = {
                'fixtures': e['fixtures'], 'with_xi': 0, 'reads': e['reads'],
                'reads_each_at_least': e['min_reads'], 'since': e['since'],
                'rule': 'every fixture of this competition was read at least %d times and none carried an XI'
                        % ZERO_YIELD_MIN_READS_EACH,
                'reread_every_hours': ZERO_YIELD_REREAD_HOURS,
            }
    return out


def zero_yield_due(prev_row, now, hours=ZERO_YIELD_REREAD_HOURS):
    """True when a fixture of a zero-yield competition is due its next look.

    The six-hour clock is the whole point of the verdict: a source that publishes nothing for a competition is not
    worth a page every cycle, and it is still worth one look every six hours so that the day it starts publishing is
    the day we notice. A row with no readable `checked_at` is always due - the gate must not be the reason a page is
    never read.
    """
    at = b365.parse_iso((prev_row or {}).get('checked_at'))
    if not at:
        return True
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt.timezone.utc)      # a naive stamp is UTC, which is what checked_at writes
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    return (now - at) > dt.timedelta(hours=hours)


def window_action(t, now, past_hours, keep_hours, days):
    """What the build does with one fixture: `read` it, `carry` the published row, or `skip` it.

    `read`   the kickoff is inside the window the lane reads (from `past_hours` back to `days` ahead)
    `carry`  it kicked off longer ago than `past_hours` but inside `keep_hours`: the row that was published is
             served as it was written, because a sheet on a screen does not stop existing at kickoff
    `skip`   anything else

    before this, `skip` covered every fixture more than two hours past its
    kickoff, and that is where 21 of the 22 fixtures that started in the previous 24 hours went: measured against
    the published file of 2026-12-09T23:08Z, 21 of 22 had no row at all, so the screen had nothing to draw for a
    match that had already kicked off.
    """
    if t is None:
        return 'skip'
    if t > now + dt.timedelta(days=days) or t < now - dt.timedelta(hours=keep_hours):
        return 'skip'
    return 'read' if t >= now - dt.timedelta(hours=past_hours) else 'carry'



def newest_check(doc):
    """The newest `checked_at` across the fixtures, or None when no row carries one.

    Owner 2026-12-17 (parent 10:27 Cairo): this file is built from pages it reads, and it published no read stamp at
    all - so `scripts/guard_read_at.py` answered "no read" for a file built by reading, and no freshness guard could
    ever watch it. `checked_at` is when each row's page was read; the newest of them is when this document last read
    its source. Nothing is invented: a document whose rows carry no check writes no stamp and the guard stays red.
    """
    newest = None
    for row in doc.get('fixtures') or []:
        if not isinstance(row, dict):
            continue
        at = row.get('checked_at')
        if isinstance(at, str) and at and (newest is None or at > newest):
            newest = at
    return newest


def report_partial_sheets(doc):
    """Say every short side out loud, and fail only when the source itself has gone short.

    Owner 2026-12-15 (parent, this lane): a side with fewer than eleven named starters is not a team sheet, and
    `side()` already refuses to publish one - measured on a build of 2026-12-15 21:28Z: three sides went out as
    `both` with 3, 5 and 1 starters, and after the rule landed the same build carried `partial_sheet: 3` in
    `by_xi_state` with no short side in the document. The bad data is gone before this runs, so a guard here has
    nothing left to stop.

    A guard that stops the publish to prevent one bad row is the failure this repo keeps paying for: `mbcشاهد` and
    `match_channels.json` both stood still for hours behind a check that refused instead of warned. So a short side
    is a `::warning::` and a number in `counts.partial_sheets`, and the file publishes.

    The run fails on one condition only: more than a quarter of the sides the source confirmed are short. That is
    not one bad row - that is the source's own shape breaking, and a document built on it is not worth publishing.
    """
    counts = (doc or {}).get('counts') or {}
    partial = counts.get('partial_sheets') or 0
    confirmed = counts.get('sides_confirmed') or 0
    for f in (doc or {}).get('fixtures') or []:
        for s in ('home', 'away'):
            side = f.get(s) or {}
            n = len(side.get('starters') or [])
            if 0 < n < 11:
                print('::warning::expected_lineups: %s %s carries %d starter(s) as %r - not published as a sheet'
                      % (f.get('match_key'), s, n, side.get('status')))
    if not partial:
        return
    share = (partial / float(confirmed)) if confirmed else 1.0
    print('::warning::expected_lineups: %d partial side(s) of %d confirmed side(s) (%.0f%%); ceiling %.0f%%'
          % (partial, confirmed, share * 100, PARTIAL_CEILING_SHARE * 100))
    if share > PARTIAL_CEILING_SHARE:
        # Owner 2026-12-16 (parent 15:44 Cairo): "SystemExit يتشال. نهائيًا." A ceiling that stops the publish is the
        # same 8-hour freeze it was written to prevent - and today it did exactly that: the 13:43Z run carried 6
        # short sides of 10 confirmed ones (60%), raised here, and `expected_lineups.json` stayed at 09:28:37Z while
        # a fixture kicked off at 14:30Z. A share over ten rows is not a shape; it is ten rows. The short sides are
        # already dropped before this runs, so the document that publishes carries no sheet it cannot draw, and the
        # number is in `counts.partial_sheets` for whoever wants to read the source's quality.
        print('::warning::expected_lineups: %d of %d confirmed sides are short of eleven (%.0f%%, over the %.0f%% '
              'ceiling) - the file publishes without them and `counts.partial_sheets` says so'
              % (partial, confirmed, share * 100, PARTIAL_CEILING_SHARE * 100))
    return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    # The default is a scratch path, not the repository: an output that lands in the tree by default
    # dirties it for every caller who does not name one, and a run that writes where it was not asked
    # looks exactly like a run that published (parent 2026-12-13). The lane names the path it publishes.
    ap.add_argument('--out', default=os.path.join(tempfile.gettempdir(), 'expected_lineups.json'))
    ap.add_argument('--crosswalk', default=os.path.join(ROOT, 'ys_365_crosswalk.json'))
    ap.add_argument('--days', type=int, default=3, help='days ahead of today (Cairo) to read')
    ap.add_argument('--past-hours', type=int, default=2, help='how far back a fixture is still worth reading')
    # a row that has been published is served while the centre still carries
    # the match, whether or not it carries an XI. Measured on the file of 2026-12-09T23:08Z: 21 of the 22 fixtures
    # that kicked off in the previous 24 hours had no row at all, because the loop dropped every fixture the moment
    # it was two hours old - so a match that started while its page still showed no XI lost its row for good, and a
    # match whose sheet was read kept it only if the next build happened to run inside those two hours.
    ap.add_argument('--keep-hours', type=int, default=24,
                    help='how long a published row stays after kickoff, carried as it was written (never re-read)')
    ap.add_argument("--limit", type=int, default=200, help="hard cap on game PAGES fetched in one run - not a cap on fixtures; a fixture is a row and this number never removes one")
    ap.add_argument('--refresh', action='store_true')
    ap.add_argument('--stamp', default=None)
    a = ap.parse_args()

    centre = load(a.centre)
    prev_doc = {}
    try:
        prev_doc = load(a.out)
    except (OSError, ValueError):
        pass
    prev = {f.get('match_key'): f for f in (prev_doc.get('fixtures') or []) if f.get('match_key')}
    # the verdict a competition carries into this build, taken from the reads the previous document records
    zero_yield = zero_yield_competitions(prev_doc.get('fixtures') or [])
    if zero_yield:
        print('zero_yield: %d competition(s) the source has never published an XI for: %s'
              % (len(zero_yield), ', '.join('%s (%d/%d read, %d reads)'
                                            % (c, v['with_xi'], v['fixtures'], v['reads'])
                                            for c, v in sorted(zero_yield.items()))))
    cross = {p.get('ys_id'): p.get('c365') for p in (load(a.crosswalk).get('pairs') or []) if p.get('ys_id')}
    aliases = unmapped_coverage.load_aliases()

    now = b365.parse_iso(a.stamp) if a.stamp else dt.datetime.now(dt.timezone.utc)

    fixtures, unmapped = [], []
    # the competition gates inside fixture_match run only when a caller
    # supplies the registry, and this builder does not, so they are dormant here. Counting every evaluation is what
    # makes that visible: a published zero says the gate is asleep, not that it is working.
    b365.fixture_match.reset_gate_stats()
    days = {}
    # a day whose listing fetch raised: the empty list in `days` is a failed read, not a source that carries nothing.
    unread_days = set()
    fetched = 0
    # a day whose fixture has just started or is about to start is read every
    # cycle; any other day keeps the six hours. The listing is where a fixture is found at all, so a listing older
    # than the last cycle is how a match that is still in the window comes out unmapped.
    near_days = set()
    for _r in centre.get('matches') or []:
        _t = b365.parse_iso(_r.get('kickoff_utc'))
        if not _t:
            continue
        _d = (_t - now).total_seconds()
        if -listing_ttl.BACK_HOURS * 3600 <= _d <= listing_ttl.AHEAD_HOURS * 3600:
            near_days.add(cairo_day(_r.get('kickoff_utc')))
    # the keys the published file carries, so a row that falls out by the keep-hours rule is declared by name
    # instead of vanishing (owner 2026-12-17, parent 07:16 EET)
    try:
        with open(a.out, encoding='utf-8') as _pf:
            _published_keys = {x.get('match_key') for x in (json.load(_pf).get('fixtures') or [])}
    except (OSError, ValueError):
        _published_keys = set()
    for row in centre.get('matches') or []:
        # the denominator the carry share is taken over: every fixture this build writes a row for, counted as it
        # walks them. A cap whose denominator arrives after the cap has to be applied cannot be applied at all.
        CARRY['fixtures'] += 1
        t = b365.parse_iso(row.get('kickoff_utc'))
        action = window_action(t, now, a.past_hours, a.keep_hours, a.days)
        if action == 'skip':
            # Owner 2026-12-17 (parent 07:16 EET): a row that leaves because the keep-hours rule ran out is a
            # decision, and until now it left silently - the content guard read it as a deletion of published work
            # and refused every push (run #2545: 10 rows, all 2026-12-15). The line below is the declaration the
            # guard already understands (`removed: <path> <key>`, guard_content_not_lost.py:405); it is printed for
            # the rows the published file actually carried, never for a row that was never published.
            if row.get('match_key') in _published_keys:
                print('removed: expected_lineups.json %s' % row.get('match_key'))
                print('  why: past keep-hours %dh since %s' % (a.keep_hours, row.get('kickoff_utc')))
            continue
        key = row.get('match_key')
        _prev = prev.get(key) or {}
        # 2026-12-15 (parent 14:25 Cairo): a competition the source has never published an XI for is looked at once
        # every six hours instead of every cycle. The row is carried with the read it already has, and it says why.
        _comp = str(row.get('competition_ar') or '').strip()
        if _comp in zero_yield and _prev and not zero_yield_due(_prev, now):
            row_out = dict(_prev)
            row_out['zero_yield'] = True
            row_out['game_id_source'] = 'previous_build'
            fixtures.append(row_out)
            continue
        # Past the read window the row is carried exactly as it was published: same state, same sides, same
        # `checked_at`. Re-reading it would cost a page for a match whose sheet cannot change any more, and
        # re-stamping it would make an old read look like this cycle's.
        if action == 'carry':
            if _prev:
                # carried as it was published, except for one field that was never the rule it claimed to be
                row_out = dict(_prev)
                row_out['resolved_by'] = carried_rule(_prev)
                row_out['game_id_source'] = 'previous_build'
                fixtures.append(row_out)
                continue
            # a fixture that kicked off before this lane published a row has nothing to carry, and dropping it
            # published nothing at all about a match the reader can open. Measured on the file of 2026-12-10T22:33Z:
            # 2026-12-10|14:45|ys:205687|ys:550433 (Saudi, finished 3-1) had no row because it entered the centre
            # after its kickoff. It is read now, inside the same keep window that would have carried it.
            print('::error::lineups late row: %s kicked off %s with no published row; reading it'
                  % (key, row.get('kickoff_utc')))
        day = cairo_day(row.get('kickoff_utc'))
        if day not in days:
            ds = '%s/%s/%s' % (day[8:10], day[5:7], day[0:4])
            try:
                days[day] = b365.get_json(b365.ALLSCORES % (ds, ds), 'day_%s.json' % day,
                                        a.refresh or day in near_days).get('games') or []
            except Exception as e:  # a source that will not answer is a state, not a crash
                days[day] = []
                unread_days.add(day)
                print('listing %s failed: %s' % (day, e), file=sys.stderr)
        game, why, ev = b365.pick_game(row, days.get(day) or [], cross)
        base = {'match_key': key, 'kickoff_utc': row.get('kickoff_utc'),
                'competition_ar': text(row.get('competition_ar')),
                'home_name_ar': text(row.get('home_ar')), 'away_name_ar': text(row.get('away_ar'))}
        # the day listing drops a game once the match is over, so a builder
        # that re-resolves every cycle loses the fixture - and its XI - the moment the listing moves on. A match the
        # published document already carries with a lineup keeps the game id that produced it and is not resolved
        # again. Only the published document is evidence: a row that is not there goes back through resolve.
        # the published document already carries this fixture: its game id is carried, and a sheet is not resolved
        # a second time.
        if lineup_carry.carried(_prev):
            resolved, how = {'id': _prev['game_365_id']}, carried_rule(_prev)
            carried_id = True
        else:
            resolved, how = resolve(row, days.get(day) or [], cross)
            carried_id = False
        if not resolved:
            # the reason the matcher gives is one sentence over three
            # different owners - an alias the matcher can learn, a kickoff we disagree about, and a competition the
            # source does not carry at all. The classification is made against the same day listing that was
            # refused, and it carries the source's own names and kickoff so the row can be checked without the day.
            cov = unmapped_coverage.classify(row, days.get(day) or [], aliases,
                                            listing_read=day not in unread_days)
            reason = _reason_class(how, cov.get('coverage'))
            unmapped.append(dict(base, home_ar=row.get('home_ar'), away_ar=row.get('away_ar'),
                                 reason=reason, detail=how, **cov))
            # The fixture still gets a row. a fixture with no sheet has to say there is no
            # sheet yet; it must never read as "there are no lineups today". A reader that only sees it missing from
            # this file cannot tell the two apart.
            # checked_at means "a page was read at this time" and nothing else. A row
            # with no source page was never read, so it carries no read time - the state and the reason already say
            # why. Stamping the build clock here made 7 unread rows look read in every freshness count.
            fixtures.append(dict(base, state='not_mapped', checked_at=None, source_has_lineups=None,
                                 reason_ar=not_mapped_reason_ar(reason),
                                 resolved_by=None, home=None, away=None))
            continue
        game = resolved
        gid = game.get('id')
        if game.get('_kickoff_differs'):
            # the fixture is identified by its two teams and its day; the minute is a disagreement to record, and
            # the row keeps both readings instead of dropping the match.
            # Pipeline parent 2026-12-10 (0226): `True` is a flag that says a disagreement happened and nothing
            # about it - the same shape defect as the three this file's siblings carried. The record is the two
            # readings below, so the conflict names the one it refused and the time it kept.
            base['kickoff_sources'] = kickoff_conflict_sources(row, game['_kickoff_differs'], day, now)
            base['kickoff_conflict'] = {'rejected_reading': base['kickoff_sources'][-1],
                                        'why': 'the_day_listing_states_another_minute',
                                        'kept_time_utc': game['_kickoff_differs'][0]}
            base['kickoff_mismatch_minutes'] = kickoff_mismatch_minutes(game['_kickoff_differs'])
        if game.get('_weak_name'):
            # recorded, never acted on. The verdict is unchanged and no screen
            # reads this - it is here so the count lives in the published data instead of in a local sweep.
            base['weak_name_sides'] = game['_weak_name']
        # `resolved_by` is the rule that resolved the fixture to a game, and nothing else. A game id reused from the
        # previous document is not a rule, so it is recorded in `game_id_source` instead: on the published file of
        # 2026-12-09T23:08Z every one of the 97 rows with a game id said `carried_from_previous_build`, so the
        # buckets the resolver writes were invisible in the data and no reader could say what the crosswalk bought.
        base.update({'game_365_id': gid, 'match_score': None, 'resolved_by': how,
                     'game_id_source': 'previous_build' if carried_id else 'matched_this_build',
                     'competition_match': {'source_competition': game.get('competitionDisplayName'),
                                           'ours': row.get('competition_ar')},
                     'competition_note': game.get('_competition_differs')})
        if fetched >= a.limit:
            base.update({'state': 'not_read', 'checked_at': None, 'source_has_lineups': None,
                         'reason_ar': 'لم تُقرأ هذه المباراة في هذه الدورة: بلغ القارئ حده الأقصى',
                         'home': None, 'away': None})
            fixtures.append(base)
            continue
        try:
            page, read_at, read_mode = read_game_page(gid, t, now, a.refresh)
        except Exception as e:
            # the page was asked for and the read failed: that is an attempt, not a read, so the attempt time is
            # kept in its own field and checked_at stays empty.
            base.update({'state': 'read_error', 'checked_at': None, 'attempted_at': now.isoformat(),
                         'source_has_lineups': None,
                         'reason_ar': 'تعذر قراءة صفحة المصدر', 'error': str(e)[:200],
                         'home': None, 'away': None})
            # 2026-12-10: a page that would not open is the case that froze the file - one row, 5.9 hours. The
            # published XI is kept, marked as an older read, while the budget allows it.
            carry_from_prev(base, prev.get(key), prev_doc, now)
            fixtures.append(base)
            continue
        if read_mode == 'live':
            fetched += 1
        g = page.get('game') or {}
        members = g.get('members') or []
        p = prev.get(key) or {}
        ever_prev = p.get('first_seen_ever') or {}
        h, how_h = side(g.get('homeCompetitor'), members, p.get('home'), ever_prev.get('home'),
                        kickoff=t, read_at=read_at)
        aw, how_aw = side(g.get('awayCompetitor'), members, p.get('away'), ever_prev.get('away'),
                          kickoff=t, read_at=read_at)
        # the row remembers the oldest sighting of each side even for a side missing from this build, so a sheet that
        # comes back after being withdrawn does not lose it
        base['first_seen_ever'] = {s: ((h if s == 'home' else aw) or {}).get('first_seen_ever_utc') or ever_prev.get(s)
                                   for s in ('home', 'away')}
        for s in (h, aw):
            if s:
                s['source_url'] = GAME % gid
        state, reason_ar = xi_row_state(h, aw, how_h, how_aw)
        base.update({'state': state, 'checked_at': read_at.isoformat(), 'read_mode': read_mode,
                     'source_has_lineups': bool(g.get('hasLineups')),
                     'xi_state': {'home': _xi_state_word(how_h), 'away': _xi_state_word(how_aw)},
                     'reason_ar': reason_ar,
                     'home': h, 'away': aw})
        _short = {s: partial_count(v) for s, v in (('home', how_h), ('away', how_aw))
                  if partial_count(v) is not None}
        if _short:
            base['partial_sides'] = _short
        # this build read the page: count it, so a row that stays empty says how many looks it has had
        count_read_without_xi(base, p, state)
        # the page opened and carried no XI this time: keep the one that was published, marked as an older read
        carry_from_prev(base, p, prev_doc, now)
        fixtures.append(base)

    # the SofaScore pass fills a side only where 365 published no XI, and the
    # file the app reads never had it. The payload is a data file written by the browser pass; this build only reads it.
    import sofascore_overlay
    _ss, _ss_status, _ss_age = sofascore_overlay.load_payload(os.path.join(ROOT, sofascore_overlay.PAYLOAD_PATH), now)
    _ss_ever = {(k, sd): ((r.get('first_seen_ever') or {}).get(sd)) for k, r in prev.items() for sd in ('home', 'away')}
    # the Arabic name of a Latin-sourced player comes from 365, by his 365 id: the crosswalk is the link, and a
    # player it does not hold keeps his Latin name instead of the sheet's transliteration (player_id_365.py).
    import player_id_365  # noqa: PLC0415
    ss_summary = sofascore_overlay.apply(fixtures, _ss, _ss_status, _ss_age, _ss_ever,
                                         crosswalk=player_id_365.load())
    print('sofascore overlay: %s' % json.dumps(ss_summary, ensure_ascii=False))
    _drawn = place_overlay_sides(fixtures)
    if _drawn:
        print('placed %d overlay sides on a pitch drawn from their formation; line stays null on them' % _drawn)
    # the line a player stands on, written here rather than counted on the
    # screen from the four position codes, because a four-line formation cannot come out of four buckets. It runs
    # after the overlay, so a side the overlay added is covered by the same rule and gets None instead of a guess.
    _with_line, _without_line = attach_lines(fixtures)
    print('lines: %d sides with a line, %d without' % (_with_line, _without_line))
    # the row structure a screen draws, from the same `line`: after attach_lines, so the two can never disagree
    _with_rows, _without_rows = attach_rows(fixtures)
    print('rows: %d sides with rows, %d sides with an eleven and none' % (_with_rows, _without_rows))
    # One line, not one per row: eight warnings a build is how a red run stops being read. Owner 2026-12-16
    # (parent 16:50 Cairo): "الـ8 دول بيدرّبوا الناس على تجاهل الأحمر".
    if CARRY['eligible'] and (CARRY['rows'] or CARRY['refused_share'] or CARRY['refused_age']):
        print('::warning::lineups carry: carried %d of %d eligible; %d stayed as built (cap %d rows = %.0f%% of %d '
              'fixtures, %dh age)%s'
              % (len(CARRY['rows']), CARRY['eligible'],
                 CARRY['refused_share'] + CARRY['refused_age'],
                 int(CARRY_MAX_SHARE * CARRY['fixtures']), CARRY_MAX_SHARE * 100, CARRY['fixtures'], CARRY_MAX_HOURS,
                 (': ' + ', '.join(CARRY['rows'])) if CARRY['rows'] else ''))
    waiting_counts = mark_waiting(fixtures, now, measured_competitions())
    for _f in fixtures:
        if str(_f.get('competition_ar') or '').strip() in zero_yield:
            # the row says the source does not publish, instead of a bare `none` that reads as the lane's failure
            _f['zero_yield'] = True
        else:
            _f.pop('zero_yield', None)
    _restated = restate_states(fixtures)
    if _restated:
        print('::warning::expected_lineups: %d row(s) had a state, a sentence or a positions flag that did not match '
              'what the row carries; rewritten from the row: %s'
              % (len(_restated), ', '.join('%s %s->%s' % r for r in _restated)))
    sides = [s for f in fixtures for s in (f.get('home'), f.get('away')) if s]
    starters = [p for s in sides for p in s.get('starters') or []]
    benches = [len(s.get('bench') or []) for s in sides]
    doc = {
        'schema': SCHEMA,
        'generated_at': now.isoformat(),
        'note': ('Predicted and confirmed XIs read from 365scores for the fixtures in match_center.json inside the '
                 'window. A fixture the day listing could not resolve is listed under unmapped with its reason; a '
                 'fixture whose game carries no XI is state none with reason_ar, never an empty array; that reason '
                 'carries `checks_without_xi`, how many of this lane\'s reads of the fixture\'s own page came back '
                 'with no XI, so an empty row says whether it was looked at once or fifty times, and '
                 '`checks_without_xi_since`, the read that opened that count, because a count that starts with this '
                 'field is not a count of the row\'s whole history. lineup stays '
                 'announced-only in the shards, so a predicted XI rides in `predicted` and never renders as a team '
                 'sheet.'),
        'source': {'primary': '365scores', 'endpoint': 'webws.365scores.com/web/game/', 'lang': 'ar (langId=27)'},
        'counts': {
            'fixtures': len(fixtures),
            'mapped_to_source': len(fixtures) - len([f for f in fixtures if f.get('state') == 'not_read']),
            # counted from the sides the row carries, not from the word in `state`: on the file of 16:44:45Z this
            # said 98 while 99 fixtures carried both sides, because one of them said `confirmed` (owner 18:49).
            'both_sides': sum(1 for f in fixtures if sides_shape(f) == 'both'),
            'one_side': sum(1 for f in fixtures if f.get('state') == 'one_side'),
            'none': sum(1 for f in fixtures if f.get('state') == 'none'),
            'read_zero': sum(1 for f in fixtures if f.get('state') == 'read_zero'),
            # of the `none` rows: how many are a wait and how many are not (waiting_why says why on each row)
            'none_waiting': waiting_counts,
            # 2026-12-15 (parent 14:25 Cairo): a competition the source has never published an XI for, with the
            # evidence it was judged on. A declared value, not silence.
            'zero_yield': zero_yield,
            'sofascore': ss_summary,
            # a number per source, so "two sides came from the payload" is
            # readable in the file's own counts instead of only fixture by fixture.
            'by_source': by_source_counts(sides),
            # How many SIDES landed in each of the three states, so an empty parse cannot hide inside `none`.
            'by_xi_state': dict(sorted(_bucket(
                [{'state': v} for f in fixtures for v in (f.get('xi_state') or {}).values()], 'state').items())),
            'unmapped': len(unmapped),
            'competition_gate': b365.fixture_match.gate_stats(),
            'unmapped_by_reason': dict(sorted(_bucket(unmapped).items())),
            'unmapped_by_coverage': dict(sorted(_bucket(unmapped, 'coverage').items())),
            'resolved_by': dict(sorted(_bucket(fixtures, 'resolved_by').items())),
            # per competition: the evidence behind every sentence this file writes about a competition, so the
            # claim and the count that produced it travel together
            'competitions': competition_counts(fixtures, unmapped),
            # 2026-12-15 (parent, this lane): a published side that is not eleven players is a defect this file
            # refuses to write (refuse_partial_sheets below). The counter is here so the refusal is also a number.
            'partial_sheets': sum(1 for f in fixtures for v in (f.get('xi_state') or {}).values()
                                  if str(v) == XI_PARTIAL),
            'sides_predicted': sum(1 for s in sides if s.get('status') == 'predicted'),
            'sides_confirmed': sum(1 for s in sides if s.get('status') == 'confirmed'),
        },
        'fill': {
            'starter_slots': len(starters),
            'photo': sum(1 for p in starters if p.get('photo')),
            'name_ar': sum(1 for p in starters if p.get('name_ar')),
            'position': sum(1 for p in starters if p.get('position')),
            'shirt_number': sum(1 for p in starters if p.get('shirt_number') is not None),
            'bench_sides': sum(1 for n in benches if n),
            'bench_min': min(benches) if benches else 0,
            'bench_max': max(benches) if benches else 0,
        },
        'fixtures': fixtures,
        'unmapped': unmapped,
    }
    # 2026-12-08: 30 of these fixtures were keyed by team name; the centre records each of those keys on the row
    # it moved, so they are rekeyed onto its key space and counted. Four were already in the file under the
    # centre's key and merge into it, the canonical row winning.
    import centre_legacy_map as clm
    doc['fixtures'], doc['rekey'], doc['key_map'] = clm.apply_to_doc(
        doc['fixtures'], centre.get('matches') or [], id_fields=('game_365_id',))
    # 2026-12-09 00:09 Cairo: the eleven are stored in display order (goalkeeper first), and every player
    # without a photo carries the fallback the screen draws instead. Measured on the 2026-12-08 22:00Z write: 120
    # of 130 sides were out of order, including both sides of 2026-12-09|20:00|ys:9825|ys:8633 with the goalkeeper
    # last. This is the document the app reads for a predicted XI, so the order has to be right here, not downstream.
    import lineup_order
    _seen, _reordered, _nophoto = lineup_order.normalise(doc['fixtures'])
    print('display order: %d sides, %d reordered; players without a photo: %d' % (_seen, _reordered, _nophoto))
    report_partial_sheets(doc)
    # the read this document is built on, so a freshness guard can measure it (owner 2026-12-17)
    _read = newest_check(doc)
    if _read:
        doc['last_read_utc'] = _read
    with open(a.out, 'w', encoding='utf-8') as f:
        feed_stamp.stamp_generated(doc)
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps({'out': a.out, 'counts': doc['counts'], 'fill': doc['fill'],
                      'unmapped_reasons': sorted({u['reason'] for u in unmapped})}, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
