#!/usr/bin/env python3
"""match_scorers.json: the goal scorers, side and minute of every finished match, parsed from the ysscores match page.

"parse goal events from the source's match page into match_scorers.json, both sides, player name and
minute", "if the count for a finished match drops, refuse and tell me".

Where the goals are: https://www.ysscores.com/ar/match/<ys_match_id>/x carries one block per event,

    <div class="match-event-item goal for-team-a">
      <a ... event_name="هدف" event_id="72253576" player_a="محمد أسامة"
             player_a_image="https://imgs.ysscores.com/player/48/....png" min="90" ...>

The page prints every event twice (once per team column), so blocks are deduped by event_id. event_name is the type
(هدف goal, ضربة جزاء penalty, هدف في مرماه own goal, هدف ملغي disallowed goal); the class carries the side the goal
counts for (for-team-a home, for-team-b away); min is the match minute.

What this build does with a page:
  * a goal the file already has keeps its own row; if the file had it with no player name, the page's name and photo
    fill it and the entry is marked as confirmed by two sources;
  * a goal the file does not have is added, marked single_source_ysscores;
  * an exact duplicate (same side, same player, same minute, same type) is dropped - one goal printed twice is one goal;
  * a row whose goal count would go DOWN is left exactly as it was and reported as refused, never quietly thinned;
  * a page with no goal events leaves the row alone (the source may simply not have them).

The merge is additive on purpose, and that must not be "simplified" later: the page is INCOMPLETE. Verified
2026-12-07 on basaksehir 2-2, where the page carries two away goals and one home own goal and does not carry the 61'
home goal the file has. Rebuilding a side from the page therefore loses real goals, so the page may only add a goal
or name one, never remove one. The single exception is one event recorded twice: an exact duplicate, or an own goal
that appears on both sides (see one_own_goal), which belongs to the side that benefits.

The file is never rebuilt from scratch either: it starts from the published file, so a match this run does not reach
keeps what it has.

Usage: build_match_scorers.py [--write] [--only MATCH_KEY] [--limit N] [--pace SECONDS] [--budget SECONDS]
"""
import argparse
import datetime as dt
import html
import json
import io
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import score_corrections  # noqa: E402  (local module: one corrections file for every score builder)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import competition_display  # noqa: E402  one name per competition, one owner for the rule
import person_name  # noqa: E402  one matcher for a person's name, shared with the centre and details lanes
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
SCORE_CORRECTIONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 'data', 'score_corrections.json')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'match_scorers.json')
# 2: scorers is a list on every row and scorers_state carries the state (1 was the shape where a seeded row
# carried null). The number is owned here, so a shape change cannot ship with the old number in the file.
SCHEMA = 3
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
PAGE = 'https://www.ysscores.com/ar/match/%s/x'

BLOCK = re.compile(r'<div\s+class="match-event-item([^"]*)"')
A_TAG = re.compile(r'<a\b([^>]*)>', re.S)
# a goal block can open with a video link before the event's own <a>: take the anchor that carries event_name
EVENT_A = re.compile(r'<a\b([^>]*\bevent_name="[^"]*"[^>]*)>', re.S)
GOAL_TYPES = {'هدف': 'normal', 'ضربة جزاء': 'penalty', 'هدف في مرماه': 'own', 'هدف ملغي': 'disallowed'}
GOAL_ENTRY_TYPES = ('normal', 'penalty', 'own')   # disallowed goals do not count towards the score
# Events on the page that are not goals, and never belong in the list a card draws: a goal that was ruled out and a
# penalty that was missed. They are published on the row in `not_goals`, with their own `type`.
NOT_A_GOAL_TYPES = ('disallowed', 'penalty_missed')

# The reason a goal was disallowed lives in one place only: the 365scores game detail. eventType.id 11 is a cancelled
# goal and its eventType.subTypeName is the reason, with subTypeId as the source's own code. Verified 2026-12-07 on
# gameId 4741965 (Man Utd-Coventry), where the 43' cancelled goal carries subTypeId 25 / subTypeName "Var" and no
# playerId - the reason is the one thing that source knows about the event and ysscores does not.
REASON_URL = ('https://webws.365scores.com/web/game/?appTypeId=5&langId=27&timezoneName=Africa/Cairo'
              '&userCountryId=21&sports=1&gameId=%s')
DISALLOWED_EVENT_ID = 11
# Where the repo already keeps a ysscores match id, in the order this job trusts it: match_channels.json is written
# from the match page itself, match_details is the page a fixture was read from, the centre's source_url is the page
# that row came from, the layer file is a per-page read, and match_live is last because it carries the id only for the
# fixtures it happened to watch.
ID_SOURCES = ('match_channels.json', 'match_details', 'match_center.json', 'channel_ys_layer.json', 'match_live.json')
# Only a ysscores match page URL names a ysscores match id. The same files also carry fotmob.com/match/<id> and
# 365scores gameId values, which are different id spaces with a similar digit shape: an id taken from one of those
# answers 404 on ysscores and reads as a dead page. ys_365_crosswalk.json is deliberately NOT read here for that
# reason - it holds 365 gameIds, and turning one into a ysscores id needs the crosswalk itself, never a guess.
YS_MATCH_URL = re.compile(r'ysscores\.com/[a-z]{2}/match/(\d+)')

CENTRE = os.path.join(ROOT, 'match_center.json')

# The contract the file publishes about itself lives here, not in the file, so the note and the code cannot drift
# apart. a value that only exists in the data is a silent value - needs_review reached
# the served file while the note named two states and the schema stayed 2, which is the third time that evening.
SCORERS_STATES = ('parsed', 'not_parsed', 'needs_review')

# Owner 2026-12-13 (parent): the ratio the gate watches. It is a signal on the published file, never a
# reason to withhold one - see the goal_count block before the write.
GOAL_COUNT_FLOOR = 0.84

SHAPE_NOTE = ("SHAPE: scorers is a FLAT LIST on every row and is never null (match_center.json uses an object {home:[],away:[]} instead). The list does not say why it is empty, scorers_state does: scorers_state=parsed with scorers [] means the match was parsed and has no goals; scorers_state=not_parsed with scorers [] means no source has parsed this match yet and final_score may still show goals, so a match nobody has parsed is not a match that lost its scorers. Goal scorers per finished match for the selected clubs (the favourites are always included). Merged from ysscores + FilGoal events, assists via kooora pass. Nothing is guessed: an unnamed scorer is null, an unparsed match is scorers_state not_parsed. photo is a source-hosted URL. state per scorer: two_source_agree | single_source_ysscores | single_source_filgoal_only. Join by match_key or ys_match_id/filgoal_id. | 2026-12-06: empty scorer lists backfilled from the live feed (live_ticks.json?detail=1, 365 game detail); entries added this way carry state=live_ticks_365. | 2026-12-07: 342 seeded rows carried scorers null; they now carry [] with scorers_state=not_parsed, and the field is a list on every row. | 2026-12-07 (schema 3): scorers_state takes a third value, needs_review - the source disagrees with itself (the centre's goal list does not add up to its own score), so the row is held for a person instead of published. The three values are parsed | not_parsed | needs_review, and no other value is written.")

LIVE = os.path.join(ROOT, 'match_live.json')
TICKS = os.path.join(ROOT, 'live_ticks.json')


