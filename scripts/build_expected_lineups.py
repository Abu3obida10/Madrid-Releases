#!/usr/bin/env python3
"""Write expected_lineups.json: the predicted-XI source the lineup shards read.

Owner 2026-12-07 (parent): the day shards read a predicted XI from expected_lineups.json and nothing in this repo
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
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import backfill_scores as b365  # noqa: E402  (get_json, pick_game, ALLSCORES, C365, parse helpers)
import formation_pitch  # noqa: E402
import lineup_carry  # noqa: E402  a resolved match keeps its game id
import listing_ttl  # noqa: E402  how long a day's listing may be reused

GAME = 'https://webws.365scores.com/web/game/?' + b365.C365 + '&gameId=%s'
SCHEMA = 'expected-lineups/1'
POSITION = {1: ('GK', 'حارس مرمى'), 2: ('DF', 'الدفاع'), 3: ('MF', 'الوسط'), 4: ('FW', 'الهجوم')}
PHOTO = 'https://imagecache.365scores.com/image/upload/v%s/Athletes/%s'
NO_XI_AR = 'المصدر لا يحمل تشكيلة متوقعة لهذه المباراة'
ALIAS_PATH = os.path.join(ROOT, 'data', 'team_spellings_365.json')
ALIASES = {}
try:
    ALIASES = {k: v for k, v in (json.load(open(ALIAS_PATH, encoding='utf-8')).get('aliases') or {}).items() if k and v}
except (OSError, ValueError):
    ALIASES = {}

# How a fixture was resolved to a game, in the order the resolver tries. Recorded on every fixture, so a reader can
# tell an exact id pair from a name that merely looked close, and so the next person can see which rule carried the
# day. Owner 2026-12-07 (parent): 32 unmapped against 44 resolved is not a tail, so the buckets have to be visible.
BY_PAIR_ANY_TIME = 'crosswalk_pair_any_time'      # both ys ids resolve and one game in the day carries that pair
BY_PAIR_AT_KICKOFF = 'crosswalk_pair_at_kickoff'  # the same, and the kickoff also agrees
BY_NAMES_AT_KICKOFF = 'names_at_kickoff'          # both names agree at that minute and the competition agrees
BY_NAMES_COMP_OFF = 'names_at_kickoff_competition_differs'  # unique, strong names at that minute, other league label
BY_ONE_SIDE_AT_KICKOFF = 'one_side_at_kickoff_in_same_competition'  # one name agrees, one minute, one league candidate
BY_NAMES_SAME_DAY = 'names_same_day_kickoff_differs'  # both teams agree on the day, the source lists another minute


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
        return g, BY_NAMES_AT_KICKOFF
    if not t:
        return None, why
    near = []
    for g in games:
        gu = b365.game_utc(g)
        if not gu or abs((gu - t).total_seconds()) > b365.KICK_WINDOW_MIN * 60:
            continue
        hn = (g.get('homeCompetitor') or {}).get('name')
        an = (g.get('awayCompetitor') or {}).get('name')
        straight = min(sim(row.get('home_ar'), hn), sim(row.get('away_ar'), an))
        crossed = min(sim(row.get('home_ar'), an), sim(row.get('away_ar'), hn))
        raw = max(min(b365.team_sim(row.get('home_ar'), hn), b365.team_sim(row.get('away_ar'), an)),
                  min(b365.team_sim(row.get('home_ar'), an), b365.team_sim(row.get('away_ar'), hn)))
        near.append((max(straight, crossed), raw, g))
    # An alias lifts a pair to 1.0, which can make two games at the same minute look equally good (a club's senior
    # side and its youth side both print the senior name). The raw spelling similarity breaks that tie, so an alias
    # can rescue a fixture but never steal it from a game whose own names agree better.
    near.sort(key=lambda x: (-x[0], -x[1]))
    if near and near[0][0] >= 0.90 and (
            len(near) == 1 or near[0][0] - near[1][0] >= b365.NAME_MARGIN
            or near[0][1] - near[1][1] >= b365.NAME_MARGIN):
        g = dict(near[0][2])
        g['_competition_differs'] = (row.get('competition_ar'), g.get('competitionDisplayName'))
        return g, BY_NAMES_COMP_OFF
    # One side spelled the way the source spells it, the other spelled differently (مالقا against مالاجا,
    # تراکتورسازي against تراكتور), and exactly one game at that minute plays in a competition that agrees.
    # A single name is not evidence on its own; a single name plus the minute plus the league, with no second
    # candidate, is. Two games at that minute in that league stay unresolved, because then it is a guess.
    same_comp = []
    for score, raw, g in near:
        ok, _ = b365.competition_agrees(row.get('competition_ar'), g.get('competitionDisplayName'))
        if not ok:
            continue
        hn = (g.get('homeCompetitor') or {}).get('name')
        an = (g.get('awayCompetitor') or {}).get('name')
        side = max(sim(row.get('home_ar'), hn), sim(row.get('away_ar'), an),
                   sim(row.get('home_ar'), an), sim(row.get('away_ar'), hn))
        raw_side = max(b365.team_sim(row.get('home_ar'), hn), b365.team_sim(row.get('away_ar'), an),
                       b365.team_sim(row.get('home_ar'), an), b365.team_sim(row.get('away_ar'), hn))
        same_comp.append((side, raw_side, g))
    same_comp.sort(key=lambda x: (-x[0], -x[1]))
    if len(same_comp) == 1 and same_comp[0][0] >= 0.85:
        return same_comp[0][2], BY_ONE_SIDE_AT_KICKOFF
    # Owner 2026-12-08 (parent 12:13): identity is the two teams and the day; the kickoff is an attribute of the
    # fixture, not part of its identity. Every rule above asks for the minute, so a source that lists the same two
    # clubs on the same day at another hour resolved to nothing at all - Rayo Vallecano v Athletic Club read 19:00Z
    # on ys and 20:00Z on 365, one dissenting source, and the fixture lost its XI over a 60-minute gap while both
    # names agreed perfectly. A time disagreement is something to record on the row, not a reason to drop a match
    # that the teams and the day both identify. It runs last, so every rule that has a minute to agree on still wins,
    # and it demands both names at 0.95 with one clear candidate so it cannot pair two different fixtures.
    same_day = []
    for g in games:
        gu = b365.game_utc(g)
        if not gu:
            continue
        if cairo_day(gu.isoformat()) != cairo_day(str(row.get('kickoff_utc') or '')):
            continue
        hn = (g.get('homeCompetitor') or {}).get('name')
        an = (g.get('awayCompetitor') or {}).get('name')
        lifted = max(min(sim(row.get('home_ar'), hn), sim(row.get('away_ar'), an)),
                     min(sim(row.get('home_ar'), an), sim(row.get('away_ar'), hn)))
        raw = max(min(b365.team_sim(row.get('home_ar'), hn), b365.team_sim(row.get('away_ar'), an)),
                  min(b365.team_sim(row.get('home_ar'), an), b365.team_sim(row.get('away_ar'), hn)))
        if lifted >= 0.95:
            same_day.append((lifted, raw, gu, g))
    same_day.sort(key=lambda x: (-x[0], -x[1]))
    if same_day and (len(same_day) == 1 or same_day[0][0] - same_day[1][0] >= b365.NAME_MARGIN
                     or same_day[0][1] - same_day[1][1] >= b365.NAME_MARGIN):
        g = dict(same_day[0][3])
        g['_kickoff_differs'] = (row.get('kickoff_utc'), same_day[0][2].isoformat().replace('+00:00', 'Z'),
                                 same_day[0][0])
        return g, BY_NAMES_SAME_DAY
    return None, why


# Arabic orthographic folding, for COMPARISON ONLY. Owner 2026-12-07 (parent): fold one way, and never publish the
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
    """The comparison form of a name. Never written to a file."""
    t = str(s or '').translate(FOLD).translate(TASHKEEL)
    t = t.replace('\u0640', '')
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

    Owner 2026-12-08 (parent 12:13): the row that keeps its XI says on itself that the two sources disagree about the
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


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _reason_class(detail):
    """A coarse bucket for an unmapped fixture, from the matcher's own words. Published per run."""
    d = str(detail or '')
    if 'within' in d and 'listing' in d:
        return 'no_game_near_kickoff'
    if 'both names matching' in d:
        return 'names_disagree_at_kickoff'
    if 'plays in' in d:
        return 'competition_differs'
    if 'equally well' in d:
        return 'two_candidates'
    return 'unresolved'