def game_ids(centre=None, ticks=None):
    """{match_key: '365 game id'} for the matches a 365 game id can actually be read for.

    Two sources, both read from files this job already has: match_center's source_url, which for 17 matches is the
    game-detail URL itself, and live_ticks' seen_by, which records the source each live row was seen under as
    '365:<id>'. A match neither names gets no entry, and its disallowed goals carry no reason - which is the truth.
    """
    out = {}
    if centre is None:
        try:
            centre = json.load(open(CENTRE, encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - no centre, nothing to resolve
            centre = {}
    try:
        resolved = json.load(open(RESOLVED_365_IDS, encoding='utf-8'))
    except Exception:                      # noqa: BLE001 - no resolved map, nothing extra
        resolved = {}
    for k, v in (resolved.get('games') or {}).items():
        if (v or {}).get('game_id'):
            out[k] = str(v['game_id'])
    for m in (centre or {}).get('matches') or []:
        key = m.get('match_key')
        hit = re.search(r'[?&]gameId=(\d+)', m.get('source_url') or '')
        if key and hit:
            out[key] = hit.group(1)
    if ticks is None:
        try:
            ticks = json.load(open(TICKS, encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - ticks are optional here
            ticks = {}
    for key, m in ((ticks or {}).get('matches') or {}).items():
        if key in out or not isinstance(m, dict):
            continue
        for s in m.get('seen_by') or []:
            s = s if isinstance(s, str) else str(s)
            if s.startswith('365:'):
                out[key] = s[4:]
                break
    return out


def disallowed_reasons(payload):
    """[{side, minute, sub_type_id, label_ar}] for the disallowed goals in a 365 game detail payload.

    A subtype the source did not state is left out entirely (subTypeId -1, or no subTypeName): the row then carries
    no reason rather than a guess, and never an empty string in a field the app draws. Side comes from the event's
    competitorId against homeCompetitor/awayCompetitor.
    """
    try:
        g = (json.loads(payload) or {}).get('game') or {}
    except Exception:                      # noqa: BLE001 - a payload we cannot read states no reason
        return []
    side_of = {}
    for side in ('home', 'away'):
        cid = (g.get(side + 'Competitor') or {}).get('id')
        if cid is not None:
            side_of[cid] = side
    out = []
    for e in g.get('events') or []:
        et = e.get('eventType') or {}
        if et.get('id') != DISALLOWED_EVENT_ID:
            continue
        sub = et.get('subTypeId')
        label = (et.get('subTypeName') or '').strip()
        if sub in (None, -1, '-1') or not label:
            continue
        minute = e.get('gameTime')
        out.append({'side': side_of.get(e.get('competitorId')),
                    'minute': int(minute) if isinstance(minute, (int, float)) else None,
                    'sub_type_id': sub, 'label_ar': label})
    return out


def attach_reasons(row, reasons):
    """Write the source's own reason on the row's disallowed goals, and remove it where the source states none.

    Reason_ar is the label exactly as the source wrote it, reason_state is
    'source_subtype' because the reason is the source's own subtype rather than our reading of the event, and
    reason_code is that subtype's id. The field is absent when there is no subtype. Per-field provenance rides on the
    entry: the type and the reason come from 365, the player from ysscores. Returns (row, count attached).
    """
    rows = [dict(e) for e in (row.get('scorers') or [])]
    used, attached = set(), 0
    for e in rows:
        if (e.get('type') or '') != 'disallowed':
            continue
        hit = None
        for j, r in enumerate(reasons or []):
            if j in used:
                continue
            if r['side'] and e.get('side') and r['side'] != e.get('side'):
                continue
            if r['minute'] is None or e.get('minute') is None or abs(r['minute'] - e.get('minute')) > 1:
                continue
            hit = j
            break
        if hit is None:
            for k in ('reason_ar', 'reason_state', 'reason_code', 'provenance'):
                e.pop(k, None)
            continue
        used.add(hit)
        r = reasons[hit]
        e['reason_ar'] = r['label_ar']
        e['reason_state'] = 'source_subtype'
        e['reason_code'] = r['sub_type_id']
        prov = dict(e.get('provenance') or {})
        prov.update({'type': '365', 'reason': '365', 'player': 'ysscores'})
        e['provenance'] = prov
        attached += 1
    out = dict(row)
    out['scorers'] = rows
    return out, attached


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


# 2026-12-15 (parent 18:51 Cairo): the moment this run began reading its sources. It is what the file publishes as
# `last_read_at`, the field that says "we looked" - and this lane never wrote it: save_feed only writes that field
# when the caller passes `read_at`, and this caller did not, so match_scorers.json carried
# last_read_at 2026-12-12T15:45:37Z while the lane was running. A reader comparing that field to the file's own
# marker could not tell a run that found nothing from a lane that had died. The run's start is used rather than the
# write instant because a run can spend 42 minutes reaching its rows: the write instant would claim the newest read
# happened at the end, and the start can only ever be older than the truth.
RUN_STARTED_UTC = now_utc()


def norm(s):
    return ar.fold(s, marks=ar.MARKS_WIDE, letters=ar.LETTERS_WIDE)


def _attrs(s):
    return dict((k, html.unescape(v).strip()) for k, v in re.findall(r'([a-zA-Z_]+)="([^"]*)"', s))


def events(page):
    """Every event block on the page, deduped by event_id, in page order."""
    out, seen = [], set()
    pos = [(m.start(), m.group(1)) for m in BLOCK.finditer(page)]
    for i, (start, cls) in enumerate(pos):
        end = pos[i + 1][0] if i + 1 < len(pos) else len(page)
        chunk = page[start:end]
        m = EVENT_A.search(chunk) or A_TAG.search(chunk)
        if not m:
            continue
        a = _attrs(m.group(1))
        a['cls'] = ' '.join(cls.split())
        eid = a.get('event_id')
        if eid and eid in seen:
            continue
        seen.add(eid)
        out.append(a)
    return out


def goals(page, include_disallowed=False):
    """[{side, minute, type, player, photo}] for the goals on the page. Empty list when the page carries none.

    A page prints a disallowed goal as an event of its own, and counting `len()` of
    this list counted it - the Aalesund page reads 1-4 and its six entries are one goal, four goals and one
    \u0647\u062f\u0641 \u0645\u0644\u063a\u064a. So the default is the goals that count, and a caller that wants the
    disallowed entries as well (the list a card draws, which is a feature) asks for them by name. A caller that
    forgets can no longer overcount; `goal_count` stays the one counter and agrees with this default.
    """
    out = []
    for e in events(page):
        name = (e.get('event_name') or '').replace('\n', ' ').strip()
        name = re.sub(r'\s+', ' ', name)
        if name not in GOAL_TYPES:
            continue
        minute = e.get('min')
        if not minute or not minute.isdigit():
            continue
        side = 'home' if 'for-team-a' in e['cls'] else 'away' if 'for-team-b' in e['cls'] else None
        if not side:
            continue
        photo = e.get('player_a_image') or None
        if photo and photo.rstrip('/').endswith('/default.png'):
            photo = None   # the site's placeholder is not a photo
        assist = (e.get('player_s') or '').strip() or None if GOAL_TYPES[name] in ('normal', 'penalty') else None
        out.append({'side': side, 'minute': int(minute), 'type': GOAL_TYPES[name],
                    'player': (e.get('player_a') or '').strip() or None, 'photo': photo, 'assist': assist})
    out.sort(key=lambda g: (g['minute'], g['side']))
    if not include_disallowed:
        out = [g for g in out if g['type'] in GOAL_ENTRY_TYPES]
    return out


VERIFIED_IDS = os.path.join(ROOT, 'data', 'scorers_ys_ids_verified.json')
PLAYER_NAMES_AR = os.path.join(ROOT, 'player_names_ar.json')
# 2026-12-14 (parent 21:35 Cairo, correcting the 09:20 note): the claim that ysscores answers 403 to every egress
# that is not a browser is WRONG, and it was never measured here - it was written from a verbal account. The lanes'
# own output on 2026-12-14 contradicts it: data/channel_ys_layer.json carries 11 rows read off ysscores match pages
# that day, the latest fetched_at 08:03:04Z, each with channel, commentator, stadium and referee read off the page;
# and the read-ys-match-pages lane completed successfully at 11:32:57Z, leaving data/ys_match_page.json with 73 pages
# whose read_at_utc is 2026-12-14. Same path, same user agent, same runner class. The refusal is intermittent
# (Cloudflare bot scoring), not a property of the runner. So the page stays the first read, and 365scores' game
# detail stays the fallback for the runs where the page did not come back: it may not touch a row that already
# parses, a goal whose player is unknown carries player None with a readable reason, and every row that came from
# the fallback says so.
FALLBACK_SUBTYPES = {'هدف ميداني': 'normal', 'ركلة جزاء': 'penalty', 'هدف في مرماه': 'own'}


CROSSWALK = os.path.join(ROOT, 'ys_365_crosswalk.json')
RESOLVED_365_IDS = os.path.join(ROOT, 'data', 'scorers_365_ids.json')
ALLSCORES_365 = ('https://webws.365scores.com/web/games/allscores/'
                 '?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sports=1'
                 '&startDate=%s&endDate=%s')
# 2026-12-14 (parent 09:23 Cairo): the fallback is only as good as the map from our fixtures to 365's game ids, and
# game_ids() knew 16 of them. This resolves the rest from 365's own day listing by ID, never by name: the two
# ys team ids go through ys_365_crosswalk.json to 365 competitor ids, and the fixture has to be the one game in that
# day whose home and away competitor ids are exactly those two and whose start time is inside this window of the
# kickoff the key already carries. Exactly one match or nothing - zero and more than one are both written down as a
# reason. A wrong goal on the wrong match is worse than a missing row.
KICKOFF_WINDOW_MIN = 15


def crosswalk_pairs(path=None):
    """{ys team id: 365 competitor id} from this repo's own crosswalk - id to id, no names."""
    try:
        d = json.load(open(path or CROSSWALK, encoding='utf-8'))
    except Exception:                      # noqa: BLE001 - no crosswalk, nothing resolves
        return {}
    out = {}
    for pair in d.get('pairs') or []:
        ys, c = (pair or {}).get('ys_id'), (pair or {}).get('c365')
        if ys and c:
            # the crosswalk keys are `ys:10003` and a match key's parts are bare ids: normalise once, here, so the
            # lookup cannot silently miss every team - measured 2026-12-14: with the prefix left on, all 431 team ids
            # in match_scorers missed a 393-pair crosswalk and every fixture came back "no 365 competitor".
            out[str(ys).split(':', 1)[-1]] = str(c)
    # 2026-12-14 (parent 09:29 Cairo): a team the file above does not hold is learned from a fixture whose other
    # team it does, by competitor id and kickoff - scripts/learn_365_team_ids.py writes those pairs, each with the
    # fixture it came from. They are read here rather than merged into ys_365_crosswalk.json so the repo's own map
    # stays what a person wrote and every learned pair keeps its evidence beside it.
    try:
        learned = json.load(open(os.path.join(ROOT, 'data', 'team_pairs_learned.json'), encoding='utf-8'))
    except (OSError, ValueError):
        learned = {}
    for pair in learned.get('pairs') or []:
        ys, c = (pair or {}).get('ys_id'), (pair or {}).get('c365')
        if ys and c:
            out.setdefault(str(ys).split(':', 1)[-1], str(c))
    return out


def latin_name_field(doc):
    """Give every entry that already carries a Latin name the `player_name_latin` field, once, from one place.

    2026-12-14 (parent 09:40 Cairo): `move_latin_names` has been writing `name_latin` since 2026-12-08, and a row it
    moved in an earlier build has no Arabic left to move again - so the newer field the app reads would stay empty on
    exactly the rows that need it. The older spelling stays where it is; this fills the field the pairing names.
    """
    filled = 0
    for row in doc.get('rows') or []:
        for e in row.get('scorers') or []:
            if (e.get('player_name_latin') or '').strip():
                continue
            latin = (e.get('name_latin') or '').strip()
            if not latin:
                continue
            e['player_name_latin'] = latin
            e['player_name_lang'] = 'latin'
            e['player_name_latin_source'] = e.get('player_name_latin_source') or 'the source that printed the goal'
            filled += 1
    return filled


def apply_unnamed_goal_names(doc, path=None, now=None):
    """Fill a goal's player name from a map built by scripts/name_the_unnamed_goals.py, and say where it came from.

    Owner 2026-12-14 (parent 09:34 Cairo): a published goal with no player name is a tab missing a row. The centre
    prints the goal without the scorer, and 365 prints the scorer for the same goal by player id; the map holds those
    pairs with the game and the athlete url they came from. Nothing is guessed here: an entry the map does not hold
    keeps its empty name and its reason.
    """
    try:
        data = json.load(open(path or os.path.join(ROOT, 'data', 'unnamed_goal_names.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return {'filled': 0, 'left_null': 0}
    by = {}
    for e in data.get('entries') or []:
        k = (e.get('match_key'), e.get('minute'), e.get('side'))
        if k[0] and e.get('name_ar'):
            by[k] = e
    filled = left = 0
    for row in doc.get('rows') or []:
        for g in row.get('scorers') or []:
            if (g.get('player_name_ar') or '').strip():
                continue
            hit = by.get((row.get('match_key'), g.get('minute'), g.get('side')))
            if not hit:
                left += 1
                continue
            g['player_365_id'] = hit.get('player_365_id')
            g['player_id'] = hit.get('player_365_id')
            g['name_source'] = hit.get('named_from') == 'game_members' and \
                '365scores game members, by player id' or '365scores athlete, by player id'
            g['name_source_url'] = hit.get('source_url')
            if (hit.get('name_script') or 'arabic') == 'latin':
                # the parent's call, 2026-12-14: a Latin name is what the source says, and a goal with a Latin player
                # beats a goal with no player. It goes in the Latin field, never in the Arabic one.
                g['player_name_latin'] = hit['name_ar']
                g['player_name_lang'] = 'latin'
                g['player_name_ar'] = None
                g['name_reason'] = 'named from the 365 game event by player id; the source prints this name in Latin'
            else:
                g['player_name_ar'] = hit['name_ar']
                g['player_name_lang'] = 'arabic'
                g['name_reason'] = 'named from the 365 game event by player id'
            filled += 1
    return {'filled': filled, 'left_null': left}


def reevaluate_holds(doc, centre, now=None):
    """Re-run the comparison behind every needs_review hold against the evidence that exists now.

    Owner 2026-12-14 (parent 09:30 Cairo). Measured that morning: 23 rows carried a hold dated before today, and one
    of them - 2026-12-08|20:00|ys:8658|ys:9817 - was held on 2026-12-09 because the centre's list read 2-3 against a
    3-3 score, while the 365 list for the same fixture reads 3-3 at 5', 42', 71' / 53', 62', 79'. The hold outlived
    the evidence, and no job walks that queue.

    A hold is cleared only when BOTH hold: the per-side counts equal the centre's score, and the two lists agree goal
    for goal (minute and side). A count that agrees with a list that does not stays held, and the reason names both
    lists. Clearing writes review_cleared_at and review_cleared_evidence; a row cleared where the centre carried no
    goals at all is single-source and every entry says so.
    """
    by_key = {}
    for m in (centre or {}).get('matches') or []:
        k = (m or {}).get('match_key')
        if k:
            by_key[k] = m
    out = {'cleared': 0, 'still_held': 0, 'cleared_with_centre_list': 0, 'cleared_365_only': 0,
           'still_held_without_365_list': 0}
    for row in doc.get('rows') or []:
        if row.get('scorers_state') != 'needs_review':
            continue
        key = row.get('match_key')
        src = [g for g in (row.get('scorers_365') or []) if isinstance(g, dict)]
        score = row.get('final_score') or [None, None]
        h, a = (score + [None, None])[:2]
        m = by_key.get(key)
        got = centre_scorer_rows(m, h, a) if (m and isinstance(h, int) and isinstance(a, int)) else \
            {'rows': [], 'state': 'not_parsed', 'note': 'no centre row for this fixture'}
        crows = [g for g in (got.get('rows') or []) if isinstance(g, dict)]
        minutes = lambda goals: sorted((g.get('minute'), g.get('side')) for g in goals)
        counts_ok = bool(src) and isinstance(h, int) and isinstance(a, int) and \
            sum(1 for g in src if g.get('side') == 'home') == h and \
            sum(1 for g in src if g.get('side') == 'away') == a
        if counts_ok and crows and minutes(src) == minutes(crows):
            row['scorers'] = crows
            row['scorers_state'] = 'parsed'
            row['scorers_source'] = 'match_center+365scores'
            row['review_cleared_at'] = now or _utc_now()
            row['review_cleared_evidence'] = 'centre list and 365 list agree on every minute and side, and both add up to the score'
            row['note'] = 'hold cleared: %s' % row['review_cleared_evidence']
            out['cleared'] += 1
            out['cleared_with_centre_list'] += 1
        elif counts_ok and not crows:
            # the centre carries no goals for this fixture, so there is nothing to agree with: the list is one
            # source's, and it says so on every entry
            row['scorers'] = [{'player_name_ar': g.get('player_name_ar'), 'side': g.get('side'),
                               'minute': g.get('minute'), 'added': None, 'type': g.get('type') or 'normal',
                               'photo': None, 'assist_ar': None, 'state': 'single_source_365scores',
                               'unverified': False,
                               **({'name_reason': g['name_reason']} if g.get('name_reason') else {})} for g in src]
            row['scorers_state'] = 'parsed'
            row['scorers_source'] = '365scores'
            row['review_cleared_at'] = now or _utc_now()
            row['review_cleared_evidence'] = 'the centre carries no goal list; the 365 list adds up to the score'
            row['note'] = 'hold cleared: %s' % row['review_cleared_evidence']
            out['cleared'] += 1
            out['cleared_365_only'] += 1
        else:
            row['review_rechecked_at'] = now or _utc_now()
            if src:
                row['note'] = ('still held at %s: centre %s vs 365 %s' % (
                    row['review_rechecked_at'],
                    '[%s]' % ', '.join('%s %s' % (g.get('minute'), g.get('side')[0]) for g in crows) if crows else 'no list',
                    '[%s]' % ', '.join('%s %s' % (g.get('minute'), g.get('side')[0]) for g in src)))
            else:
                # 2026-12-14 (parent 09:30 Cairo): a hold whose comparison could not run must say so. Sixteen rows
                # were re-stamped here with the note they were given the day they were seeded, which reads like a
                # verdict that was checked. It was not: there is no 365 list on the row, so there is nothing to
                # compare the centre against, and the reason has to name that instead of keeping the old sentence.
                row['note'] = ('still held at %s: no 365 list is stored for this fixture, so the centre %s cannot be '
                               'compared against anything; it needs a page read, not a person' % (
                                   row['review_rechecked_at'],
                                   '[%s]' % ', '.join('%s %s' % (g.get('minute'), g.get('side')[0]) for g in crows)
                                   if crows else 'carries no list either'))
                out['still_held_without_365_list'] = out.get('still_held_without_365_list', 0) + 1
            out['still_held'] += 1
    return out


def fallback_goals(row, key, gids, fetch, get, pace, budget, stats):
    """The goals for one fixture from 365scores, or [] when there is no game id or nothing came back.

    Marks the row so the file itself says where the goals came from. The page path never reaches here unless it
    produced nothing, and a row that parses is never rewritten by it.
    """
    gid = (row or {}).get('game_365_id') or (gids or {}).get(key)
    if not gid:
        return []
    payload = fetch(REASON_URL % gid) if fetch else get(REASON_URL % gid, pace, budget, stats=stats)
    goals_out = goals_from_365(payload) if payload else []
    if goals_out:
        row['fallback'] = '365'
        row['fallback_reason'] = 'ys_page_unreadable'
        # 2026-12-14 (parent 09:30 Cairo): the hold on a row may only be cleared against the list the other source
        # actually printed, so that list is written down on the row instead of living only inside this run. The
        # clearing rule then compares centre list vs this one, and a reason can name both by name rather than by count.
        row['scorers_365'] = [{'minute': g.get('minute'), 'side': g.get('side'), 'type': g.get('type'),
                               'player_name_ar': g.get('player'), 'name_reason': g.get('name_reason')}
                              for g in goals_out]
        stats['fallback_365'] = stats.get('fallback_365', 0) + 1
    return goals_out


def _key_parts(key):
    """(date, 'HH:MM', home ys id, away ys id) out of a `date|time|ys:h|ys:a` key, or None."""
    parts = str(key or '').split('|')
    if len(parts) < 4 or not parts[2].startswith('ys:') or not parts[3].startswith('ys:'):
        return None
    return parts[0], parts[1], parts[2].split(':', 1)[1], parts[3].split(':', 1)[1]


def resolve_game_ids(keys, json_fetch=None, pairs=None, path=None):
    """{match_key: {game_id, resolved_at, source, kickoff_utc}} plus {match_key: reason} for the ones that did not.

    json_fetch(url) -> the decoded day listing, or None. Injected in tests; on a run it is the real request.
    """
    pairs = crosswalk_pairs() if pairs is None else pairs
    out, why = {}, {}
    by_date = {}
    for key in keys:
        parts = _key_parts(key)
        if not parts:
            why[key] = 'key_carries_no_ys_pair'
            continue
        date, hhmm, home, away = parts
        if home not in pairs or away not in pairs:
            why[key] = 'no_365_competitor_for_a_team'
            continue
        by_date.setdefault(date, []).append((key, hhmm, pairs[home], pairs[away]))
    for date, wanted in sorted(by_date.items()):
        # The listing is indexed by the LOCAL day (the endpoint is asked for Africa/Cairo) and the key's date is UTC,
        # so a fixture at 22:30Z is on the next local day and one at 00:30Z is on the same local day at 02:30. Measured
        # 2026-12-14: asking for the key's own date alone left 19 of 32 fixtures "no fixture at this kickoff". The
        # three days around it are read and the kickoff window still decides - the window is what matches, not the day.
        games, _seen_ids = [], set()
        for shift in (-1, 0, 1):
            d2 = dt.date.fromisoformat(date) + dt.timedelta(days=shift)
            # dd/mm/yyyy, the shape this endpoint takes - scripts/backfill_scores.py has read it this way since it was
            # written. Measured 2026-12-14: an ISO date is not rejected, it is ignored, and every date answers the same
            # 118-game list, which is how 32 fixtures came back "no fixture at this kickoff" with a straight face.
            ds = '%02d/%02d/%04d' % (d2.day, d2.month, d2.year)
            listing = json_fetch(ALLSCORES_365 % (ds, ds)) if json_fetch else None
            # the three listings overlap at their edges, and the same game must not be counted twice: a fixture that
            # appears in two of the three days would otherwise read as "more than one fixture matched".
            for _g in (listing or {}).get('games') or []:
                if _g.get('id') not in _seen_ids:
                    _seen_ids.add(_g.get('id'))
                    games.append(_g)
        if not games:
            for key, _hhmm, _h, _a in wanted:
                why[key] = 'no_day_listing_from_365'
            continue
        for key, hhmm, ch, ca in wanted:
            ko = '%sT%s:00+00:00' % (date, hhmm)
            ko_ts = _ts(ko)
            hits = []
            for g in games:
                gh = str((g.get('homeCompetitor') or {}).get('id') or '')
                ga = str((g.get('awayCompetitor') or {}).get('id') or '')
                if gh != ch or ga != ca:
                    continue
                st = _ts(g.get('startTime'))
                if ko_ts is None or st is None or abs(st - ko_ts) > KICKOFF_WINDOW_MIN * 60:
                    continue
                hits.append(g)
            if len(hits) == 1:
                out[key] = {'game_id': str(hits[0].get('id')), 'kickoff_utc': ko,
                            'resolved_at': _utc_now(), 'source': '365 webws /web/games/allscores/ by competitor id'}
            elif not hits:
                why[key] = 'no_fixture_with_these_two_teams_at_this_kickoff'
            else:
                why[key] = 'more_than_one_fixture_matched'
    return out, why


def _games_near(date, json_fetch):
    """Every game 365 lists on the local day, plus the days either side of it, deduped by game id."""
    games, seen = [], set()
    for shift in (-1, 0, 1):
        d2 = dt.date.fromisoformat(date) + dt.timedelta(days=shift)
        ds = '%02d/%02d/%04d' % (d2.day, d2.month, d2.year)
        listing = json_fetch(ALLSCORES_365 % (ds, ds)) if json_fetch else None
        for g in (listing or {}).get('games') or []:
            if g.get('id') not in seen:
                seen.add(g.get('id'))
                games.append(g)
    return games


def learn_team_pairs(keys, pairs=None, json_fetch=None, now=None):
    """{ys team id: 365 competitor id} learned from the fixtures, each pair naming the fixture it came from.

    Owner 2026-12-14 (parent 09:29 Cairo). The crosswalk carries 393 pairs and the fixtures that still have no goals
    carry teams it does not know, so the game cannot be looked up by its two competitor ids. A fixture with one known
    team is an anchor: 365's day listing carries the game, the known side keeps its id on both sides, and the other
    competitor id in that game is the unknown team's id. The match stays on ids and the kickoff, never on a name; zero
    candidates and disagreeing candidates are both a written reason, never the nearest one.

    Returns (pairs_out, evidence, why): evidence[ys_id] names the fixture, the game and when it was resolved.
    """
    pairs = crosswalk_pairs() if pairs is None else pairs
    out, evidence, why = {}, {}, {}
    by_date = {}
    for key in keys or []:
        parts = _key_parts(key)
        if not parts:
            why[key] = 'key_carries_no_ys_pair'
            continue
        date, hhmm, home, away = parts
        unknown = [t for t in (home, away) if t not in pairs]
        if not unknown:
            continue
        if len(unknown) > 1:
            why[key] = 'both_teams_unknown'
            continue
        known = away if unknown[0] == home else home
        by_date.setdefault(date, []).append((key, hhmm, known, unknown[0], pairs[known]))
    for date, wanted in sorted(by_date.items()):
        games = _games_near(date, json_fetch)
        if not games:
            for key, _h, _k, u, _c in wanted:
                why[u] = 'no_day_listing_from_365'
            continue
        for key, hhmm, known, unknown, cknown in wanted:
            ko_ts = _ts('%sT%s:00+00:00' % (date, hhmm))
            cands = {}
            for g in games:
                gh = str((g.get('homeCompetitor') or {}).get('id') or '')
                ga = str((g.get('awayCompetitor') or {}).get('id') or '')
                if cknown not in (gh, ga):
                    continue
                st = _ts(g.get('startTime'))
                if ko_ts is None or st is None or abs(st - ko_ts) > KICKOFF_WINDOW_MIN * 60:
                    continue
                other = ga if gh == cknown else gh
                if not other:
                    continue
                cands.setdefault(other, []).append(g)
            if len(cands) == 1:
                other, gs = next(iter(cands.items()))
                out[unknown] = other
                evidence[unknown] = {'ys_id': 'ys:%s' % unknown, 'c365': other, 'from_fixture': key,
                                     'kickoff_utc': '%sT%s:00+00:00' % (date, hhmm),
                                     'game_id': str(gs[0].get('id')),
                                     'source': '365 webws /web/games/allscores/ anchored on the known team id and '
                                               'the kickoff',
                                     'resolved_at': now or _utc_now()}
            elif not cands:
                why[unknown] = 'no_fixture_with_the_known_team_at_this_kickoff'
            else:
                why[unknown] = 'more_than_one_candidate_competitor'
    return out, evidence, why


def _ts(value):
    """Epoch seconds for an ISO stamp, or None."""
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError):
        return None


def _utc_now():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def athlete_names(path=None):
    """{365 athlete id: Arabic name} from this repo's own map, the one refill_scorer_names.py already maintains."""
    try:
        d = json.load(open(path or PLAYER_NAMES_AR, encoding='utf-8'))
    except Exception:                      # noqa: BLE001 - no map, no names; the fallback still carries the goals
        return {}
    out = {}
    for _latin, v in (d.get('names') or {}).items():
        v = v or {}
        aid, ar = v.get('athlete_id'), v.get('ar')
        if aid and ar:
            out[str(aid)] = ar
    return out


def goals_from_365(payload, names=None):
    """[{side, minute, type, player, photo, assist, name_reason}] from a 365scores game payload.

    The same shape goals() returns for a ysscores page, so the rest of the build does not learn a second vocabulary.
    The payload carries the goal (eventType.name "هدف"), the reason subtype ("هدف ميداني" / "ركلة جزاء"), the minute
    (gameTime / gameTimeDisplay), the side (competitorId against the game's own two competitors) and the playerId -
    but not the player's name. The name is looked up by athlete_id in this repo's map; a goal whose athlete is not
    there is published with player None and name_reason "source_has_no_name". No name is guessed and none is fetched
    from anywhere else: a row with a missing name is better than a row with a wrong one.
    """
    # the caller's fetch returns the body as text (it is the same fetch the page path uses), so the JSON is decoded
    # here rather than at every call site
    if isinstance(payload, (bytes, str)):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            return []
    g = (payload or {}).get('game') or {}
    if not g:
        return []
    home = str((g.get('homeCompetitor') or {}).get('id') or '')
    away = str((g.get('awayCompetitor') or {}).get('id') or '')
    names = athlete_names() if names is None else names
    out = []
    for e in g.get('events') or []:
        et = e.get('eventType') or {}
        if int(et.get('id') or 0) == DISALLOWED_EVENT_ID:
            kind = 'disallowed'
        else:
            kind = FALLBACK_SUBTYPES.get(str(et.get('subTypeName') or ''))
            if kind is None:
                continue
        side = 'home' if str(e.get('competitorId')) == home else 'away' if str(e.get('competitorId')) == away else None
        if not side:
            continue
        raw = e.get('gameTime')
        if raw is None:
            m = re.match(r'(\d+)', str(e.get('gameTimeDisplay') or ''))
            raw = m.group(1) if m else None
        try:
            minute = int(float(raw))
        except (TypeError, ValueError):
            continue
        if minute <= 0:
            continue
        pid = e.get('playerId')
        name = names.get(str(pid)) if pid else None
        out.append({'side': side, 'minute': minute, 'type': kind, 'player': name, 'photo': None, 'assist': None,
                    'source': '365scores',
                    'name_reason': None if name else 'source_has_no_name'})
    out.sort(key=lambda x: (x['minute'], x['side']))
    return out


def page_identity(page):
    """The page's own answer to "which match is this": the two team ids in order, and the kickoff date."""
    if not page:
        return {'home': None, 'away': None, 'start': None}
    for m in re.finditer(r'application/ld\+json">\s*(\{.*?\})\s*</script>', page, re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        if d.get('@type') != 'SportsEvent':
            continue

        def tid(side):
            u = (d.get(side) or {}).get('url') or ''
            g = re.search(r'/ar/team/(\d+)', u)
            return g.group(1) if g else None
        return {'home': tid('homeTeam'), 'away': tid('awayTeam'), 'start': d.get('startDate')}
    return {'home': None, 'away': None, 'start': None}


def attach_verified_ids(doc, path=None):
    """Give a row the ys match id found on the two teams' own pages (data/scorers_ys_ids_verified.json).

    32 finished rows carried a score and no list because nothing in any published
    file linked them to a match page, and the builder skips a row without an id before it fetches. The id is a
    candidate, not a claim: build() re-checks every one of them against the page itself (same two teams, same order,
    same date, and the page's own goals counted to our score) and refuses the ones that disagree. Nothing here
    decides that a page is the right match; it only says which page to ask.
    """
    try:
        recs = (json.load(open(path or VERIFIED_IDS, encoding='utf-8')) or {}).get('accepted') or []
    except (IOError, OSError, ValueError):
        return doc, 0
    by = dict((r.get('match_key'), r) for r in recs if r.get('match_key') and r.get('ys_match_id'))
    filled = 0
    for row in doc.get('rows') or []:
        rec = by.get(row.get('match_key'))
        if not rec or row.get('ys_match_id'):
            continue
        row['ys_match_id'] = str(rec['ys_match_id'])
        row['ys_id_source'] = 'verified_team_pages'
        row['ys_id_evidence'] = rec.get('verified')
        filled += 1
    return doc, filled


def goal_count(scorers, side):
    return sum(1 for e in (scorers or []) if e.get('side') == side and (e.get('type') or 'normal') in GOAL_ENTRY_TYPES)


def publish_only_the_goals_that_count(rows):
    """`scorers` is the event log on the card; `goals` is what the score is made of.

    Owner 2026-12-15 01:44 Cairo: a disallowed goal is an event, not a goal, and it sits in `scorers` marked
    `type: disallowed`. On `2026-12-10|18:00|ys:101752|ys:101745` the list carried 5 entries for a 1-2 - two of
    them disallowed - and a screen that reads `scorers` without checking `type` drew 4 away goals on a 2. Measured
    on the published file the same night: 33 rows where the entry count differs from the score and the counted
    goals match it exactly.

    So every row carries `goals`: the entries that count, in the order they were scored, with the same fields. The
    side is the side the entry records - an own goal is recorded on the side that benefits, which is the side its
    point went to (checked on all 19 own-goal rows: every one matches the score without flipping).
    """
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        r['goals'] = [e for e in (r.get('scorers') or [])
                      if isinstance(e, dict) and (e.get('type') or 'normal') in GOAL_ENTRY_TYPES]
    return sum(len(r.get('goals') or []) for r in rows or [] if isinstance(r, dict))


def dedupe(scorers):
    """One goal printed twice is one goal: same side, same player, same minute, same type.

    The key is exactly (side, norm(player_name_ar), minute, type or 'normal'), so a goal is only ever dropped when
    all four are equal: two different players in one minute are two goals, one player at two minutes is two goals,
    a penalty and a goal are two entries, and an entry with no name is never dropped at all.
    """
    out, seen = [], set()
    for e in scorers or []:
        key = (e.get('side'), norm(e.get('player_name_ar')), e.get('minute'), e.get('type') or 'normal')
        if e.get('player_name_ar') and key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


def one_own_goal(scorers, page_goals, final=None):
    """An own goal recorded on both sides is one goal: it belongs to the side that benefits.

    Dropping one blindly can leave the card crediting an own goal to the team that conceded it, so
    the side kept is the one the page names for that own goal; when the page has no own goal for the player, the side
    whose count is still short of its score keeps it. Returns (scorers, dropped).
    """
    by_player = {}
    for i, e in enumerate(scorers):
        if (e.get('type') or '') == 'own' and e.get('player_name_ar'):
            # 2026-12-16 (parent 09:52 Cairo): a scorer is a person, so his name is bucketed by the one matcher.
            # This module folded it itself, so one man spelled two ways was two buckets and an own goal recorded on
            # both sides could be counted twice.
            by_player.setdefault(person_name.norm(e['player_name_ar']), []).append(i)
    drop = set()
    for name, idxs in by_player.items():
        sides = set(scorers[i].get('side') for i in idxs)
        if len(sides) < 2:
            continue
        page_side = [g['side'] for g in (page_goals or [])
                     if g['type'] == 'own' and person_name.norm(g['player']) == name]
        if page_side:
            keep = page_side[0]
        elif isinstance(final, list) and len(final) == 2:
            short = {'home': final[0] - goal_count(scorers, 'home'), 'away': final[1] - goal_count(scorers, 'away')}
            keep = max(('home', 'away'), key=lambda s: (short[s], s == scorers[idxs[0]].get('side')))
        else:
            keep = scorers[idxs[0]].get('side')
        for i in idxs:
            if scorers[i].get('side') != keep:
                drop.add(i)
    if not drop:
        return scorers, 0
    return [e for i, e in enumerate(scorers) if i not in drop], len(drop)


def _other_script(a, b):
    """True when one name is written in Arabic and the other in Latin: one goal, two spellings.

    The same-minute fallback answers for an entry another source left unnamed, and for
    the same goal under another script. It does not answer for two different players in the same printed minute -
    stoppage time prints 90 twice, and merging those two lost a goal (Crystal Palace 2-3 Hull).
    """
    if not a or not b:
        return False
    return bool(ARABIC.search(a)) != bool(ARABIC.search(b))


def seed_from_page(row, fg_goals):
    """A goal list for a fixture only FilGoal has listed, taken from its own match page.

    Two finished rows sat as not_parsed with a FilGoal page in hand - a page is work we
    can do, not a reason. The goals are published as single_source_filgoal_only because that is what they are: one
    source names them. The page is refused unless its goals add up to the score, the same guard the merge applies,
    and a page with no goal on it seeds nothing.
    """
    goals = [g for g in (fg_goals or []) if g.get('type') == 'goal' and g.get('player') and g.get('side')]
    if not goals:
        return None
    fs = row.get('final_score')
    if isinstance(fs, list) and len(fs) == 2 and all(isinstance(x, int) for x in fs):
        counted = [0, 0]
        for g in goals:
            counted[0 if g['side'] == 'home' else 1] += 1
        if counted != [fs[0], fs[1]]:
            return None
    out = dict(row)
    out['scorers'] = [{'player_name_ar': g['player'], 'side': g['side'], 'minute': g.get('minute'),
                       'state': 'single_source_filgoal_only', 'source': 'filgoal_page'} for g in goals]
    out['scorers_state'] = 'parsed'
    out['scorers_source'] = 'filgoal_page'
    out['note'] = ('goals read off the FilGoal match page at %s: no other source lists this fixture, and the page '
                   'names %d goal(s) that add up to the published score' % (now_utc(), len(goals)))
    return out


def mark_no_page(rows, page_keys, at_utc=None):
    """A finished row nobody can read is absence with a name, not a hole.

    Five finished rows carried a result, no goal list and no reason, so they counted as
    `missing` - "we are short" - when the truth is that no FilGoal page exists for the fixture at all. The reason is
    written on the row, with the date it was established, so the count stays honest and the row stops being debt.
    """
    at = at_utc or now_utc()
    marked = 0
    for row in rows:
        if str(row.get('status') or '').lower() != 'finished':
            continue
        fs = row.get('final_score')
        if not (isinstance(fs, list) and len(fs) == 2 and any(isinstance(x, int) and x > 0 for x in fs)):
            continue
        sc = row.get('scorers')
        # a name is a name under either key the two files use: this file's own entries carry player_name_ar, and
        # reading only `player` marked rows that name every goal as if they named none (the test caught it).
        if isinstance(sc, dict):
            entries = [e for side in ('home', 'away') for e in (sc.get(side) or []) if isinstance(e, dict)]
        else:
            entries = [e for e in (sc or []) if isinstance(e, dict)]
        named = any(e.get('player') or e.get('player_name_ar') for e in entries)
        if named or row.get('match_key') in page_keys:
            continue
        row['scorers_state'] = 'no_filgoal_page'
        row['no_filgoal_page'] = {'reason': 'no FilGoal match page exists for this fixture',
                                  'read_at_utc': at}
        marked += 1
    return marked


def agree_from_filgoal(scorers, fg_goals):
    """The other direction: a goal the file carries from ysscores alone, named again by FilGoal's own page.

    Merge_row reads the ys page, so a goal only ysscores named could never be confirmed
    even when FilGoal has it. This is the same agreement rule with the two sources swapped: same side, same name, a
    minute either way. Only a single_source_ysscores goal is upgraded - a filgoal-only goal confirmed by a FilGoal
    page is still one source. Own goals are skipped: the page prints the side of the player who put it in, the file
    prints the side that was credited, and the two have not been verified to agree, so matching them would be a
    guess dressed as a confirmation.
    """
    used = set()
    for g in fg_goals or []:
        if g.get('type') != 'goal' or not g.get('player'):
            continue
        hit = None
        for i, e in enumerate(scorers):
            if i in used or e.get('side') != g.get('side') or not e.get('player_name_ar'):
                continue
            if not person_name.same_name(e['player_name_ar'], g['player']):
                continue
            em, gm = e.get('minute'), g.get('minute')
            if em is None or gm is None or abs(em - gm) <= 1:
                hit = i
                break
        if hit is None:
            continue
        used.add(hit)
        if scorers[hit].get('state') == 'single_source_ysscores':
            scorers[hit]['state'] = 'two_source_agree'
            scorers[hit]['unverified'] = False
    return scorers


def merge_row(row, page_goals, fg_goals=None):
    """Add what the page has and the file does not, name what the file has but could not name. Returns (row, report)."""
    scorers = [dict(e) for e in (row.get('scorers') or [])]
    before = {'home': goal_count(scorers, 'home'), 'away': goal_count(scorers, 'away')}
    added = named = 0
    used = set()
    for g in page_goals:
        hit = None
        agreed = False
        # 1. the same goal, named the same way: allow a minute either side (the two sources disagree by one)
        for i, e in enumerate(scorers):
            et = e.get('type') or 'normal'
            if i in used or e.get('side') != g['side'] or not (et == g['type'] or et == 'normal'):
                continue
            if not g['player'] or norm(e.get('player_name_ar')) != norm(g['player']):
                continue
            em = e.get('minute')
            if em is None or abs(em - g['minute']) <= 1:
                hit = i
                agreed = True
                break
        # 2. the same goal under another spelling (Arabic here, Latin there): one unused entry at that minute
        if hit is None:
            # a named entry is not this goal. Stoppage time prints the same minute
            # twice (Crystal Palace 2-3 Hull, both home goals at 90), and merging the second into the first lost
            # it - the page read five goals and the row kept four. The fallback is for an entry that came from
            # another source without a name, so it only answers when the entry has none.
            same = [i for i, e in enumerate(scorers)
                    if i not in used and e.get('side') == g['side']
                    and (e.get('type') or 'normal') in (g['type'], 'normal') and e.get('minute') == g['minute']
                    and (not e.get('player_name_ar') or _other_script(e.get('player_name_ar'), g.get('player')))]
            if len(same) == 1:
                hit = same[0]
        if hit is None:
            # 2026-12-14 (parent 09:28 Cairo): every goal this loop added was labelled `single_source_ysscores`,
            # including the ones the 365 fallback produced - a field that says one source while the goal came from
            # another. The label now follows the goal's own `source`.
            scorers.append({'player_name_ar': g['player'], 'side': g['side'], 'minute': g['minute'], 'added': None,
                            'type': g['type'], 'photo': g['photo'], 'assist_ar': g.get('assist'),
                            'state': ('single_source_365scores' if (g.get('source') == '365scores')
                                      else 'single_source_ysscores'),
                            'unverified': False,
                            **({'name_reason': g['name_reason']} if g.get('name_reason') else {})})
            added += 1
            continue
        used.add(hit)
        e = scorers[hit]
        if (e.get('type') or 'normal') == 'normal' and g['type'] != 'normal':
            e['type'] = g['type']   # the page knows a penalty or an own goal; a tick goal event does not
        # two sources naming the same goal is the agreement this label exists for, and it
        # was only ever written when the file could not name the goal at all - so all 1108 goals in the published
        # lane read single_source_*, and not one read two_source_agree. Rule 1 above is that agreement: same side,
        # same name, a minute either way. Reaching it is what makes the state two_source_agree. Rule 2 is a
        # same-minute match under another spelling, which is not two sources naming one goal, so it leaves the
        # state exactly as the file published it rather than upgrading a guess.
        if agreed and g.get('player') and e.get('player_name_ar'):
            e['state'] = 'two_source_agree'
            e['unverified'] = False
        if not e.get('player_name_ar') and g['player']:
            e['player_name_ar'] = g['player']
            e['photo'] = e.get('photo') or g['photo']
            e['state'] = 'two_source_agree'
            e['unverified'] = False
            named += 1
        elif e.get('minute') is None and g['minute'] is not None:
            e['minute'] = g['minute']
    if fg_goals:
        scorers = agree_from_filgoal(scorers, fg_goals)
    scorers = dedupe(scorers)
    scorers, _own_dropped = one_own_goal(scorers, page_goals, row.get('final_score'))
    scorers.sort(key=lambda e: (e.get('minute') is None, e.get('minute') or 0, e.get('side') or ''))
    after = {'home': goal_count(scorers, 'home'), 'away': goal_count(scorers, 'away')}
    # 2026-12-07: a Latin name the feed printed is replaced with the map's Arabic spelling where the map has
    # one. This runs after dedupe and the own-goal pass, so it changes what a row prints and never how many goals a
    # row has: a display fix that moved a count would be the wrong kind of fix.
    _filled = fill_names_from_map(scorers, *load_name_map())
    # a name the map cannot translate stays Latin, and Latin does not belong in the Arabic
    # field. It moves to name_latin and the Arabic field says it has nothing, so a screen shows no Latin under a
    # heading that promises Arabic.
    _moved = move_latin_names(scorers)
    out = dict(row)
    # 2026-12-12 (parent): the list a card draws holds goals. A disallowed goal and a missed penalty are events on the
    # same page and neither is a goal, and they were published inside `scorers` with a `type` beside them, on the
    # reasoning that every count goes through `goal_count`. A consumer that draws the list and not the type prints a
    # goal that never happened: measured on the served centre at 13:19Z, 37 entries were typed `disallowed` and 9
    # `penalty_missed`, and a match that finished 2-1 is drawn with three goals. Both keep their place on the row, in
    # `not_goals` with their own `type`, where a reader can still find them and a card cannot draw them as goals.
    _not_goals = [g for g in scorers if (g.get('type') or '') in NOT_A_GOAL_TYPES]
    out['scorers'] = [g for g in scorers if (g.get('type') or '') not in NOT_A_GOAL_TYPES]
    if _not_goals:
        out['not_goals'] = _not_goals
    # the page was read for this row, so the row is parsed whatever the list came out as (an empty list from a
    # page with no goal events is a parsed row that found no goals, and it says so here)
    out['scorers_state'] = 'parsed'
    rep = {'added': added, 'named': named, 'before': before, 'after': after,
           'dropped': max(0, (before['home'] + before['away']) - (after['home'] + after['away']))}
    if _filled:
        rep['names_filled_from_map'] = _filled
    return out, rep


NAME_MAP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'player_names_ar.json')
ARABIC = re.compile(r'[\u0600-\u06FF]')


def load_name_map(path=None):
    """The repo's own name map: Latin name -> Arabic name, with the 365scores athlete page it came from.

    Four rows of match_scorers print Latin names in an Arabic feed. Names come from a source or they
    stay as the feed printed them - nothing here transliterates by ear. An entry counts only when the map carries the
    Arabic spelling and the athlete page it was read from; a name the map has not resolved is left alone.
    """
    try:
        with open(path or NAME_MAP, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}, {}
    by_name, by_id = {}, {}
    # 2026-12-12: `by_id.setdefault(str(aid), v)` kept whichever entry the map listed first when two Latin names
    # carried one athlete id, so a goal could be named from a coin toss - and nothing counted it. An id that two
    # spellings claim does not name a player, so it names nobody: the entry is refused, and refused out loud.
    _refused = {}
    for name, v in (doc.get('names') or {}).items():
        ar = (v.get('ar') or '').strip()
        if not ar or not (name or '').strip():
            continue
        by_name[name.strip().lower()] = v
        aid = v.get('athlete_id')
        if not aid:
            continue
        k = str(aid)
        if k in _refused:
            continue
        if k in by_id:
            if (by_id[k].get('ar') or '').strip() != ar:
                _refused[k] = (by_id[k], v)
                by_id.pop(k, None)
            continue
        by_id[k] = v
    if _refused:
        print('name map: %d athlete id(s) carry two Arabic spellings; not used for naming: %s'
              % (len(_refused), ', '.join(sorted(_refused))))
    return by_name, by_id


def athlete_id_of(photo):
    """The athlete id the photo URL carries (imagecache/.../Athletes/<id>), or None."""
    m = re.search(r'/Athletes/(\d+)', photo or '')
    return m.group(1) if m else None


def move_latin_names(scorers):
    """A name still in Latin after the map is not an Arabic name: it moves to name_latin, and the Arabic field is null.

    209 scorer rows printed a Latin name in player_name_ar. The map fills what it knows; what
    is left is kept in name_latin (with the reason recorded) instead of being printed as if it were Arabic.
    """
    moved = []
    for e in scorers or []:
        name = (e.get('player_name_ar') or '').strip()
        if not name or ARABIC.search(name):
            continue
        # 2026-12-14 (parent 09:40 Cairo): a Latin name is not an invention - it is what the source printed - and a
        # goal that shows a player in Latin is better than a goal that shows no player at all. It lives in
        # `player_name_latin`, the field the repo's `_ar`/`_latin` pairing gives `player_name_ar` (arabic_fields.PAIRS
        # pairs `name_ar` with `name_latin`; the sibling of `player_name_ar` is `player_name_latin`), and every name
        # field is written with the source that printed it.
        e['player_name_latin'] = name
        e['player_name_lang'] = 'latin'
        e['player_name_latin_source'] = e.get('player_name_latin_source') or e.get('name_source') or 'the source that printed the goal'
        e['name_latin'] = name                 # the pre-2026-12-14 spelling, kept so an older reader still finds it
        e['name_lang'] = 'latin'
        e['name_ar_missing'] = 'no Arabic spelling for this name in the name map'
        e['player_name_ar'] = None
        moved.append(name)
    return moved


def fill_names_from_map(scorers, by_name, by_id):
    """Replace a Latin-only name with the map's Arabic spelling when the map has it. Returns the names filled.

    Matched on the athlete id first, because that is the identity both the feed and the map agree on, then on the
    exact Latin name. The Latin name the feed printed is kept in name_latin, and the page the Arabic came from is kept
    in name_ar_source, so a reader can check the spelling without leaving the file.
    """
    filled = []
    for e in scorers or []:
        name = (e.get('player_name_ar') or '').strip()
        if not name or ARABIC.search(name):
            continue
        hit, how = None, None
        aid = athlete_id_of(e.get('photo'))
        if aid and aid in by_id:
            hit, how = by_id[aid], 'athlete_id'
        if hit is None:
            cand = by_name.get(name.lower())
            if cand and cand.get('ar'):
                hit, how = cand, 'exact_name'
        if hit is None:
            continue
        e['name_latin'] = name
        e['player_name_ar'] = hit['ar'].strip()
        e['name_lang'] = 'ar'
        e['name_ar_matched_by'] = how
        if hit.get('source_url') or hit.get('source'):
            e['name_ar_source'] = hit.get('source_url') or hit.get('source')
        filled.append(name)
    return filled


def refill_names(scorers, by_name, by_id):
    """Name a goal that was written before the map knew it, using only what the row and the map already hold.

    The map is rebuilt after the scorer rows are, and a finished match is never read again,
    so a goal whose Arabic name landed in the map later keeps `player_name_ar: null` for good. On 2026-12-09 that was
    64 of 92 unnamed goals. Nothing here reads the network and nothing here guesses: the Latin name and the athlete id
    are already on the row, the map is the only thing consulted, and a goal the map still cannot name keeps its
    reason and is counted.
    """
    filled = []
    for e in scorers or []:
        if (e.get('player_name_ar') or '').strip():
            continue
        latin = (e.get('name_latin') or '').strip()
        if not latin:
            continue
        aid = athlete_id_of(e.get('photo'))
        hit, how = None, None
        if aid and aid in by_id:
            hit, how = by_id[aid], 'athlete_id'
        if hit is None and latin.lower() in by_name:
            hit, how = by_name[latin.lower()], 'exact_name'
        if hit is None or not ARABIC.search(hit.get('ar') or ''):
            continue
        e['player_name_ar'] = hit['ar'].strip()
        e['name_lang'] = 'ar'
        e['name_ar_matched_by'] = how
        if hit.get('source_url') or hit.get('source'):
            e['name_ar_source'] = hit.get('source_url') or hit.get('source')
        e.pop('name_ar_missing', None)
        filled.append(latin)
    return filled


def get(url, pace, budget, last=[0.0], stats=None):
    wait = pace - (time.time() - last[0])
    if last[0] and wait > 0:
        time.sleep(wait)
    last[0] = time.time()
    if stats is not None:
        if stats['seconds'] > budget:
            stats['budget_stop'] = True
            return None
        stats['requests'] += 1
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        if stats is not None:
            stats['http_error'] = e.code
            if e.code in (403, 429):
                # the source is rate limiting us: stop fetching, keep what this run already has, and let the next
                # run continue. Never hammer it.
                stats['stop'] = True
        return None
    except Exception:
        return None


def needs_work(row):
    """True when the row still has a goal the page could name, or a count that disagrees with its own score."""
    # a row nobody has parsed is work even when its score is 0-0: the count agrees with the score and there is no
    # name to fill, so without this a seeded goalless fixture would stay not_parsed for ever
    if row.get('scorers_state') != 'parsed':
        return True
    # the scheduled lane runs this with --skip-done, so a row that is parsed, fully
    # named and agrees with its score was never fetched again, and its goals kept the single_source state they were
    # seeded with for ever: 1087 of 1108 published goals sat single_source and no scheduled run could have changed
    # one of them. The merge reads the ys page and adds what the file does not have, so the goals it can confirm
    # are the ones the file carries alone. A row with a filgoal-only goal still has work.
    if any(e.get('state') == 'single_source_filgoal_only' for e in (row.get('scorers') or [])):
        return True
    if any(not e.get('player_name_ar') for e in (row.get('scorers') or [])):
        return True
    fs = row.get('final_score')
    if isinstance(fs, list) and len(fs) == 2 and None not in fs:
        return goal_count(row.get('scorers'), 'home') != fs[0] or goal_count(row.get('scorers'), 'away') != fs[1]
    return True


CENTRE_GOAL_TYPE = {'goal': 'normal', 'penalty_goal': 'penalty', 'own_goal': 'own'}


def centre_scorer_rows(m, h, a):
    """The goals the centre already carries for a finished fixture, in this file's own flat shape.

    The seed copied the score and dropped the goals, so 342 rows sat not_parsed while
    match_center.json - the very file the seed reads - already carried every scorer's name, minute and photo.
    Nothing is inferred here: a row is parsed only when the goals the centre lists add up to the score it lists, and
    a fixture whose lists disagree with its own score is left for a person (needs_review) instead of published.
    """
    sc = m.get('scorers')
    if not isinstance(sc, dict):
        if h + a == 0:
            return {'rows': [], 'state': 'parsed',
                    'note': 'the centre lists no goals and its score is 0-0, so the empty list is the answer'}
        return {'rows': [], 'state': 'not_parsed',
                'note': 'the centre carries no scorers for this fixture, so it stays not_parsed rather than guessed'}
    home = sc.get('home') or []
    away = sc.get('away') or []
    # 2026-12-08: a centre row whose two lists are empty has no list to disagree with. Calling that
    # 'needs_review' told the file a disagreement existed when the truth was that nobody had read the fixture, and
    # it parked 15 rows in a queue no job walks: needs_review is a person, not_parsed is the fetch. Measured that
    # night: 15 rows dated 2026-12-07, every one with an empty object and a live-lane score, all sitting in the
    # human queue while the fetch queue would have picked them up.
    if not home and not away:
        return {'rows': [], 'state': 'not_parsed',
                'note': ('the centre carries an empty scorer object against a %d-%d, so there is no list to '
                         'disagree with; the row stays not_parsed until a page is read' % (h, a))}
    out = []
    for side, goals in (('home', home), ('away', away)):
        for g in goals:
            out.append({'player_name_ar': g.get('player'), 'side': side, 'minute': g.get('minute'),
                        'added': None, 'type': CENTRE_GOAL_TYPE.get(g.get('type'), 'normal'),
                        'photo': g.get('photo'), 'assist_ar': None,
                        'state': 'single_source_filgoal_only', 'unverified': False,
                        'audit_possible_flattened': False})
    # A goal the centre prints twice is one goal here too, and the count check has to run on the list this file
    # would publish. Checked on the raw lengths first, a duplicated goal passed: eight entries for a 6-2 score looked
    # like eight goals, two of them were the same goal, and two real scorers were lost. Deduped, that row no longer
    # adds up, so it is held for a person instead of published (nothing is guessed, and a list that
    # disagrees with its own score is needs_review).
    raw = len(out)
    out = dedupe(out)
    printed_twice = raw - len(out)
    if (sum(1 for e in out if e['side'] == 'home') != h or sum(1 for e in out if e['side'] == 'away') != a):
        return {'rows': [], 'state': 'needs_review',
                'note': ('the centre lists %d home and %d away goals%s against a %d-%d score, so its list disagrees '
                         'with its own score and none of it is published'
                         % (len(home), len(away),
                            (' (%d of them a goal printed twice)' % printed_twice) if printed_twice else '', h, a))}
    return {'rows': out, 'state': 'parsed', 'note': 'the goals are the ones the centre already carried'}


def CENTRE_SCOPE(table_path=None, favorites_path=None):
    """(shown, favourite ids) - the same ceiling the centre applies, read from the same two files.

    the 34 competitions are the ceiling and his three clubs are the exception.
    An unreadable table returns (None, set()) and nothing is skipped, because a broken read is not an instruction.
    """
    shown = None
    try:
        with open(table_path or os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8') as f:
            doc = json.load(f) or {}
        shown = {(n or '').strip() for n in doc.get('followed') or [] if (n or '').strip()}
        shown |= {(e.get('centre_string') or '').strip() for e in doc.get('entries') or []
                  if e.get('render') == 'show'}
    except Exception as e:                 # noqa: BLE001
        print('scope: alias table unreadable (%s) - no fixture is skipped for being out of scope' % e)
    fav = set()
    try:
        with open(favorites_path or os.path.join(ROOT, 'favorites_fixtures.json'), encoding='utf-8') as f:
            fav = {str(v) for v in ((json.load(f) or {}).get('team_ids') or {}).values() if v}
    except Exception:                      # noqa: BLE001
        pass
    return shown, fav


def drop_out_of_scope_rows(doc, shown, fav_ids, hidden=(), path=None):
    """Delete the rows outside his 34 competitions from this file, his three clubs excepted.

    a goal row for a match that is not on the screen still costs the device
    bytes and time, and can still surface in a scorers list. Same ceiling as the centre, same exception, same
    reason word, and every deleted row is written down by key so the shrink guard can tell a deletion from a fault.
    """
    if shown is None:
        return []
    hidden = set(hidden or ())
    kept, dropped, unresolved = [], [], []
    for row in doc.get('rows') or []:
        comp = competition_display.competition_of(row)
        # only an explicitly hidden competition is deleted: an unclassified string is kept, never guessed away
        if comp in shown or (fav_ids and fav_ids & set(str(row.get('match_key') or '').split('|'))):
            kept.append(row)
            continue
        if comp not in hidden:
            row['scope_unresolved'] = ('this competition string is not in his 34 and the alias table has never '
                                       'classified it, so the row is kept and flagged (checked %s)' % now_utc())
            unresolved.append(comp)
            kept.append(row)
            continue
        dropped.append({'match_key': row.get('match_key'), 'competition': comp, 'competition_ar': comp,
                        'reason': 'out_of_scope_34', 'at_utc': now_utc()})
    if unresolved:
        print('scope: %d row(s) kept with scope_unresolved (%s)'
              % (len(unresolved), '; '.join(sorted(set(unresolved)))))
    if dropped or unresolved:
        doc['rows'] = kept
        try:
            with open(path or os.path.join(ROOT, 'data', 'scope_dropped_scorers.json'), 'w', encoding='utf-8') as f:
                json.dump({'schema': 1, 'generated_at': now_utc(),
                           'note': ('rows deleted from match_scorers.json for being outside his 34 competitions. '
                                    'A match of Al Ahly, Real Madrid or Manchester United is never in this list.'),
                           'rows': dropped}, f, ensure_ascii=False, indent=1)
        except OSError as e:
            print('scope: could not record the dropped rows (%s)' % e)
    return dropped


def CENTRE_HIDDEN(table_path=None):
    """The competition strings the alias table marks hidden. Absence from the table is never hidden here."""
    try:
        with open(table_path or os.path.join(ROOT, 'data', 'competition_alias_table.json'), encoding='utf-8') as f:
            doc = json.load(f) or {}
    except Exception:                      # noqa: BLE001
        return set()
    shown = {(n or '').strip() for n in doc.get('followed') or [] if (n or '').strip()}
    shown |= {(e.get('centre_string') or '').strip() for e in doc.get('entries') or []
              if e.get('render') == 'show'}
    return {(e.get('centre_string') or '').strip() for e in doc.get('entries') or []
            if e.get('render') == 'hide'} - shown


def seed_from_centre(doc, nows=None, centre=None):
    """Give the job a row for every finished fixture the centre carries and the file does not have.

    The job started from its own published file and never read the centre, so a fixture the centre
    finished after the file was seeded (2026-12-06T00:23) was invisible to it for ever - 101 finished matches with a
    real score, 94 with a source_url, and not one scorer row written. Reading the current centre is the fix; hunting
    the source for a bug was not. Additive: a row that exists is never touched, and a fixture the centre has not
    finished is not seeded."""
    if centre is None:
        try:
            centre = json.load(open(CENTRE, encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - no centre, nothing to seed
            return doc, 0
    nows = nows or now_utc()
    rows = doc.setdefault('rows', [])
    have = {r.get('match_key') for r in rows}
    # a fixture outside his 34 competitions is not seeded, so the goal lane is
    # never pointed at it. His three clubs are the exception and are seeded in any competition.
    shown, fav_ids = CENTRE_SCOPE()
    skipped = 0
    added = 0
    for m in centre.get('matches') or []:
        key = m.get('match_key')
        if not key or key in have or (m.get('status') or '').lower() != 'finished':
            continue
        if shown is not None and (m.get('competition_ar') or '').strip() not in shown \
                and not (fav_ids & set(str(key).split('|'))):
            skipped += 1
            continue
        sc = m.get('score') or {}
        h, a = sc.get('home'), sc.get('away')
        if not isinstance(h, int) or not isinstance(a, int):
            continue
        parts = key.split('|')
        # the centre carries no ysscores match id, and this used to fall back to the first 'ys:'
        # part of the match key - which is a TEAM id, not a match id. 340 of the 342 seeded rows therefore asked for
        # /ar/match/<team id>/x and got a 404 that read like a dead source. The row keeps null instead, and the goals
        # it can already have come from the centre's own scorer lists.
        ys = m.get('ys_match_id') or None
        got = centre_scorer_rows(m, h, a)
        row = {'match_key': key, 'match_key_source': 'match_center',
               'date': m.get('date') or parts[0], 'kickoff_utc': m.get('kickoff_utc'),
               'competition': m.get('competition_ar'), 'competition_ar': m.get('competition_ar'), 'home_name_ar': m.get('home_ar'),
               'away_name_ar': m.get('away_ar'),
               # 2026-12-19 (parent 12:47 EET): these two carried `parts[2]`/`parts[3]` - the `ys:` TEAM ids from
               # the match key - under a field named slug. Any reader that built a URL from them asked for
               # /ar/match/<team id> and got a 404, which is how 340 of 342 seeded rows came to look like a dead
               # source. A field that holds the key under a slug's name is worse than a field that holds null: the
               # name promises something the value is not. The real slug is written when the page is actually read.
               'home_slug': None,
               'away_slug': None,
               'filgoal_id': None, 'ys_match_id': ys, 'final_score': [h, a],
               # scorers is a list on every row and is never null; scorers_state says which of the three answers a
               # row carries: parsed (the goals are here), needs_review (the source disagrees with itself),
               # not_parsed (no source has reached this match yet).
               'scorers': got['rows'], 'scorers_state': got['state'],
               'note': ('seeded from match_center at %s: the centre had this fixture finished and the file had no '
                        'row, so the job could never reach it. %s' % (nows, got['note']))}
        if got['state'] == 'parsed':
            row['scorers_source'] = 'match_center'
        rows.append(row)
        have.add(key)
        added += 1
    if skipped:
        print('scope: %d finished fixture(s) not seeded (outside his 34, not one of his three clubs)' % skipped)
    return doc, added


def repair_from_centre(doc, centre=None, live=None):
    """Fill the rows the file already carries from the centre, and drop a team id that was written as a match id.

    Seed_from_centre never touches a row that exists, so the 342 rows already published stayed
    empty even though match_center.json - the file this job reads - carried their goals all along. This is the same
    reading as the seed, applied to the rows that are already there: a row is parsed when the centre's goals add up
    to the centre's score, held for review when they do not, and left not_parsed when the centre has nothing.

    It also clears the ys_match_id that the old seed filled with the home team's id: 340 of the 342 carried one, and
    /ar/match/<team id>/x answers 404, which read as a dead source when the id was simply the wrong kind of id.
    """
    if centre is None:
        try:
            centre = json.load(open(CENTRE, encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - no centre, nothing to repair
            return doc, {'parsed': 0, 'needs_review': 0, 'team_id_cleared': 0, 'match_id_recovered': 0,
                         'untouched': 0}
    if live is None:
        try:
            live = json.load(open(LIVE, encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - no live file, the team id is only cleared
            live = {}
    by = {m.get('match_key'): m for m in centre.get('matches') or []}
    # match_center carries no ysscores match id at all; match_live carries the real one on the same match_key
    # (6050016, 5795535 - the same seven-digit shape the rows that already parse use). Read it rather than leave the
    # row with a cleared field: on 2026-12-07 that recovered a real id for 233 of the 342.
    live_ids = {}
    for m in (live.get('matches') or live.get('rows') or []):
        if m.get('match_key') and m.get('ys_match_id'):
            live_ids[m['match_key']] = str(m['ys_match_id'])
    counts = {'parsed': 0, 'needs_review': 0, 'team_id_cleared': 0, 'match_id_recovered': 0, 'untouched': 0,
              'date_from_centre': 0}
    for row in doc.get('rows') or []:
        key = row.get('match_key')
        # the centre owns a fixture's key, its date and its kickoff. A row that
        # keeps its own copy of them drifts: this file carried 2026-12-03 for 2026-12-02|23:00|ys:10077|ys:10089
        # while the centre's key, canon and kickoff all said 2026-12-02, and the gate's date_disagrees_with_kickoff
        # check named it. Same rule build_match_stats.py applies at :1120-1123, so the two files cannot disagree.
        # This runs before the parsed-row skip: a row with goals is exactly the row that keeps a stale date longest.
        _c = by.get(key)
        if _c and (str(_c.get('date') or '')[:10] != str(row.get('date') or '')[:10]
                   or _c.get('kickoff_utc') != row.get('kickoff_utc')):
            if _c.get('date'):
                row['date_from_centre'] = {'was': row.get('date'), 'at_utc': now_utc()}
                row['date'] = _c.get('date')
            row['kickoff_utc'] = _c.get('kickoff_utc')
            counts['date_from_centre'] += 1
        team_ids = set()
        for side in ('home_slug', 'away_slug'):
            v = row.get(side) or ''
            if v.startswith('ys:'):
                team_ids.add(v[3:])
        if row.get('ys_match_id') and str(row['ys_match_id']) in team_ids:
            real = live_ids.get(key)
            row['ys_match_id'] = real
            # 2026-12-17 (measured on the served file at 12:52Z): 190 of the 218 rows that published a 365 number
            # with no source came through this line - the value is read from match_live.json and nothing said so.
            # A value written here names where it was read, or the field is a number nobody can check.
            if real:
                row['ys_match_id_source'] = 'match_live.json'
            row['ys_match_id_note'] = (
                '2026-12-07: the value here was the home team id, not a match id - the old seed took the first ys: '
                'part of the match key, and match_live.json records that same number as ys_home_team_id. '
                + ('It is replaced with the match id match_live carries for this fixture' if real else
                   'match_live carries no match id for this fixture either, so the field is empty rather than wrong'))
            counts['team_id_cleared'] += 1
            if real:
                counts['match_id_recovered'] += 1
        if row.get('scorers_state') == 'parsed':
            continue
        m = by.get(key)
        if not m:
            counts['untouched'] += 1
            continue
        fs = row.get('final_score') or [0, 0]
        got = centre_scorer_rows(m, fs[0], fs[1])
        if got['state'] == 'parsed':
            row['scorers'] = got['rows']
            row['scorers_state'] = 'parsed'
            row['scorers_source'] = 'match_center'
            row['note'] = ('goals read from match_center.json at %s: the centre already carried them and the row had '
                           'none' % now_utc())
            counts['parsed'] += 1
        elif got['state'] == 'needs_review' and row.get('scorers_state') != 'needs_review':
            row['scorers'] = []
            row['scorers_state'] = 'needs_review'
            row['note'] = ('held for review at %s: %s' % (now_utc(), got['note']))
            counts['needs_review'] += 1
        else:
            counts['untouched'] += 1
    return doc, counts



def _ys_urls(obj, out):
    if isinstance(obj, dict):
        for v in obj.values():
            _ys_urls(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _ys_urls(v, out)
    elif isinstance(obj, str):
        out.update(YS_MATCH_URL.findall(obj))
    return out


def repo_match_ids(keys, root=None):
    """The ysscores match id another file in this repo already records for each match key.

    After the centre repair, 86 rows were still not_parsed and only 14 of them are actually missing
    an id - the rest sit in the same repo as the fixture, with the match page URL or ys_match_id written by the lane
    that read them. Reading it here is mechanical, not a scrape: nothing is fetched and nothing is guessed.

    Returns (ids, conflicts): ids maps match key to (id, source file), conflicts maps match key to the pairs that
    disagree, and a key in conflicts is never also in ids. Two files naming two ids for one fixture is not something
    this job settles on its own; the caller holds those rows for review.
    """
    root = root or ROOT
    keys = set(k for k in keys if k)
    per = dict((src, {}) for src in ID_SOURCES)

    def team_ids_of(key):
        # the match key's own ys: parts are TEAM ids: a lane that wrote one into a field named ys_match_id is not
        # naming a second match page, and reading it as one held the fixture for review against itself
        return set(p[3:] for p in str(key or '').split('|') if p.startswith('ys:'))

    def add(src, key, vals):
        skip = team_ids_of(key)
        vals = [str(v) for v in vals if v and str(v) not in skip]
        if key in keys and vals:
            per[src].setdefault(key, set()).update(vals)

    def walk(obj, src):
        if isinstance(obj, dict):
            mk = obj.get('match_key')
            if mk in keys:
                if obj.get('ys_match_id'):
                    add(src, mk, [obj['ys_match_id']])
                for field in ('source_url', 'url', 'verified_url'):
                    if isinstance(obj.get(field), str):
                        add(src, mk, YS_MATCH_URL.findall(obj[field]))
                score = obj.get('score')
                if isinstance(score, dict) and isinstance(score.get('verified_url'), str):
                    add(src, mk, YS_MATCH_URL.findall(score['verified_url']))
            for v in obj.values():
                walk(v, src)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, src)

    for src in ('match_channels.json', 'match_center.json', 'channel_ys_layer.json', 'match_live.json'):
        try:
            walk(json.load(open(os.path.join(root, src), encoding='utf-8')), src)
        except Exception:                  # noqa: BLE001 - a file this repo does not carry is not an error here
            continue
    # match_details holds one file per fixture, named straight from its match key: open the ones this build needs
    # instead of the whole directory.
    ddir = os.path.join(root, 'match_details')
    for key in keys:
        try:
            page = json.load(open(os.path.join(ddir, key.replace('|', '_').replace(':', '_') + '.json'),
                                  encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - no detail page for this fixture
            continue
        add('match_details', key, _ys_urls(page, set()))

    ids, conflicts = {}, {}
    for key in keys:
        chosen = None
        for src in ID_SOURCES:
            vals = per[src].get(key) or set()
            if not vals:
                continue
            if len(vals) > 1:
                conflicts[key] = sorted((src, v) for v in vals)
                chosen = None
                break
            v = sorted(vals)[0]
            if chosen is None:
                chosen = (v, src)
            elif chosen[0] != v:
                conflicts[key] = [(chosen[1], chosen[0]), (src, v)]
                chosen = None
                break
        if key in conflicts:
            continue
        if chosen:
            ids[key] = chosen
    return ids, conflicts


def filgoal_page_ids(path=None):
    """match key -> the FilGoal match id data/filgoal_match_pages.json records for it, when a page was attached.

    The index also carries a row for every fixture the matcher tried and failed on, so only an attached page counts
    here: a fixture the matcher could not find is not a page a reader can open.
    """
    path = path or os.path.join(ROOT, 'data', 'filgoal_match_pages.json')
    try:
        with open(path, encoding='utf-8') as f:
            matches = (json.load(f) or {}).get('matches') or {}
    except Exception:                      # noqa: BLE001 - no index, no filgoal id, and nothing guessed
        return {}
    out = {}
    for key, v in matches.items():
        if not isinstance(v, dict) or v.get('error'):
            continue
        if v.get('filgoal_match_id'):
            out[key] = str(v['filgoal_match_id'])
    return out


def attach_repo_ids(doc, root=None, pages=None):
    """Give the not_parsed rows the match id another file in the repo already carries.

    The id is evidence that this fixture is <id> on ysscores; it is not evidence that the page returns events. This
    job fetches nothing here, so the row keeps its not_parsed state and says in the file where the id came from and
    that the page itself was not opened. A row the next run can now reach is the point: with an id, the ordinary
    fetch fills it.
    """
    want = []
    for row in doc.get('rows') or []:
        if row.get('scorers_state') != 'not_parsed' or not row.get('match_key'):
            continue
        team_ids = set()
        for side in ('home_slug', 'away_slug'):
            v = row.get(side) or ''
            if v.startswith('ys:'):
                team_ids.add(v[3:])
        if row.get('ys_match_id') and str(row['ys_match_id']) not in team_ids:
            continue
        want.append(row['match_key'])
    counts = {'filled': 0, 'needs_review': 0, 'unresolved': 0, 'filgoal_filled': 0}
    if not want:
        return doc, counts
    ids, conflicts = repo_match_ids(want, root=root)
    if pages is None:
        pages = filgoal_page_ids()
    for row in doc.get('rows') or []:
        key = row.get('match_key')
        if key not in want:
            continue
        if key in conflicts:
            pairs = conflicts[key]
            row['scorers'] = []
            row['scorers_state'] = 'needs_review'
            row['note'] = ('held for review at %s: the repo carries two different match ids for this fixture - %s - '
                           'and this job does not choose between them'
                           % (now_utc(), ', '.join('%s says %s' % (src, mid) for src, mid in pairs)))
            counts['needs_review'] += 1
            continue
        got = ids.get(key)
        if not got:
            # a FilGoal page is a second way into the same fixture, and the page index already says which one it is:
            # the row is no longer a fixture nothing was pointed at, so it stops counting as unresolved
            fgid = (pages or {}).get(key)
            if fgid and not row.get('filgoal_id'):
                row['filgoal_id'] = fgid
                row['filgoal_id_source'] = 'data/filgoal_match_pages.json'
                row['filgoal_id_note'] = (
                    '2026-12-10: id taken from the FilGoal page index, which records an attached page for this '
                    'fixture; the page itself was not opened here, so whether it lists goals is unknown until the '
                    'next fetch')
                counts['filgoal_filled'] += 1
                continue
            counts['unresolved'] += 1
            continue
        mid, src = got
        row['ys_match_id'] = mid
        row['ys_match_id_source'] = src
        row['ys_match_id_note'] = ('2026-12-07: id confirmed from %s in this repo, which records it for this fixture; '
                                   'the page itself was not opened in this pass, so whether it returns events is '
                                   'unknown until the next fetch' % src)
        counts['filled'] += 1
    return doc, counts


def reopen_false_id_conflicts(doc, root=None, pages=None):
    """Re-examine the rows held because two ids disagreed, now that a fixture's own team id is not a candidate.

    a row held on that conflict is re-checked after the team-id filter - one real id left
    and the row takes it, two real ids left and it stays held. The row records why it was reopened, what was kept
    and what was dropped, and nothing is reopened for any other reason: a held list that does not add up to its own
    score is a different finding and this pass never touches it.
    """
    counts = {'reopened': 0, 'still_conflicting': 0, 'no_id_left': 0}
    held = []
    for row in doc.get('rows') or []:
        if row.get('scorers_state') != 'needs_review' or not row.get('match_key'):
            continue
        if 'two different match ids' not in str(row.get('note') or ''):
            continue
        held.append(row['match_key'])
    if not held:
        return doc, counts
    ids, conflicts = repo_match_ids(held, root=root)
    if pages is None:
        pages = filgoal_page_ids()
    by_key = {r.get('match_key'): r for r in doc.get('rows') or []}
    for key in held:
        row = by_key.get(key)
        if row is None:
            continue
        if key in conflicts:
            counts['still_conflicting'] += 1
            continue
        got = ids.get(key)
        if not got:
            counts['no_id_left'] += 1
            continue
        mid, src = got
        team_ids = sorted(p[3:] for p in str(key).split('|') if p.startswith('ys:'))
        row['ys_match_id'] = mid
        row['ys_match_id_source'] = src
        row['scorers_state'] = 'not_parsed'
        row['id_conflict_resolved'] = {
            'at_utc': now_utc(),
            'kept': mid,
            'kept_from': src,
            'dropped': team_ids,
            'reason': ('the only other candidate was one of this fixture\'s own team ids (%s), which is not a match '
                       'id: with it dropped, one match id is left and the row is not in conflict with anything'
                       % ', '.join(team_ids) or 'none'),
        }
        row['note'] = ('held for review at %s and reopened at %s: the two candidates were a team id and the match '
                       'id, not two match ids, so the row is not in conflict (see id_conflict_resolved)'
                       % (row.get('note_at') or 'an earlier run', now_utc()))
        counts['reopened'] += 1
    return doc, counts


def normalize_scorers_lists(doc):
    """scorers is a list on every row; the unresolved state lives in scorers_state, never in the field's type.

    342 seeded rows carried scorers null with scorers_state not_parsed, and the file's own note
    said the field is a flat list and never null. A null and an empty list look the same to any reader that does not
    also read the state, so the state carries the difference and the field keeps its type. Returns the row count
    repaired.
    """
    fixed = 0
    for r in doc.get('rows') or []:
        if not isinstance(r.get('scorers'), list):
            r['scorers'] = []
            fixed += 1
        if 'scorers_state' not in r:
            r['scorers_state'] = 'parsed' if r['scorers'] else 'not_parsed'
    # 2026-12-08: a scored row with an empty list must never read as 'this match had no goals'.
    # goals_never_read says the list was never fetched. goals_incomplete says the source's own list was short
    # of its own score, so it is withheld rather than printed: an empty list says 'not known', a short list
    # says 'this is what happened', and the second is a lie the screen cannot show. A row that carries neither
    # flag, an empty list and a score above zero is a match the sources say had no goals.
    for r in doc.get('rows') or []:
        if r.get('scorers'):
            r.pop('goals_never_read', None)
            continue
        fs = r.get('final_score') or []
        try:
            total = int(fs[0]) + int(fs[1])
        except (IndexError, TypeError, ValueError):
            continue
        if total <= 0:
            continue
        if r.get('goals_incomplete'):
            r['goals_never_read'] = False
            continue
        if r.get('scorers_state') in ('not_parsed', 'needs_review'):
            r['goals_never_read'] = True
            if not r.get('goals_page') and r.get('source_url'):
                r['goals_page'] = r['source_url']
    return fixed


def dedupe_published_rows(doc):
    """A goal a row prints twice is one goal on the served file too, and the row then has to say so.

    Four rows carried the same goal twice - Harry Boyes 17' twice on a 6-2, and the same
    shape on three more - because the seed copied the centre's list as it stood and the length check ran before
    dedupe. repair_from_centre skips a row that is already parsed, so those rows were never revisited. This pass is
    the one that reaches them: the list is deduped, and because a deduped list no longer adds up to the row's own
    final_score the row is held for a person (needs_review with an empty list, the same shape the centre path
    publishes) instead of serving a duplicate as if it were a goal. Returns (doc, rows changed).
    """
    changed = 0
    for row in doc.get('rows') or []:
        scorers = row.get('scorers')
        if not isinstance(scorers, list) or not scorers:
            continue
        kept = dedupe(scorers)
        if len(kept) == len(scorers):
            continue
        dropped = len(scorers) - len(kept)
        row['scorers'] = []
        row['scorers_state'] = 'needs_review'
        row['note'] = ('held for review at %s: the list carried %d goal(s) twice, so after removing the repeats it no '
                       'longer adds up to its own final_score and none of it is published' % (now_utc(), dropped))
        changed += 1
    return doc, changed


SCORING_TYPES = ('normal', 'penalty', 'own')


def _side_counts(row):
    """(home, away) goals the row's own list carries, counting only the types that count in a score."""
    home = away = 0
    for g in row.get('scorers') or []:
        if (g.get('type') or 'normal') not in SCORING_TYPES:
            continue
        if g.get('side') == 'home':
            home += 1
        elif g.get('side') == 'away':
            away += 1
    return (home, away)


def _goal_identity(e):
    """What makes two printed goals one goal: side, normalized name, minute, type - the key dedupe() uses."""
    return (e.get('side'), norm(e.get('player_name_ar')), e.get('minute'), e.get('type') or 'normal')


def carry_chalked_off(keep, group):
    """Every chalked-off goal any copy of this fixture saw, on the one row that survives the collapse.

    c6da1406e collapsed 229 duplicate rows - one row per fixture, which is right - and
    took 19 disallowed entries with them over 17 fixtures (petrol-asyut x el-mokawloon 0-2 lost two, tottenham x
    fulham 1-1 lost two, serbia x france 0-1 lost one, and fourteen more). A disallowed goal is not part of the
    score, so it can never be the reason a copy's list fails to add up, and the copy whose list adds up is not
    always the copy that saw the goal that was chalked off. So the collapse carries the non-scoring entries over
    from every copy: the surviving row still prints a list that adds up to its own score, and a chalked-off goal
    is still shown as one. Nothing that counts in a score is added here, so _side_counts() cannot move.

    Returns (scorers, carried).
    """
    scorers = list(keep.get('scorers') or [])
    seen = set(_goal_identity(e) for e in scorers)
    carried = 0
    for other in group:
        for e in other.get('scorers') or []:
            if (e.get('type') or 'normal') in SCORING_TYPES:
                continue
            key = _goal_identity(e)
            if key in seen:
                continue
            seen.add(key)
            scorers.append(dict(e))
            carried += 1
    if carried:
        scorers.sort(key=lambda e: (e.get('minute') is None, e.get('minute') or 0, e.get('side') or ''))
    return scorers, carried


def chalked_off_total(rows):
    """How many entries on these rows are goals that were chalked off rather than goals that count."""
    return sum(1 for r in rows for e in (r.get('scorers') or [])
               if (e.get('type') or 'normal') not in SCORING_TYPES)


def key_sources(doc):
    """(slug-keyed rows, ys-keyed rows) in the file as it stands, so a merge that moves keys says so out loud."""
    slug = ys = 0
    for r in doc.get('rows') or []:
        k = str(r.get('match_key') or '')
        if 'ys:' in k:
            ys += 1
        elif '|' in k:
            slug += 1
    return (slug, ys)


def centre_key_index(path=None):
    """Every key form the centre knows for a fixture -> the centre's own match_key for that fixture.

    2026-12-08: 56 of the duplicated fixtures carry the team-slug key on one copy and the centre's ys key on the
    other, and the slug copy has no ys_match_id at all - its home_slug is the slug while the other copy's is the
    ys team id. The centre already lists both forms for a fixture (its match_key plus every entry in
    legacy_keys), so the mapping comes from there and no team name is compared.
    """
    try:
        with open(path or CENTRE, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    rows = doc if isinstance(doc, list) else (doc.get('matches') or [])
    idx = {}
    for r in rows:
        canon = r.get('match_key')
        if not canon:
            continue
        for k in [canon] + list(r.get('legacy_keys') or []):
            if k:
                idx.setdefault(k, canon)
    return idx


def fixture_identity_groups(rows, key_index=None):
    """The rows that belong to one fixture, whichever key space each row came in on.

    2026-12-08: 623 rows over 394 fixtures - 229 fixtures sit in the file twice, once keyed by the centre's ys
    team ids and once by team slug. Measured 2026-12-09 on the file as it stood before c6da1406e: 7 of those pairs
    carry two different scoring lists, and 24 carry two different lists once chalked-off goals are counted too, so 17
    pairs differ only in the goals that were disallowed. Two rows are the same fixture when the centre gives both of
    their keys the same canonical key, when the source's own match id is the same, or when the kickoff and both team
    slugs are the same. Nothing here compares team names.

    A row keyed at NA is the same fixture as the row keyed with a clock when the date and both team ids agree, and
    the rule is narrow on purpose: it fires only when one key has NA for the time and another carries a clock.
    Measured on the served file: 358 rows, 358 groups, and a row keyed 2026-12-10|NA|ys:101752|ys:101745 sat beside
    the centre's 2026-12-10|18:00|ys:101752|ys:101745 as two fixtures - one match, two cards.
    """
    key_index = key_index or {}
    parent = list(range(len(rows)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_canon, by_ys, by_slug = {}, {}, {}
    for i, r in enumerate(rows):
        canon = key_index.get(str(r.get('match_key') or ''))
        if canon:
            if canon in by_canon:
                union(by_canon[canon], i)
            else:
                by_canon[canon] = i
        y = str(r.get('ys_match_id') or '').strip()
        if y:
            if y in by_ys:
                union(by_ys[y], i)
            else:
                by_ys[y] = i
        hs = str(r.get('home_slug') or '').strip()
        as_ = str(r.get('away_slug') or '').strip()
        if hs and as_:
            k = (str(r.get('date') or ''), str(r.get('kickoff_utc') or '')[:16], hs, as_)
            if k in by_slug:
                union(by_slug[k], i)
            else:
                by_slug[k] = i
    # the same fixture can arrive on two keys that disagree about the time: one read before the kickoff was known
    # (NA in the key) and one carrying the centre's clock. The three joins above all miss that pair - the centre does
    # not list the NA form in its legacy_keys, the stale copy carries a ys_match_id the clocked copy does not, and the
    # slug join includes the kickoff, which is exactly the field the stale copy is missing. The rule is narrow on
    # purpose: it fires only when one key has NA for the time and another carries a clock.
    by_teams = {}
    for i, r in enumerate(rows):
        parts = str(r.get('match_key') or '').split('|')
        if len(parts) < 4:
            continue
        teams = tuple(sorted(p for p in parts[2:4] if p))
        if len(teams) != 2:
            continue
        by_teams.setdefault((parts[0], teams), []).append((i, parts[1]))
    for members in by_teams.values():
        if len(members) < 2:
            continue
        times = [t for _i, t in members]
        if not any(t in ('', 'NA') for t in times) or not any(t and t != 'NA' for t in times):
            continue
        for j in range(1, len(members)):
            union(members[0][0], members[j][0])

    groups, order = {}, []
    for i in range(len(rows)):
        root = find(i)
        if root not in groups:
            groups[root] = []
            order.append(root)
        groups[root].append(rows[i])
    return [groups[k] for k in order]


def _key_has_a_clock(row):
    """True when the row's own match_key carries a kickoff in its time slot rather than NA."""
    parts = str(row.get('match_key') or '').split('|')
    return len(parts) > 1 and parts[1] not in ('', 'NA')


# The fields a stale-snapshot drop is not asked to account for: the identity of the row it replaces, the goals the
# merge already carries over, and the stamps. Everything else the dropped copy carried is named.
_STALE_IGNORED = ('match_key', 'match_key_source', 'legacy_keys', 'legacy_key', 'note', 'scorers', 'scorers_state',
                  'date', 'kickoff_utc', 'final_score', 'competition', 'competition_ar', 'home_name_ar',
                  'away_name_ar', 'home_slug', 'away_slug')


# A field a reader follows rather than a note about a read. A match id describes the fixture and someone looks a
# page up by it, so it belongs on the row that survives; a field that records what a read found says something about
# the copy that made the read and would make the surviving row claim a read it never made.
STALE_CARRIED_FIELDS = ('ys_match_id', 'ys_home_team_id', 'ys_away_team_id', 'fg_match_id', 'filgoal_id')


def record_stale_snapshot(report, group, keep):
    """Name every copy dropped because its key was read before the kickoff was known, and move the lookup paths.

    2026-12-11 (parent): "أي صف في match_scorers مفتاحه فيه NA والمركز عنده نفس الماتش بساعة - يتشال من الملف،
    ويتكتب عدّاد scorer_rows_dropped_stale_snapshot بعددهم وسببهم، مش يتمسحوا في السكات." The drop itself is the
    merge's; this is the sentence beside it, so the row is a record and not a disappearance. A drop counts only
    when the row that survives carries a clock: a copy dropped in favour of another NA copy is not this rule.
    """
    dropped = []
    if not _key_has_a_clock(keep):
        return dropped
    for r in group:
        if r is keep or _key_has_a_clock(r):
            continue
        entry = {
            'match_key': r.get('match_key'),
            'kept_key': keep.get('match_key'),
            # what the dropped copy carried and the surviving row does not, by field name. The values stay in the
            # history; this is the sentence that says a read went with the row, so a field lost in a merge is a fact
            # somebody can see rather than a difference nobody compared. Read before anything is carried over, so a
            # field that moves is still named here: the row gains the id and the record keeps saying where it came
            # from, which is the difference between writing beside a correction and writing over it.
            'fields_only_on_the_dropped_row': sorted(
                k for k, v in r.items()
                if v not in (None, '', [], {}) and k not in _STALE_IGNORED and keep.get(k) in (None, '', [], {})),
            'why': ("keyed before the kickoff was known (NA in the key) while another row for the same fixture "
                    "carries a clock: the key comes from the centre, the row is dropped, its key stays in "
                    "legacy_keys and its chalked-off goals are carried over")}
        # a lookup path moves onto the row that survives; a note about the read stays here
        entry['carried_to_kept_row'] = [f for f in entry['fields_only_on_the_dropped_row']
                                       if f in STALE_CARRIED_FIELDS]
        for f in entry['carried_to_kept_row']:
            keep[f] = r[f]
        dropped.append(entry)
    if dropped:
        report.setdefault('stale_snapshot', []).extend(dropped)
        report['stale_snapshot_dropped'] = report.get('stale_snapshot_dropped', 0) + len(dropped)
    return dropped


def merge_duplicate_fixtures(doc, key_index=None):
    """One row per fixture, and a goal list only when it adds up to the score the row carries.

    2026-12-08 the rule already agreed for goals: the list whose length equals the score is the one
    that is written. When no copy's list adds up, the row is published with no list and both numbers, so it never
    pretends to be a list. When the copies carry two different scores, nothing is chosen: the row is held for
    review with both scores in its note. Returns (doc, rows merged, report).
    """
    rows = doc.get('rows') or []
    out = []
    merged = 0
    dropped_chalked_off = 0
    report = {'exact': 0, 'withheld': 0, 'score_conflict': 0, 'no_score': 0}
    for g in fixture_identity_groups(rows, key_index):
        if len(g) == 1:
            out.append(g[0])
            continue
        merged += len(g) - 1
        # the key comes from the centre, not from the snapshot: when a group holds a copy keyed at NA and a copy
        # keyed with a clock, the clocked one is the base every branch below builds on.
        clocked = [r for r in g if _key_has_a_clock(r)]
        base = clocked or g
        # 2026-12-08: the details feed does not read one key. pick() looks the row up by
        # its own match_key and then by every key in legacy_keys, so a merge that drops a key must carry it into
        # legacy_keys or that lane goes blank and reports 'the source has nothing' for a row we do hold.
        g_keys = [r.get('match_key') for r in g if r.get('match_key')]
        scores = set()
        for r in g:
            fs = r.get('final_score') or []
            if len(fs) == 2:
                try:
                    scores.add((int(fs[0]), int(fs[1])))
                except (TypeError, ValueError):
                    pass
        if len(scores) > 1:
            keep = dict(base[0])
            keep['scorers'] = []
            keep['scorers_state'] = 'needs_review'
            keep['note'] = ('held for review at %s: two rows for the same fixture carry different scores (%s), '
                            'so no goal list is published for it'
                            % (now_utc(), ', '.join('%d-%d' % s for s in sorted(scores))))
            report['score_conflict'] += 1
            record_stale_snapshot(report, g, keep)
            out.append(keep)
            continue
        score = scores.pop() if scores else None
        exact = [r for r in g if score and _side_counts(r) == score]
        if exact:
            _clocked_exact = [r for r in exact if _key_has_a_clock(r)]
            keep = next((r for r in (_clocked_exact or exact) if r.get('match_key_source') == 'match_center'),
                        (_clocked_exact or exact)[0])
            report['exact'] += 1
            present = chalked_off_total(g)
            keep['scorers'], carried = carry_chalked_off(keep, g)
            report['chalked_off_carried'] = report.get('chalked_off_carried', 0) + carried
            dropped_chalked_off += present - chalked_off_total([keep])
        else:
            best = max(base, key=lambda r: len(r.get('scorers') or []))
            keep = dict(best)
            if score:
                found = _side_counts(best)
                keep['scorers'] = []
                keep['scorers_state'] = 'incomplete'
                # 2026-12-08: the reason has to be on the row, not in a message, so a screen that asks
                # 'why is this list empty' gets the answer from the file. Same field name the goals pass writes,
                # so one reader finds both: goals_incomplete with the numbers and a sentence naming the sides.
                keep['goals_incomplete'] = {
                    'expected': score[0] + score[1], 'found': found[0] + found[1],
                    'expected_by_side': [score[0], score[1]], 'found_by_side': [found[0], found[1]],
                    'why': ('no copy of this fixture lists goals that add up to its own %d-%d score: the fullest '
                            'one lists %d (%d-%d)%s' % (score[0], score[1], found[0] + found[1], found[0],
                                                         found[1],
                                                         '' if len(g) < 2 else ' out of %d rows for it' % len(g)))}
                # 2026-12-08: computed, never a constant. 'never read' is true only when the row
                # carries no evidence that anybody read a page for it - no incomplete marker, no page and no
                # read stamp. Here there is evidence (the incomplete marker above), so it comes out False.
                keep['goals_never_read'] = not any(keep.get(k) for k in
                                                   ('goals_incomplete', 'goals_url', 'goals_read_at_utc',
                                                    'goals_page'))
                keep['note'] = ('merged at %s from %d rows for this fixture; no copy carries a list that adds up '
                                'to %d-%d, so the list is withheld' % (now_utc(), len(g), score[0], score[1]))
                report['withheld'] += 1
            else:
                present = chalked_off_total(g)
                keep['scorers'], carried = carry_chalked_off(keep, g)
                report['chalked_off_carried'] = report.get('chalked_off_carried', 0) + carried
                dropped_chalked_off += present - chalked_off_total([keep])
                keep['note'] = ('merged at %s from %d rows for this fixture; neither carries a final_score, so '
                                'the longer list is kept and nothing is claimed about the score'
                                % (now_utc(), len(g)))
                report['no_score'] += 1
        legacy = list(keep.get('legacy_keys') or [])
        for k in g_keys:
            if k != keep.get('match_key') and k not in legacy:
                legacy.append(k)
        if legacy:
            keep['legacy_keys'] = legacy
            report['keys_kept_in_legacy'] = report.get('keys_kept_in_legacy', 0) + len(legacy)
        record_stale_snapshot(report, g, keep)
        out.append(keep)
    # the number the guard in publish_integrity is named for. A group that publishes a
    # list must still carry every chalked-off goal any copy of it saw; a group whose list is withheld publishes
    # nothing, so nothing can be missing from it. Non-zero here means a build is about to publish a loss.
    report['chalked_off_dropped'] = dropped_chalked_off
    doc['rows'] = out
    return doc, merged, report


def content_signature(doc):
    """Everything but the stamps: a publish whose content did not change is not a publish."""
    return json.dumps({k: v for k, v in doc.items() if k not in ('updated_at', 'updated', 'note', 'refresh_note')},
                      sort_keys=True, ensure_ascii=False)


def build(doc, only=None, limit=None, pace=2.0, budget=1800, fetch=None, offset=0, keys=None, skip_done=False,
          reason_ids=None, filgoal_goals=None):
    """Fill both sides of every row this run reaches. Returns (doc, stats).

    filgoal_goals maps a match_key to the goals FilGoal prints on that fixture's own page, as
    scripts/fetch_filgoal_goals.py writes them. It is optional and offline: without it the merge behaves exactly as
    before, and the page fetch never happens inside this lane.
    """
    rows = doc.get('rows') or []
    fg_index = filgoal_goals or {}
    nows = now_utc()
    stats = {'rows': len(rows), 'reached': 0, 'added': 0, 'named': 0, 'deduped': 0, 'no_page': 0, 'fallback_365': 0,
             'already_agreed': 0,
             'no_events': 0, 'refused': [], 'requests': 0, 'budget_stop': False, 'seconds': 0.0,
             'http_error': None, 'reasons': 0}
    gids = game_ids() if reason_ids is None else reason_ids
    t0 = time.time()
    out = []
    for n, row in enumerate(rows):
        ys_id = row.get('ys_match_id')
        key = row.get('match_key')
        if only and key != only:
            out.append(row)
            continue
        if keys and key not in keys:
            out.append(row)
            continue
        if skip_done and not needs_work(row):
            out.append(row)
            continue
        if n < offset:
            out.append(row)
            continue
        if limit and stats['reached'] >= limit:
            out.append(row)
            continue
        if not ys_id:
            # 2026-12-14 (parent 09:20 Cairo): a fixture with no ysscores id had no source at all - it was counted
            # `no_page` and dropped before any fetch. It is exactly the case the 365 fallback exists for, so it is
            # asked first, and only a fixture the fallback cannot name either is given up on.
            fb = fallback_goals(row, key, gids, fetch, get, pace, budget, stats)
            if not fb:
                stats['no_page'] += 1
                out.append(row)
                continue
            gs = fb
            page = None
            _have_gs = True
        else:
            _have_gs = False
        # a run that has spent its budget must stop reaching rows, not keep pacing through the
        # ones it will never fetch. Before this line the loop paced 12 s per remaining row after budget_stop, which
        # is why every scheduled run of refresh-match-scorers was killed by the 58-minute job timeout before it
        # could commit: 342 rows at 12 s is 68 minutes of wall clock, and nothing was ever saved.
        if stats.get('stop') or stats.get('budget_stop'):
            out.append(row)
            continue
        stats['reached'] += 1
        stats['seconds'] = time.time() - t0
        page = fetch(PAGE % ys_id) if fetch else get(PAGE % ys_id, pace, budget, stats=stats)
        if _have_gs:
            pass
        elif stats.get('stop'):
            # 2026-12-14 (parent 09:20 Cairo): the read lane stopping is exactly the case the fallback is for - the
            # page could not be read - so it is tried here too, before the row is given up on.
            fb = fallback_goals(row, key, gids, fetch, get, pace, budget, stats)
            if not fb:
                stats['no_page'] += 1
                out.append(row)
                continue
            gs = fb
            page = None
        else:
            # the disallowed entries are wanted here: they reach the row as type disallowed with their reason attached,
            # and every count taken below uses goal_count, which never counts them.
            gs = goals(page, include_disallowed=True) if page else []
            if not gs:
                gs = fallback_goals(row, key, gids, fetch, get, pace, budget, stats)
        verified_id = row.get('ys_id_source') == 'verified_team_pages'
        ident = page_identity(page) if verified_id else None
        parts = (key or '').split('|')
        want = [p.split(':', 1)[1] for p in parts[2:4] if p.startswith('ys:')]
        ok_teams = bool(verified_id and len(want) == 2
                        and ident.get('home') == want[0] and ident.get('away') == want[1])
        ok_date = bool(verified_id and parts and (ident.get('start') or '').startswith(parts[0]))
        counted = [goal_count(gs, 'home'), goal_count(gs, 'away')]
        fs_want = row.get('final_score')
        ok_score = (not isinstance(fs_want, list) or len(fs_want) != 2 or counted == list(fs_want))

        def refuse(why):
            stats.setdefault('id_refused', []).append(
                {'match_key': key, 'ys_match_id': ys_id, 'reason': why, 'teams_and_order': ok_teams,
                 'date_agrees': ok_date, 'page_goals_counted': counted, 'our_score': fs_want})
            bad = dict(row)
            bad['ys_id_refused'] = {'ys_match_id': ys_id, 'reason': why, 'teams_and_order': ok_teams,
                                    'date_agrees': ok_date, 'page_goals_counted': counted,
                                    'our_score': fs_want, 'at': now_utc()}
            bad.pop('ys_id_source', None)
            bad.pop('ys_match_id', None)
            out.append(bad)

        if verified_id and not (ok_teams and ok_date):
            refuse('the page is not this match: %s' % ('teams or order differ' if not ok_teams else 'date differs'))
            continue
        if not gs:
            stats['no_events'] += 1
            page = fg_index.get(row.get('match_key'))
            already = [e for e in (row.get('scorers') or [])
                       if isinstance(e, dict) and (e.get('player') or e.get('player_name_ar'))]
            if page and not already:
                # only a row that names nothing can be seeded: a list under review is a person's decision, not a
                # hole for another source to fill behind it
                seeded = seed_from_page(row, page)
                if seeded:
                    out.append(seeded)
                    stats['named'] += 1
                    continue
            elif page is not None:
                # the FilGoal page was read and names no goal: the source being empty, said out loud
                absent = dict(row)
                absent['scorers_absence'] = 'absent_at_source'
                absent['note'] = ('the FilGoal match page was read at %s and carries no goal event for this '
                                  'fixture' % now_utc())
                out.append(absent)
                continue
            # the page was read and it carries no goal event at all: that is the source being empty, not a row
            # nobody read. It is marked so it stops sitting in the not_parsed queue, and the two are different words.
            if verified_id:
                absent = dict(row)
                absent['scorers_absence'] = 'absent_at_source'
                absent['note'] = ('the match page was read at %s and carries no goal event for this fixture, so the '
                                  'source has no list to give' % now_utc())
                out.append(absent)
                continue
            out.append(row)
            continue
        if verified_id and not ok_score:
            refuse('the page lists %d-%d against our %s' % (counted[0], counted[1], fs_want))
            continue
        # the same goals under two spellings are one list. When the page on
        # its own adds up to the score and the row on its own adds up to the score, they already agree on the count,
        # and a page goal that failed the name match can only be a goal the row already carries under another
        # spelling: the page names جاكومو where the row says جياكومو. Adding it made 1-4 of a 1-2, the gate refused a
        # list that was right, the refusal emptied the row, the next build filled it from the other source and the
        # build after that refused it again - 30 fixtures publishing and withdrawing 95 goals every other build
        # (measured 2026-12-09 on ys:8696|ys:9783). The merge still runs, because it is what labels a goal two
        # sources agree on; only the entries it appended are dropped. The gate is untouched.
        fs_row = row.get('final_score')
        row_goals = row.get('scorers') or []
        already_agreed = (isinstance(fs_row, list) and len(fs_row) == 2
                          and (goal_count(gs, 'home'), goal_count(gs, 'away')) == (fs_row[0], fs_row[1])
                          and (goal_count(row_goals, 'home'), goal_count(row_goals, 'away')) == (fs_row[0], fs_row[1]))
        new, rep = merge_row(row, gs, fg_goals=fg_index.get(row.get('match_key')))
        if already_agreed and rep.get('added'):
            # the appended entries are the row's own goals under another spelling: the row keeps its list, and the
            # agreement the merge just labelled is carried onto the entries it belongs to
            merged = new.get('scorers') or []
            labels = {(e.get('side'), e.get('minute'), norm(e.get('player_name_ar'))): e.get('state')
                      for e in merged if e.get('state')}
            kept = [dict(e) for e in row_goals]
            for e in kept:
                st = labels.get((e.get('side'), e.get('minute'), norm(e.get('player_name_ar'))))
                if st:
                    e['state'] = st
            new['scorers'] = kept
            rep = dict(rep, after=rep['before'], added=0)
            stats['already_agreed'] += 1
        fs = row.get('final_score')
        finished = isinstance(fs, list) and len(fs) == 2
        if finished and (rep['after']['home'] != fs[0] or rep['after']['away'] != fs[1]):
            # this guard read one side only - a list with FEWER goals than the score was refused, a
            # list with MORE was published, so a surplus goal reached the screen (cleopatra-ghazl el mahalla carried
            # four home goals against a 3-0 on the served file). A sum that differs in either direction is a list that
            # does not add up, so the row is held and the list is not published: the gate's own rule is that a wrong
            # number on the card is worse than an empty row.
            stats['refused'].append({'match_key': key, 'before': rep['before'], 'after': rep['after'],
                                     'final_score': fs})
            if new.get('scorers'):
                held = dict(new)
                held['scorers'] = []
                held['scorers_state'] = 'needs_review'
                held['note'] = ('held for review at %s: the page lists %d home and %d away goals against a %d-%d '
                                'score, so its list does not add up (%s) and none of it is published'
                                % (now_utc(), rep['after']['home'], rep['after']['away'], fs[0], fs[1],
                                   'more goals than the score' if (rep['after']['home'] > fs[0]
                                                                   or rep['after']['away'] > fs[1])
                                   else 'fewer goals than the score'))
                out.append(held)
            else:
                out.append(row)
            continue
        # the reason a disallowed goal was disallowed: asked of the source that states it, only for rows that have
        # one, and only when that row resolves to a 365 game id. A row that does not resolve keeps no reason rather
        # than a guess, and a reason the source no longer states is removed (attach_reasons owns both directions).
        if any((e.get('type') or '') == 'disallowed' for e in new.get('scorers') or []):
            # the row's own resolved id first: resolve_365_game_ids proved it for this fixture and recorded it, so a
            # later pass reads it instead of resolving again
            gid = row.get('game_365_id') or gids.get(key)
            if gid:
                payload = fetch(REASON_URL % gid) if fetch else get(REASON_URL % gid, pace, budget, stats=stats)
                if payload:
                    new, got = attach_reasons(new, disallowed_reasons(payload))
                    stats['reasons'] += got
        if new.get('scorers') != (row.get('scorers') or []):
            stats['added'] += rep['added']
            stats['named'] += rep['named']
            stats['deduped'] += max(0, rep['dropped'])
            new['note'] = ('goals parsed from the ysscores match page at %s; %d added, %d named'
                           % (nows, rep['added'], rep['named']))
        out.append(new)
    doc = dict(doc)
    doc['rows'] = out
    # this line was the clock, not the content. It is now set at the write (feed_stamp.save_feed),
    # which moves the marker only when a row actually changed. 21 of the 111 stamp lies in the history are this file.
    return doc, stats



def write_feed(doc, path=None):
    """Write this feed through save_feed, and refuse to publish a body whose marker did not move with it.

    The served match_scorers.json was migrated from schema 2 to 3 at 19:16Z while updated_at stayed
    at 19:02Z, so every reader that caches by the marker was told the file had not changed when its shape had. A
    marker that can lie is worse than no marker: save_feed moves it with the body, and this fails loudly if a write
    ever comes back changed with the old marker, so the fault stops here instead of reaching the app.
    """
    path = path or OUT
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import feed_stamp
    import match_identity
    import name_the_s365_id
    # 2026-12-17 (parent 11:40 Cairo): the 365 match number is published as s365_match_id beside ys_match_id, with
    # its source. Measured on the served file: 298 rows carried a 365 number in a field named match_id. The ys field
    # stays until the nineteen readers are moved; the name of the new one says which system the number belongs to.
    _s365 = name_the_s365_id.stamp(doc.get('rows') or [])
    if _s365:
        print('s365_match_id: %d row(s) named' % _s365)
    for _row in doc.get('rows') or []:
        # one row shipped `2026-12-02|23:00|ys:10077|ys:10089` with `date = 2026-12-03`,
        # because the source answers dates in Cairo and the key is UTC. The key wins; the old value stays on the row.
        match_identity.date_from_key(_row)
    with io.open(path, encoding='utf-8') as fh:
        was = feed_stamp.marker(json.load(fh))
    # `last_read_at` = أقصى قراية في الصفوف، والصفوف بتحمل `read_at_utc`. ساعة بداية الرن مش قراية.
    _newest = feed_stamp.newest_read(doc.get('rows'))
    changed, marker = feed_stamp.save_feed(path, doc, scope=feed_stamp.scope_for(path, 'build_match_scorers'),
                                          read_at=_newest or RUN_STARTED_UTC)
    if changed and marker == was:
        raise SystemExit('refusing to publish: the content changed but the marker did not move (%s)' % marker)
    return changed, was, marker


def apply_score_corrections(doc):
    """Correct a published final_score from the same records the centre reads.

    The centre published 3-2 and this file published 1-1 for the same match, and both
    reach the screen. The list on a corrected row belongs to the superseded score, and this file's own rule is that a
    list is written only when its count equals the score - so the list is withheld, scorers_state says needs_review and
    the note carries both numbers. A short list is worse than an empty one.
    """
    corrections = score_corrections.load(SCORE_CORRECTIONS)
    applied = held = 0
    for row in doc.get('rows') or []:
        corr = corrections.get(row.get('match_key'))
        if not corr:
            continue
        was = row.get('final_score')
        if 'final_score_superseded' not in row:
            # the record carries the value that was published, and the row may have been rebuilt by the merge since
            # the first pass, so the record wins over whatever the row holds now
            sup = corr.get('superseded') or {}
            row['final_score_superseded'] = ([sup['home'], sup['away']]
                                             if sup.get('home') is not None and sup.get('away') is not None
                                             else was)
        row['final_score'] = [corr['home'], corr['away']]
        row['score_correction_note_ar'] = corr.get('note_ar')
        applied += 1
        entries = [g for g in (row.get('scorers') or []) if isinstance(g, dict)]
        counts = (sum(1 for g in entries if g.get('side') == 'home'),
                  sum(1 for g in entries if g.get('side') == 'away'))
        if entries and counts != (corr['home'], corr['away']):
            row['scorers'] = []
            row['scorers_state'] = 'needs_review'
            row['note'] = ('the score was corrected to %d-%d from %s and the list on this row does not add up to it'
                           % (corr['home'], corr['away'], was))
            held += 1
    return doc, {'applied': applied, 'held': held}


def annotate_score_verification(doc):
    """score_verification on the rows a later read proved, the same records the centre reads.

    A score with no source behind it is the same gap in this file as in the centre,
    and the page that closes it is the same page. A record whose page disagrees with this file's final_score is
    printed with both numbers instead of being written as if it agreed.
    """
    records = score_corrections.load_verified(SCORE_CORRECTIONS)
    counts = {'agrees': 0, 'disagrees': 0, 'no_row': 0}
    for row in doc.get('rows') or []:
        ver = records.get(row.get('match_key'))
        if not ver:
            continue
        fs = row.get('final_score') or []
        if len(fs) != 2 or not all(isinstance(x, int) for x in fs):
            counts['no_row'] += 1
            continue
        agrees = list(fs) == [ver['home'], ver['away']]
        row['score_verification'] = {'source': ver.get('source'), 'source_url': ver['source_url'],
                                     'read_at_utc': ver['read_at_utc'], 'agrees': agrees}
        counts['agrees' if agrees else 'disagrees'] += 1
        if not agrees:
            print('SCORE VERIFICATION DISAGREES %s: scorers say %s, %s says %d-%d'
                  % (row.get('match_key'), fs, ver.get('source'), ver['home'], ver['away']))
    print('score verification: %d agree, %d disagree, %d record(s) with no row'
          % (counts['agrees'], counts['disagrees'], counts['no_row']))
    return counts


def adopt_centre_not_announced(doc, centre_path=None):
    """A fixture the centre publishes as not_announced carries that state here instead of a time.

    Five fixtures sat in this file with a kickoff - 17:00, 17:00, 14:00, 14:00, 14:00 -
    while the centre published the same two ys ids with no time and a reason: the competitions had announced none,
    and the times this file carried were the claims `data/kickoff_pins.json` had already refused with a page behind
    each refusal (the club's own calendar saying to-be-confirmed, CAF publishing a window instead of a day). A time
    the centre refuses is not a time this file may publish: it would put a refused number on a fixture whose organiser
    has said nothing, and the two files could not meet on the key either.

    So the row takes the centre's state: no kickoff, `kickoff_state` not_announced with the centre's reason, the
    unknown flags it carries, and the `date|NA|home|away` key shape the centre already uses. The old key stays in
    legacy_keys. The match is proved by the two ys ids in order and the date, and a pair that matches more than one
    centre row is left alone rather than guessed.
    """
    try:
        centre = json.load(open(centre_path or CENTRE, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return {'adopted': 0, 'skipped_collision': 0}
    idx = {}
    for c in centre.get('matches') or []:
        parts = str(c.get('match_key') or '').split('|')
        if len(parts) == 4:
            idx.setdefault((parts[0], parts[2], parts[3]), []).append(c)
    taken = {str(r.get('match_key')) for r in doc.get('rows') or []}
    adopted = collision = 0
    for row in doc.get('rows') or []:
        parts = str(row.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        cands = idx.get((parts[0], parts[2], parts[3])) or []
        if len(cands) != 1:
            continue
        c = cands[0]
        if c.get('kickoff_state') != 'not_announced':
            continue
        new = '|'.join([parts[0], 'NA', parts[2], parts[3]])
        if new != row.get('match_key') and new in taken:
            collision += 1
            continue
        was = row.get('kickoff_utc')
        old = row['match_key']
        row['kickoff_utc'] = None
        row['kickoff_state'] = 'not_announced'
        for f in ('kickoff_reason_ar', 'kickoff_time_unknown', 'kickoff_date_unknown', 'date_window'):
            if c.get(f) is not None:
                row[f] = c[f]
        if new != old:
            legacy = [k for k in (row.get('legacy_keys') or []) if k]
            if old not in legacy:
                legacy.append(old)
            row['legacy_keys'] = legacy
            row['match_key_previous'] = old
            row['match_key'] = new
            taken.discard(old)
            taken.add(new)
        took = ('kickoff withheld at %s: the centre publishes this fixture as not_announced%s, and the time this row '
                'carried (%s) is the claim its pin refused' % (now_utc(), (' - ' + str(c.get('kickoff_reason_ar')))
                                                               if c.get('kickoff_reason_ar') else '',
                                                               was or 'none'))
        row['note'] = ((row.get('note') or '') + '; ' + took).lstrip('; ') if row.get('note') else took
        adopted += 1
    return {'adopted': adopted, 'skipped_collision': collision}


def publish_centre_list_when_it_adds_up(doc, centre_path=None):
    """A held row publishes the centre's goal list when that list adds up to the score, and keeps the disagreement.

    48 of 294 played fixtures on his screen carried a score and no scorers because the row
    was held - the page's list did not add up to the score. In 38 of them the centre's own list added up exactly. The
    page's disagreement is not a reason to throw away a list that is consistent with its own score, so the centre's
    list is published, and the disagreement stays on the row: `page_disagreed` true, the page's claim kept in
    `page_disagreement_note`, and the count published in the build report as
    `published_with_page_disagreement`. A list that adds up is not proof it is right - it is proof it is internally
    consistent - so the row says where it came from and what disagreed with it.

    A row whose centre list does not add up either stays held: needs_review is a person, and a list that disagrees
    with its own score is still not published.
    """
    try:
        centre = json.load(open(centre_path or CENTRE, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return {'published': 0}
    idx = {r.get('match_key'): r for r in centre.get('matches') or []}
    published = 0
    for row in doc.get('rows') or []:
        if row.get('scorers_state') != 'needs_review':
            continue
        fs = row.get('final_score')
        if not (isinstance(fs, list) and len(fs) == 2 and all(isinstance(x, int) for x in fs)):
            continue
        c = idx.get(row.get('match_key'))
        if not c:
            continue
        got = centre_scorer_rows(c, fs[0], fs[1])
        if got.get('state') != 'parsed' or not got.get('rows'):
            continue
        page_note = row.get('note') or ''
        row['scorers'] = got['rows']
        row['scorers_state'] = 'parsed'
        row['scorers_source'] = 'match_center'
        row['page_disagreed'] = True
        row['page_disagreement_note'] = page_note
        row['note'] = ('published at %s from the centre list, which adds up to the %d-%d score; the page list '
                       'disagreed and is not published. %s' % (now_utc(), fs[0], fs[1], page_note)).strip()
        published += 1
    return {'published': published}


def compare_with_centre(doc, centre_path=None):
    """(agree, disagree, diffs) between this file's final_score and the centre's score for the same key.

    Both files reach the same screen, so a disagreement is the user reading two
    different results for one match. Counted and printed every run, with the keys, because a measurement that only
    exists in a report is a measurement nobody re-runs.
    """
    try:
        centre = json.load(open(centre_path or CENTRE, encoding='utf-8'))
    except Exception:  # noqa: BLE001 - no centre to compare against is not an error
        return 0, 0, []
    idx = {r.get('match_key'): r for r in centre.get('matches') or []}
    agree = disagree = 0
    diffs = []
    for row in doc.get('rows') or []:
        c = idx.get(row.get('match_key'))
        if not c or not (isinstance(c.get('score_home'), int) and isinstance(c.get('score_away'), int)):
            continue
        fs = row.get('final_score') or []
        if len(fs) != 2 or not all(isinstance(x, int) for x in fs):
            continue
        if [c['score_home'], c['score_away']] == list(fs):
            agree += 1
        else:
            disagree += 1
            diffs.append((row.get('match_key'), list(fs), [c['score_home'], c['score_away']]))
    return agree, disagree, diffs


def fill_final_score_from_centre(doc, centre_path=None):
    """A finished fixture takes its final_score from the centre when the row carries none.

    The centre had manchester united x leipzig `status: finished` with `score {home: 1,
    away: 1}` read at 22:59Z, and the scorers row for the same key carried `final_score: null` beside two goals that
    were already parsed. The number was read in the centre and the file never took it, so a finished match with two
    named goals reached the screen with no result. The centre is the same source this job already seeds rows from,
    so a finished row with no score of its own takes the centre's, and the row says where the number came from.

    Two limits keep this from turning into a guess. Only a centre row that says finished is read: a live or
    not_started score is a number still moving, and the file's own rule is that a wrong number on the card is worse
    than an empty row. And a row that already carries a score is never overwritten here: a disagreement with the
    centre is counted by compare_with_centre and printed with both numbers, and the correction records under
    data/score_corrections.json are the only thing allowed to replace a published score.

    The goals already on the row are checked against the score it just took. A list that does not add up to it is
    held (needs_review with an empty list and both numbers in the note), which is the rule the correction pass
    already applies - a short list is worse than an empty one.
    """
    try:
        centre = json.load(open(centre_path or CENTRE, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return {'filled': 0, 'held': 0}
    idx = {r.get('match_key'): r for r in centre.get('matches') or []}
    filled = held = 0
    for row in doc.get('rows') or []:
        fs = row.get('final_score')
        if isinstance(fs, list) and len(fs) == 2 and all(isinstance(x, int) for x in fs):
            continue
        c = idx.get(row.get('match_key'))
        if not c or c.get('status') != 'finished':
            continue
        h, a = c.get('score_home'), c.get('score_away')
        if not (isinstance(h, int) and isinstance(a, int)):
            continue
        row['final_score'] = [h, a]
        row['final_score_source'] = 'match_center'
        as_of = (c.get('score') or {}).get('as_of') or ''
        took = ('final_score taken from match_center at %s: the centre had this fixture finished %d-%d%s and the '
                'row carried no score of its own' % (now_utc(), h, a, (' (read at %s)' % as_of) if as_of else ''))
        row['note'] = ((row.get('note') or '') + '; ' + took).lstrip('; ') if row.get('note') else took
        filled += 1
        goals = [g for g in (row.get('scorers') or []) if isinstance(g, dict) and g.get('type') != 'disallowed']
        counts = (sum(1 for g in goals if g.get('side') == 'home'),
                  sum(1 for g in goals if g.get('side') == 'away'))
        if goals and counts != (h, a):
            row['scorers'] = []
            row['scorers_state'] = 'needs_review'
            row['note'] = ("held for review at %s: the row took the centre's %d-%d and the goal list on it was "
                           "%d home and %d away, so the list does not add up and none of it is published"
                           % (now_utc(), h, a, counts[0], counts[1]))
            held += 1
    return {'filled': filled, 'held': held}


def rekey_postponed_from_centre(doc, centre_path=None):
    """A fixture the centre moved takes its key with it.

    Olympiacos x aek sat at `2026-12-05|18:00|ys:8638|ys:8563` in this file while the
    centre carried the same two ys ids at `2026-12-23|18:00|ys:8638|ys:8563` and said postponed. The fixture moved and
    the scorers row kept the old key, so the row named a match that does not exist and the two files could never meet
    on a fixture that is on his screen.

    Only a row with no goals is moved. A row that already carries goals stays where it is: those goals belong to the
    fixture that was played, and moving them would hang them on a date they were not scored on. The move is proved by
    the two ys ids in order (home then away, so the legs of a two-legged tie are not confused) matching exactly one
    centre row, and that row saying postponed. The old key stays in legacy_keys.
    """
    try:
        centre = json.load(open(centre_path or CENTRE, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return {'rekeyed': 0, 'kept_with_goals': 0}
    idx = {}
    for c in centre.get('matches') or []:
        parts = str(c.get('match_key') or '').split('|')
        if len(parts) == 4:
            idx.setdefault((parts[2], parts[3]), []).append(c)
    taken = {str(r.get('match_key')) for r in doc.get('rows') or []}
    rekeyed = kept = 0
    for row in doc.get('rows') or []:
        parts = str(row.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        goals = [g for g in (row.get('scorers') or []) if isinstance(g, dict)]
        cands = idx.get((parts[2], parts[3])) or []
        if len(cands) != 1:
            continue
        c = cands[0]
        if c.get('status') != 'postponed':
            continue
        new = str(c.get('match_key') or '')
        if not new or new == row.get('match_key') or new in taken:
            continue
        if goals:
            kept += 1
            continue
        old = row['match_key']
        legacy = [k for k in (row.get('legacy_keys') or []) if k]
        if old not in legacy:
            legacy.append(old)
        row['legacy_keys'] = legacy
        row['match_key_previous'] = old
        row['match_key'] = new
        row['date'] = new[:10]
        if c.get('kickoff_utc'):
            row['kickoff_utc'] = c['kickoff_utc']
        moved = ('moved to the centre key %s at %s: the fixture was postponed and this row carried no goals, so the '
                 'old key named a match that does not exist' % (new, now_utc()))
        row['note'] = ((row.get('note') or '') + '; ' + moved).lstrip('; ') if row.get('note') else moved
        taken.discard(old)
        taken.add(new)
        rekeyed += 1
    return {'rekeyed': rekeyed, 'kept_with_goals': kept}


def rekey_non_id_keys(doc, channels=None):
    """A row keyed by team names or a hash is moved onto the date|time|ys:<home>|ys:<away> shape the file uses.

    6 of the 415 rows carried a slug key - `2027-01-08|17:00|raja-club-athletic|al-ahly-egypt`
    - while the file's join key is the ys shape, so the row never met the centre's row for the same fixture even
    though ys_match_id sat in its own field. The key is proved, not guessed: match_channels.json carries this fixture
    and its own match_key holds the two ys team ids, and where its key has no time ('NA') the same record's
    legacy_keys carry the same fixture under the date|time the row already uses with those exact two ids. A row whose
    ids cannot be proved stays where it is and is counted, and a row whose new key is already taken by another row is
    left alone rather than creating a second row for one fixture.
    """
    if channels is None:
        try:
            channels = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))
        except (IOError, OSError, ValueError):
            return doc, {'rekeyed': 0, 'unresolved': 0, 'collision': 0}
    index = {}
    for m in channels.get('matches') or []:
        for k in [m.get('match_key')] + list(m.get('legacy_keys') or []):
            if k:
                index.setdefault(str(k), []).append(m)
    rows = doc.get('rows') or []
    used = {str(r.get('match_key')) for r in rows}
    rekeyed = unresolved = collision = 0
    for row in rows:
        key = str(row.get('match_key') or '')
        parts = key.split('|')
        if len(parts) < 4 or (parts[2].startswith('ys:') and parts[3].startswith('ys:')):
            continue
        records = index.get(key) or []
        # the row keeps its own date and time - that is what the centre joins on - and only the two team parts are
        # replaced, with the ids the record carries for this fixture. A record whose own key sits on another date is
        # the same fixture at a rescheduled time, so its key is not used to overwrite the row's date.
        target = None
        cands = set()
        for m in records:
            own = str(m.get('match_key') or '').split('|')
            ids = {p for p in own if p.startswith('ys:')}
            for k in [m.get('match_key')] + list(m.get('legacy_keys') or []):
                kp = str(k or '').split('|')
                if (len(kp) == 4 and kp[0] == parts[0] and kp[1] == parts[1]
                        and kp[2].startswith('ys:') and kp[3].startswith('ys:')
                        and {kp[2], kp[3]} == ids and len(ids) == 2):
                    cands.add(str(k))
        if len(cands) == 1:
            target = cands.pop()
        if not target:
            # the two rows this cannot prove are recorded as a known limit instead of
            # sitting in the file looking like every other row. The source carries the fixture but no pair of ys team
            # ids for it, and guessing the pair is how a score lands on the wrong match.
            row['match_key_unresolved'] = {
                'key': key,
                'why': ('match_channels carries this fixture without a pair of ys team ids, so the key cannot be moved '
                        'onto the date|time|ys:<home>|ys:<away> shape without guessing which two teams played; the row '
                        'is left as it is and recorded here'),
                'checked': 'match_channels.json match_key and legacy_keys',
            }
            unresolved += 1
            continue
        if target in used and target != key:
            collision += 1
            continue
        row.pop('match_key_unresolved', None)
        row['match_key'] = target
        row['match_key_rekeyed_from'] = key
        row['match_key_source'] = 'match_channels: the record carries this fixture with both ys team ids'
        legacy = list(row.get('legacy_keys') or [])
        if key not in legacy:
            legacy.append(key)
        row['legacy_keys'] = legacy
        used.add(target)
        rekeyed += 1
    return doc, {'rekeyed': rekeyed, 'unresolved': unresolved, 'collision': collision}


def main():
    # 2026-12-11 (parent): the same attempt record, called without an import - NameError on the refusal paths and
    # on the line before write_feed, so match_scorers.json could not be written at all. Imported where it is called.
    try:
        from write_attempt import nonnull, record_refusal, write_attempt
    except ImportError:  # running from another cwd
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from write_attempt import nonnull, record_refusal, write_attempt
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--only')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--offset', type=int, default=0, help='skip this many rows (chunked runs on a slow source)')
    ap.add_argument('--keys-file', help='JSON list of match_keys to fill; the rest are carried untouched')
    ap.add_argument('--skip-done', action='store_true', help='skip rows that already agree with their score and are named')
    ap.add_argument('--pace', type=float, default=2.0)
    ap.add_argument('--budget', type=float, default=1800)
    ap.add_argument('--filgoal-pages', default=os.path.join(ROOT, 'data', 'filgoal_match_pages.json'),
                    help='the fixture -> FilGoal page index. A finished row whose fixture has no page there is '
                         'marked not_recorded with the reason written on it, instead of counting as missing.')
    ap.add_argument('--filgoal-goals',
                    help='data/filgoal_goals.json from fetch_filgoal_goals.py: lets a FilGoal page confirm a goal '
                         'that only ysscores named. Omit it and the merge reads one source as it always did.')
    a = ap.parse_args()
    doc = json.load(open(OUT, encoding='utf-8'))
    _before_nn = nonnull(doc)  # the leaves on disk, before this run touches the document it loaded
    doc['schema'] = SCHEMA
    # assigned, not setdefault: the note is part of the contract, and a contract that can only be written
    # once is how the published shape ends up describing a file that no longer looks like that.
    doc['note'] = SHAPE_NOTE
    prev_n = len(doc.get('rows') or [])
    keys = set(json.load(open(a.keys_file, encoding='utf-8'))) if a.keys_file else None
    before = content_signature(doc)
    repaired = normalize_scorers_lists(doc)
    if repaired:
        print('repaired %d row(s) whose scorers was not a list (now [] with scorers_state kept)' % repaired)
    doc, deduped_rows = dedupe_published_rows(doc)
    if deduped_rows:
        print('held %d row(s) for review: their list printed a goal twice' % deduped_rows)
    doc, rep = repair_from_centre(doc)
    if any(rep.values()):
        print('centre repair: %d row(s) parsed, %d held for review, %d team id(s) cleared from ys_match_id '
              '(%d replaced with the match id match_live carries), %d left alone'
              % (rep['parsed'], rep['needs_review'], rep['team_id_cleared'], rep['match_id_recovered'],
                 rep['untouched']))
    doc, idrep = attach_repo_ids(doc)
    if any(idrep.values()):
        print('repo ids: %d not_parsed row(s) given the match id another file in the repo already carries, '
              '%d given a FilGoal page id from the page index, '
              '%d held for review (two ids disagree), %d left without any id for the resolver'
              % (idrep['filled'], idrep['filgoal_filled'], idrep['needs_review'], idrep['unresolved']))
    doc, heal = reopen_false_id_conflicts(doc)
    if any(heal.values()):
        print('id conflicts re-examined: %d reopened (the other candidate was the fixture\'s own team id), '
              '%d still held (two real ids), %d left with no id at all'
              % (heal['reopened'], heal['still_conflicting'], heal['no_id_left']))
    # 2026-12-08: the correction runs twice on purpose. Here, before the merge, so the rows being
    # merged and the list that survives are judged against the corrected score; and again at the end, because build()
    # rewrites final_score and would put the superseded value back. Neither pass overwrites
    # final_score_superseded, so the value that was actually published is the one the row keeps.
    doc, ids_filled = attach_verified_ids(doc)
    if ids_filled:
        print('ids attached from the two teams\' own pages: %d candidate row(s), each re-checked against its page '
              'before it is used' % ids_filled)
    doc, corr_stats = apply_score_corrections(doc)
    if corr_stats['applied']:
        print('scores corrected before the merge: %d row(s) (the merge and the kept list see the corrected score), '
              '%d list(s) held because they do not add up to it' % (corr_stats['applied'], corr_stats['held']))
    doc, seeded = seed_from_centre(doc)
    if seeded:
        print('seeded %d finished fixture(s) the centre carries and the file did not have' % seeded)
    # 2026-12-08: one row per fixture, before anything goes looking for goals, so a fixture is fetched
    # once and the screen cannot read two different lists for the same match.
    centre_index = centre_key_index()
    doc, merged_dup, dup_report = merge_duplicate_fixtures(doc, centre_index)
    if merged_dup:
        print('rows %d | distinct matches %d | duplicates %d | keys by source: slug %d | ys %d | kept an '
              'exact list %d | list withheld %d | score conflict %d | no score %d | keys kept in legacy_keys %d | '
              'chalked-off goals carried over %d | chalked-off goals dropped %d'
              % (prev_n, len(doc['rows']), merged_dup, key_sources(doc)[0], key_sources(doc)[1],
                 dup_report['exact'], dup_report['withheld'], dup_report['score_conflict'],
                 dup_report['no_score'], dup_report.get('keys_kept_in_legacy', 0),
                 dup_report.get('chalked_off_carried', 0), dup_report.get('chalked_off_dropped', 0)))
    fg_goals = None
    if a.filgoal_goals:
        fg_doc = json.load(open(a.filgoal_goals, encoding='utf-8'))
        fg_goals = {k: (v or {}).get('goals') or [] for k, v in (fg_doc.get('matches') or {}).items()}
        print('filgoal goals: %d fixture(s) read from %s (generated %s)'
              % (len(fg_goals), a.filgoal_goals, fg_doc.get('generated_at')))
    doc2, st = build(doc, a.only, a.limit, a.pace, a.budget, offset=a.offset, keys=keys, skip_done=a.skip_done,
                     filgoal_goals=fg_goals)
    # 2026-12-08: 261 rows were keyed by team name and 229 of them were the same fixture already in the file under
    # the centre's key. The rekey moves them onto that key and merges the duplicate into the canonical row, which
    # wins on every field they share; the old row still contributes the fields it alone carries (filgoal_id).
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import centre_legacy_map as clm
    doc2['rows'], doc2['rekey'], doc2['key_map'] = clm.apply_to_doc(
        doc2['rows'], clm.load_centre_rows(CENTRE), id_fields=('filgoal_id', 'fg_match_id'))
    # 2026-12-09: the rekey above can leave a row on the centre's team-name key while the file's join key is
    # the ys shape; those rows are moved onto it where the ids are proved by match_channels.
    doc2, idrep = rekey_non_id_keys(doc2)
    # 2026-12-09: a fixture the centre moved keeps its old key here until this runs, so the row names a
    # match that does not exist and never meets the centre.
    _post = rekey_postponed_from_centre(doc2)
    if _post['rekeyed'] or _post['kept_with_goals']:
        print('postponed fixtures: %d row(s) moved onto the centre key, %d left because they already carry goals'
              % (_post['rekeyed'], _post['kept_with_goals']))
    if idrep['rekeyed'] or idrep['unresolved'] or idrep['collision']:
        print('keys: %d row(s) moved onto the date|time|ys:<home>|ys:<away> shape, %d left on a name or hash key '
              'with no ys pair proved, %d left because the proved key is already another row\'s'
              % (idrep['rekeyed'], idrep['unresolved'], idrep['collision']))
    # the rekey can move a row onto the centre's key and leave the copy it did not merge beside it, so the same
    # merge runs again on what the file actually holds now. It is idempotent: a second pass over merged rows
    # finds nothing to merge and reports zero.
    doc2, merged_dup2, dup_report2 = merge_duplicate_fixtures(doc2, centre_index)
    for k, v in dup_report2.items():
        if isinstance(v, list):
            dup_report.setdefault(k, []).extend(v)
        else:
            dup_report[k] = dup_report.get(k, 0) + v
    merged_dup += merged_dup2
    if merged_dup2:
        print('rows %d | distinct matches %d | duplicates %d after the rekey'
              % (len(doc2['rows']) + merged_dup2, len(doc2['rows']), merged_dup2))

    # 2026-12-08: the final pass. Applied before build() alone, the correction was overwritten: on a
    # real run the two corrected rows came out final_score null, and a null score on a finished match is worse than the
    # wrong score it replaced. It runs after every step that rewrites a row and before the signature check, so a run
    # that changes only a score still writes. The verification note goes with it, because it compares against
    # final_score and must read the corrected value.
    doc2, corr_stats = apply_score_corrections(doc2)
    if corr_stats['applied']:
        print('scores corrected from data/score_corrections.json: %d row(s) (superseded values kept on the row), '
              '%d held for review because the list no longer adds up' % (corr_stats['applied'], corr_stats['held']))
    # five finished rows carried a result, no list and no reason, so they read as
    # `missing` - a debt - when no FilGoal page exists for the fixture at all. The reason goes on the row with the
    # date it was established, and the count stops calling absence a hole.
    if a.filgoal_pages and os.path.exists(a.filgoal_pages):
        page_keys = set((json.load(open(a.filgoal_pages, encoding='utf-8')).get('matches') or {}).keys())
        marked = mark_no_page(doc2['rows'], page_keys)
        if marked:
            print('no FilGoal page: %d finished row(s) marked not_recorded with the reason and the read date'
                  % marked)
    # 2026-12-09: a finished fixture with no score of its own takes the centre's. It runs after the
    # corrections, so a corrected score is never replaced by the centre's older number, and before the verification
    # note and the centre comparison, because both compare against final_score and must read the value that is
    # published.
    # 2026-12-09: a fixture whose organiser announced no time publishes none here either, and takes the
    # centre's key shape so the two files meet on it.
    _na = adopt_centre_not_announced(doc2)
    if _na['adopted'] or _na['skipped_collision']:
        print('not_announced fixtures: %d row(s) took the centre state, %d left because the NA key is taken'
              % (_na['adopted'], _na['skipped_collision']))
    # 2026-12-09: a held row publishes the centre's list when that list adds up to the score, with the
    # page's disagreement kept on the row and counted in the build report.
    _held = publish_centre_list_when_it_adds_up(doc2)
    if _held['published']:
        print('held rows published from the centre list: %d (the page disagreed, and the row says so)'
              % _held['published'])
    fill_stats = fill_final_score_from_centre(doc2)
    if fill_stats['filled']:
        print('final_score taken from match_center on %d finished row(s) that carried none, %d held because the '
              'goal list did not add up to it' % (fill_stats['filled'], fill_stats['held']))
    annotate_score_verification(doc2)

    # the ceiling applies to this file too, and it runs before the "nothing
    # changed" check: a run whose only work is a deletion still has work to write.
    _shown, _fav = CENTRE_SCOPE()
    _hidden = CENTRE_HIDDEN()
    _scope_dropped = drop_out_of_scope_rows(doc2, _shown, _fav, _hidden)
    if _scope_dropped:
        print('out of scope: %d row(s) deleted from match_scorers.json (outside his 34, not one of his three clubs)'
              % len(_scope_dropped))
    # the drop is a record, not a disappearance: the block lives in the file, so a build that drops nothing today
    # does not erase the row it dropped yesterday - the entries accumulate and the count is the length of the list,
    # never a number typed beside it.
    _stale = doc2.get('scorer_rows_dropped_stale_snapshot') or {}
    _stale_rows = list(_stale.get('rows') or [])
    _stale_seen = {(e.get('match_key'), e.get('kept_key')) for e in _stale_rows}
    for e in dup_report.get('stale_snapshot') or []:
        if (e.get('match_key'), e.get('kept_key')) not in _stale_seen:
            _stale_rows.append(e)
            _stale_seen.add((e.get('match_key'), e.get('kept_key')))
    doc2['scorer_rows_dropped_stale_snapshot'] = {
        'count': len(_stale_rows),
        'rule': ('a row whose match_key carries NA for the kickoff, on a fixture another row carries with a clock, '
                 'is a stale snapshot: the key is taken from the centre and the row is dropped, never merged '
                 'silently'),
        'rows': _stale_rows}
    if dup_report.get('stale_snapshot_dropped'):
        print('stale snapshots: %d row(s) keyed before the kickoff was known dropped in favour of the clocked key '
              '(named in scorer_rows_dropped_stale_snapshot)' % dup_report['stale_snapshot_dropped'])
    if content_signature(doc2) == before:
        print('nothing filled: the content is identical to the published file, so nothing is written')
        return 0
    merged_rows = (doc2.get('rekey') or {}).get('merged', 0) + merged_dup
    if len(doc2['rows']) + merged_rows + len(_scope_dropped) < prev_n:
        record_refusal(OUT, doc2, _before_nn, nonnull(doc2),
                       why='rows %d over the published %d (%d merges and %d out-of-scope deletions accounted)'
                           % (len(doc2['rows']), prev_n, merged_rows, len(_scope_dropped)))
        raise SystemExit('refusing to write: %d rows over the published %d (%d merges and %d out-of-scope '
                         'deletions accounted)'
                         % (len(doc2['rows']), prev_n, merged_rows, len(_scope_dropped)))
    _agree, _disagree, _diffs = compare_with_centre(doc2)
    print('final_score vs the centre: %d agree, %d disagree' % (_agree, _disagree))
    for _k, _fs, _cs in _diffs:
        print('  DISAGREE', _k, 'scorers', _fs, 'centre', _cs)
    print('rows %d | reached %d | added %d | named %d | deduped %d | no_page %d | no_events %d | refused %d | reasons %d | stop %s'
          % (st['rows'], st['reached'], st['added'], st['named'], st['deduped'], st['no_page'], st['no_events'],
             len(st['refused']), st.get('reasons') or 0, st.get('stop') or st.get('http_error')))
    for r in st['refused']:
        print('REFUSED', r['match_key'], 'score', r['final_score'], 'before', r['before'], 'after', r['after'])
    # a row that leaves the file must leave a mark in the file it left. These counters
    # were printed to the log and never reached the document, so a deduped or refused scorer left no trace anywhere
    # a reader of match_scorers.json would look. They go in under `build`, capped, with the real totals beside them.
    # 2026-12-14 (parent 09:30 Cairo): a hold is a comparison, and a comparison that is never re-run becomes a
    # verdict. Every needs_review row is re-compared here, on the evidence this build has.
    try:
        _centre_doc = json.load(open(CENTRE, encoding='utf-8'))
    except (OSError, ValueError):
        _centre_doc = {}
    _latin_filled = latin_name_field(doc2)
    _names = apply_unnamed_goal_names(doc2)
    # 2026-12-14 (parent 09:40 Cairo): the two numbers that say how much of the screen will print in Latin, and the
    # one that says how much prints with no player at all. Counted over the published entries, not over the map.
    _ncount = {'arabic': 0, 'latin_only': 0, 'none': 0}
    for _r in doc2.get('rows') or []:
        for _g in _r.get('scorers') or []:
            if (_g.get('player_name_ar') or '').strip():
                _ncount['arabic'] += 1
            elif (_g.get('player_name_latin') or '').strip():
                _ncount['latin_only'] += 1
            else:
                _ncount['none'] += 1
    _rv = reevaluate_holds(doc2, _centre_doc)
    doc2['build'] = {'rows': st['rows'], 'reached': st['reached'], 'added': st['added'], 'named': st['named'],
                     'deduped': st['deduped'], 'no_page': st['no_page'], 'no_events': st['no_events'],
                     'refused': len(st['refused']), 'refused_total': len(st['refused']),
                     'refused_rows': st['refused'][:50],
                     'duplicates_merged': merged_dup,
                     'duplicates_report': dup_report,
                     'stop': st.get('stop') or st.get('http_error'),
                     'published_with_page_disagreement': _held['published'],
                     'score_from_centre': fill_stats['filled'],
                     'score_from_centre_held': fill_stats['held']}
    # 2026-12-08: the counters a reader needs every cycle, in the document and not only in a log
    # nobody opens. no_page sat in the build log while 32 finished rows were in it, so the number that explained the
    # gap was the one number not published.
    _states = {}
    for _r in doc2['rows']:
        _s = _r.get('scorers_state') or 'unknown'
        _states[_s] = _states.get(_s, 0) + 1
    _cov = {'rows': len(doc2['rows']),
            'parsed': _states.get('parsed', 0),
            'not_parsed': _states.get('not_parsed', 0),
            'needs_review': _states.get('needs_review', 0),
            'absent_at_source': sum(1 for _r in doc2['rows'] if _r.get('scorers_absence') == 'absent_at_source'),
            'no_page': st['no_page'],
            'review_cleared': _rv['cleared'],
            'review_cleared_with_centre_list': _rv['cleared_with_centre_list'],
            'review_cleared_365_only': _rv['cleared_365_only'],
            'review_still_held': _rv['still_held'],
            'goal_names_filled': _names['filled'],
            'goal_names_left_null': _names['left_null'],
            'scorer_names_arabic': _ncount['arabic'],
            'scorer_names_latin_only': _ncount['latin_only'],
            'scorer_names_none': _ncount['none'],
            'fallback_365': st.get('fallback_365', 0),
            'ids_attached': ids_filled,
            'ids_refused': len(st.get('id_refused') or [])}
    doc2['build']['coverage'] = _cov
    doc2['build']['id_refused_rows'] = (st.get('id_refused') or [])[:50]
    print('coverage: rows %(rows)d | parsed %(parsed)d | not_parsed %(not_parsed)d | needs_review '
          '%(needs_review)d | absent_at_source %(absent_at_source)d | no_page %(no_page)d | ids attached '
          '%(ids_attached)d | ids refused %(ids_refused)d' % _cov)
    if dup_report.get('chalked_off_dropped'):
        print('REFUSING TO WRITE: the collapse would drop %d chalked-off goal(s) that a copy of their fixture '
              'carried, so this run publishes nothing' % dup_report['chalked_off_dropped'])
        record_refusal(OUT, doc2, _before_nn, nonnull(doc2),
                       why='the collapse would drop %d chalked-off goal(s)' % dup_report['chalked_off_dropped'])
        return 2
    # Owner 2026-12-13 (parent): a count that disagrees with the score used to stop this whole file from being
    # written. Measured that night: the lane was red for 11 hours and published nothing, because 53 of 303 finished
    # rows in match_center.json carry a goal count that does not equal the score - and the rows that were right went
    # unpublished with them. A wrong row that says so on itself is worth more than a whole file that says nothing.
    # So the disagreement is marked on the row, counted on the file, and the coverage ratio becomes a flag instead of
    # a refusal. The only thing that still refuses the write is a file with no rows at all.
    _score_by_key = {}
    try:
        with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as fh:
            for _c in (json.load(fh) or {}).get('matches') or []:
                _sc = _c.get('score') or {}
                if (_c.get('match_key') and isinstance(_sc.get('home'), int)
                        and isinstance(_sc.get('away'), int)):
                    # Owner 2026-12-13 (parent): the ratio and the test that reads it must count the same rows.
                    # The test measures the centre's finished rows that carry a scorers object - "an unknown
                    # scorer list is not a lost goal" - so this carries that same flag and skips the same rows,
                    # otherwise the file publishes one denominator and the gate measures another and they disagree
                    # forever. Third element: the centre row has a scorer list.
                    _score_by_key[str(_c['match_key'])] = (_sc['home'], _sc['away'],
                                                           _c.get('scorers') is not None)
    except (OSError, ValueError):
        _score_by_key = {}
    # Parent 2026-12-13: 28 scorer entries published with no photo and nothing on the entry to say why, so a reader
    # could not tell a picture the source does not have from one this build never looked for. The entry now carries
    # `photo_absent`: `not_in_source` when the row has a photo field the source left empty, `not_looked_up` when the
    # entry carries no photo field at all - the second is our gap and is named as one.
    _pa = {'not_in_source': 0, 'not_looked_up': 0}
    # Before the count, so the row that carries `goals` and the counter that measures it are the same list.
    _goals_published = publish_only_the_goals_that_count(doc2['rows'])
    print('goals: %d goal(s) published across %d row(s) as `goals`, beside the full event log in `scorers`'
          % (_goals_published, len(doc2['rows'])))
    for _r in doc2['rows']:
        for _e in (_r.get('scorers') or []):
            if not isinstance(_e, dict):
                continue
            # 2026-12-14 (parent 09:28 Cairo): an entry with no name and no reason is the same defect as a photo
            # with no reason - the reader cannot tell a source that never named the scorer from one this build never
            # asked. Every unnamed entry now says `source_has_no_name`, and a named one carries no reason at all.
            if _e.get('player_name_ar'):
                _e.pop('name_reason', None)
            else:
                _e.setdefault('name_reason', 'source_has_no_name')
            if _e.get('photo'):
                _e.pop('photo_absent', None)
                continue
            _e['photo_absent'] = 'not_in_source' if 'photo' in _e else 'not_looked_up'
            _pa[_e['photo_absent']] += 1
    _gc_matched = _gc_mismatch = _gc_checked = 0
    # Owner 2026-12-13 (parent): the build resumes from the published file, so a row this run does not re-check kept
    # the mark a previous run put on it. Measured on run 73: the file carried 27 `count_mismatch` rows while the
    # counter for that run said 18, and the lane refused its own output - the 9 extra were rows whose centre row no
    # longer carries a scorer list, so the comparison that produced the mark can no longer be made. A mark is a
    # statement about a comparison, so it is cleared here and written back only for the rows this run compared: the
    # marks on the file are then the counter, by construction, and neither can outlive its evidence.
    for _r in doc2['rows']:
        _r.pop('goal_count_state', None)
        _r.pop('count_from_events', None)
        _r.pop('score_from_centre', None)
    for _r in doc2['rows']:
        _fs = _r.get('final_score')
        if not (isinstance(_fs, list) and len(_fs) == 2 and all(isinstance(x, int) for x in _fs)):
            continue
        _centre = _score_by_key.get(str(_r.get('match_key')))
        if _centre is None or not _centre[2]:
            continue
        _gc_checked += 1
        _lst = _r.get('scorers') or []
        # Owner 2026-12-13: the check counted every entry on the row, including a goal the page marked `disallowed`,
        # while the canonical counter below (`goal_count`) counts only GOAL_ENTRY_TYPES. Measured on the published
        # file: 33 rows read as a mismatch for that reason alone, and every one of them matched once the non-goals
        # were excluded - a disallowed goal is an event on the card, not a goal in the score. One counter, or the
        # number that measures the file disagrees with the number the file publishes.
        _from_events = [goal_count(_lst, 'home'), goal_count(_lst, 'away')]
        _r['count_from_events'] = _from_events

        _r['score_from_centre'] = [_centre[0], _centre[1]]
        if _from_events == [_centre[0], _centre[1]]:
            _gc_matched += 1
            _r['goal_count_state'] = 'count_matches_score'
        else:
            _gc_mismatch += 1
            _r['goal_count_state'] = 'count_mismatch'
    _ratio = (_gc_matched / _gc_checked) if _gc_checked else None
    doc2['counts'] = {
        'photo_absent_not_in_source': _pa['not_in_source'],
        'photo_absent_not_looked_up': _pa['not_looked_up'],
        'goal_count_rows_checked': _gc_checked,
        'goal_count_matched_rows': _gc_matched,
        'goal_count_mismatch_rows': _gc_mismatch,
        'goal_count_ratio': (round(_ratio, 4) if _ratio is not None else None),
        'goal_count_floor': GOAL_COUNT_FLOOR,
        # the floor is a signal, not a gate: a file below it still publishes, and says so here
        'coverage_below_floor': (bool(_ratio is not None and _ratio < GOAL_COUNT_FLOOR)),
        'note': ('a row whose goal events do not add up to the centre score publishes with '
                 'goal_count_state=count_mismatch and carries count_from_events and score_from_centre, so the '
                 'disagreement is readable on the row instead of holding the whole file back. '
                 'goal_count_state is count_matches_score or count_mismatch, and no other value is written.'),
    }
    print('photos: %d scorer entr(ies) carry no photo (not_in_source %d, not_looked_up %d)'
          % (_pa['not_in_source'] + _pa['not_looked_up'], _pa['not_in_source'], _pa['not_looked_up']))
    print('goal_count: checked %d row(s) against match_center.json · matched %d · mismatch %d · ratio %s · '
          'below floor %s' % (_gc_checked, _gc_matched, _gc_mismatch,
                              ('%.3f' % _ratio) if _ratio is not None else '-',
                              doc2['counts']['coverage_below_floor']))
    if not doc2['rows']:
        print('REFUSING TO WRITE: the file carries no rows at all - that is the one case this lane still refuses')
        record_refusal(OUT, doc2, _before_nn, nonnull(doc2), why='the file carries no rows at all')
        return 2
    if a.write:
        # the rows already in the file are skipped by --skip-done, so a name fix has to run
        # on the whole document and not only on the rows this run built.
        _moved = sum(len(move_latin_names(row.get('scorers') or [])) for row in doc2.get('rows') or [])
        if _moved:
            print('latin names moved out of the Arabic field: %d' % _moved)
        write_attempt(doc2, nonnull(doc2), False, path=OUT)
        changed, was, marker = write_feed(doc2)
        print('written', OUT, '| changed %s | marker %s -> %s' % (changed, was, marker))


if __name__ == '__main__':
    main()