def _bucket(rows, field='reason'):
    """Rows counted by one field, so a run publishes its own coverage instead of leaving it to be discovered."""
    counts = {}
    for r in rows:
        k = str(r.get(field) or 'unknown')
        counts[k] = counts.get(k, 0) + 1
    return counts


def cairo_day(iso):
    t = b365.parse_iso(iso)
    return (t + dt.timedelta(hours=2)).strftime('%Y-%m-%d') if t else None


def yard_coords(m):
    """The pitch position 365scores sends with a lineup member, or (None, None) when the page carries none.

    Owner 2026-12-08 (parent): the page already carries `yardFormation` - `fieldSide` is the width, `fieldLine` the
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


def player(m, photo_by_id):
    pos = POSITION.get((m.get('position') or {}).get('id'))
    if not pos:
        return None
    a = photo_by_id.get(m.get('id')) or {}
    x, y = yard_coords(m)
    return {
        'player_id': m.get('id'),
        'name_ar': a.get('name'),
        'name_latin': None,
        'name_ar_source': '365scores',
        'position': pos[0],
        'position_ar': pos[1],
        # Owner 2026-12-09 00:54 Cairo (parent): 365 answers jerseyNumber 0 when it does not know the number,
        # and 0 is not a shirt number - it is a "not known" written as if it were a fact. The published file
        # carried 117 such rows on 2026-12-09 (107 of them bench players), and the fill count below read them
        # as known. null is the only "not known" this document carries.
        'shirt_number': a.get('jerseyNumber') or None,
        'photo': (PHOTO % (a.get('imageVersion'), a.get('athleteId'))) if a.get('athleteId') else None,
        'x': x,
        'y': y,
    }


def side(competitor, members, prev):
    """One side's XI from the game page, or None when the source carries no XI for it."""
    lu = (competitor or {}).get('lineups') or {}
    rows = lu.get('members') or []
    photo_by_id = {m.get('id'): m for m in members or []}
    starters, bench = [], []
    for m in rows:
        p = player(m, photo_by_id)
        if not p:
            continue
        label = str(m.get('statusText') or '').lower()
        if label == 'starting':
            starters.append(p)
        elif label == 'substitute':
            bench.append(p)
    if not starters:
        return None
    # 365 writes "مؤكد" for a confirmed XI and "ليس مؤكد" for an expected one. The second string CONTAINS the
    # first, so a substring test calls every expected XI confirmed - which is how a predicted side would be served
    # as a team sheet. Only the exact word is confirmed.
    confirmed = str(lu.get('status') or '').strip() == 'مؤكد'
    first_seen = (prev or {}).get('first_seen_utc') or dt.datetime.now(dt.timezone.utc).isoformat()
    out = {
        'team_name_ar': (competitor or {}).get('name'),
        'team_id': (competitor or {}).get('id'),
        'status': 'confirmed' if confirmed else 'predicted',
        'status_label_ar': 'مؤكدة' if confirmed else 'متوقعة',
        'status_source_ar': 'مؤكد' if confirmed else 'ليس مؤكد',
        'formation': lu.get('formation'),
        'has_field_positions': bool(lu.get('hasFieldPositions')),
        'source': '365scores',
        'source_url': None,
        'source_page_url': None,
        'first_seen_utc': first_seen,
        'sources_seen': ['365scores'],
        'single_source': True,
        'starters': starters,
        'bench': bench,
    }
    # Owner 2026-12-08 (parent): a source that publishes a formation and no positions still gets a pitch, because
    # the card draws from x/y alone and an unplaced starter is served as a column.
    formation_pitch.place(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'expected_lineups.json'))
    ap.add_argument('--crosswalk', default=os.path.join(ROOT, 'ys_365_crosswalk.json'))
    ap.add_argument('--days', type=int, default=3, help='days ahead of today (Cairo) to read')
    ap.add_argument('--past-hours', type=int, default=2, help='how far back a fixture is still worth reading')
    ap.add_argument('--limit', type=int, default=200, help='hard cap on game pages fetched in one run')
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
    cross = {p.get('ys_id'): p.get('c365') for p in (load(a.crosswalk).get('pairs') or []) if p.get('ys_id')}

    now = b365.parse_iso(a.stamp) if a.stamp else dt.datetime.now(dt.timezone.utc)
    lo = now - dt.timedelta(hours=a.past_hours)
    hi = now + dt.timedelta(days=a.days)

    fixtures, unmapped = [], []
    days = {}
    fetched = 0
    # Owner 2026-12-09 00:59 Cairo (parent): a day whose fixture has just started or is about to start is read every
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
    for row in centre.get('matches') or []:
        t = b365.parse_iso(row.get('kickoff_utc'))
        if not t or not (lo <= t <= hi):
            continue
        key = row.get('match_key')
        day = cairo_day(row.get('kickoff_utc'))
        if day not in days:
            ds = '%s/%s/%s' % (day[8:10], day[5:7], day[0:4])
            try:
                days[day] = b365.get_json(b365.ALLSCORES % (ds, ds), 'day_%s.json' % day,
                                        a.refresh or day in near_days).get('games') or []
            except Exception as e:  # a source that will not answer is a state, not a crash
                days[day] = []
                print('listing %s failed: %s' % (day, e), file=sys.stderr)
        game, why, ev = b365.pick_game(row, days.get(day) or [], cross)
        base = {'match_key': key, 'kickoff_utc': row.get('kickoff_utc'),
                'competition_ar': row.get('competition_ar'),
                'home_name_ar': row.get('home_ar'), 'away_name_ar': row.get('away_ar')}
        # Owner 2026-12-09 00:59 Cairo (parent): the day listing drops a game once the match is over, so a builder
        # that re-resolves every cycle loses the fixture - and its XI - the moment the listing moves on. A match the
        # published document already carries with a lineup keeps the game id that produced it and is not resolved
        # again. Only the published document is evidence: a row that is not there goes back through resolve.
        _prev = prev.get(key) or {}
        if lineup_carry.carried(_prev):
            resolved, how = {'id': _prev['game_365_id']}, lineup_carry.REASON
        else:
            resolved, how = resolve(row, days.get(day) or [], cross)
        if not resolved:
            unmapped.append(dict(base, home_ar=row.get('home_ar'), away_ar=row.get('away_ar'),
                                 reason=_reason_class(how), detail=how))
            # The fixture still gets a row. Owner 2026-12-07 (parent): a fixture with no sheet has to say there is no
            # sheet yet; it must never read as "there are no lineups today". A reader that only sees it missing from
            # this file cannot tell the two apart.
            fixtures.append(dict(base, state='not_mapped', checked_at=now.isoformat(), source_has_lineups=None,
                                 reason_ar='لم تُحدَّد صفحة المصدر لهذه المباراة بعد',
                                 resolved_by=None, home=None, away=None))
            continue
        game = resolved
        gid = game.get('id')
        if game.get('_kickoff_differs'):
            # the fixture is identified by its two teams and its day; the minute is a disagreement to record, and
            # the row keeps both readings instead of dropping the match (owner 2026-12-08, parent 12:13).
            base['kickoff_conflict'] = True
            base['kickoff_sources'] = kickoff_conflict_sources(row, game['_kickoff_differs'], day, now)
        base.update({'game_365_id': gid, 'match_score': None, 'resolved_by': how,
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
            page = b365.get_json(GAME % gid, 'game_%s.json' % gid, a.refresh)
        except Exception as e:
            base.update({'state': 'read_error', 'checked_at': now.isoformat(), 'source_has_lineups': None,
                         'reason_ar': 'تعذر قراءة صفحة المصدر', 'error': str(e)[:200],
                         'home': None, 'away': None})
            fixtures.append(base)
            continue
        fetched += 1
        g = page.get('game') or {}
        members = g.get('members') or []
        p = prev.get(key) or {}
        h = side(g.get('homeCompetitor'), members, p.get('home'))
        aw = side(g.get('awayCompetitor'), members, p.get('away'))
        for s in (h, aw):
            if s:
                s['source_url'] = GAME % gid
        state = 'both' if (h and aw) else ('one_side' if (h or aw) else 'none')
        base.update({'state': state, 'checked_at': now.isoformat(),
                     'source_has_lineups': bool(g.get('hasLineups')),
                     'reason_ar': None if state != 'none' else NO_XI_AR,
                     'home': h, 'away': aw})
        fixtures.append(base)

    sides = [s for f in fixtures for s in (f.get('home'), f.get('away')) if s]
    starters = [p for s in sides for p in s.get('starters') or []]
    benches = [len(s.get('bench') or []) for s in sides]
    doc = {
        'schema': SCHEMA,
        'generated_at': now.isoformat(),
        'note': ('Predicted and confirmed XIs read from 365scores for the fixtures in match_center.json inside the '
                 'window. A fixture the day listing could not resolve is listed under unmapped with its reason; a '
                 'fixture whose game carries no XI is state none with reason_ar, never an empty array. lineup stays '
                 'announced-only in the shards, so a predicted XI rides in `predicted` and never renders as a team '
                 'sheet.'),
        'source': {'primary': '365scores', 'endpoint': 'webws.365scores.com/web/game/', 'lang': 'ar (langId=27)'},
        'counts': {
            'fixtures': len(fixtures),
            'mapped_to_source': len(fixtures) - len([f for f in fixtures if f.get('state') == 'not_read']),
            'both_sides': sum(1 for f in fixtures if f.get('state') == 'both'),
            'one_side': sum(1 for f in fixtures if f.get('state') == 'one_side'),
            'none': sum(1 for f in fixtures if f.get('state') == 'none'),
            'unmapped': len(unmapped),
            'unmapped_by_reason': dict(sorted(_bucket(unmapped).items())),
            'resolved_by': dict(sorted(_bucket(fixtures, 'resolved_by').items())),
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
    # Owner 2026-12-09 00:09 Cairo: the eleven are stored in display order (goalkeeper first), and every player
    # without a photo carries the fallback the screen draws instead. Measured on the 2026-12-08 22:00Z write: 120
    # of 130 sides were out of order, including both sides of 2026-12-09|20:00|ys:9825|ys:8633 with the goalkeeper
    # last. This is the document the app reads for a predicted XI, so the order has to be right here, not downstream.
    import lineup_order
    _seen, _reordered, _nophoto = lineup_order.normalise(doc['fixtures'])
    print('display order: %d sides, %d reordered; players without a photo: %d' % (_seen, _reordered, _nophoto))
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps({'out': a.out, 'counts': doc['counts'], 'fill': doc['fill'],
                      'unmapped_reasons': sorted({u['reason'] for u in unmapped})}, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
