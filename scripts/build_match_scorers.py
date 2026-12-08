#!/usr/bin/env python3
"""match_scorers.json: the goal scorers, side and minute of every finished match, parsed from the ysscores match page.

Owner 2026-12-07: "parse goal events from the source's match page into match_scorers.json, both sides, player name and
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
# apart. Owner 2026-12-07 (parent): a value that only exists in the data is a silent value - needs_review reached
# the served file while the note named two states and the schema stayed 2, which is the third time that evening.
SCORERS_STATES = ('parsed', 'not_parsed', 'needs_review')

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

    Owner 2026-12-07 (parent): reason_ar is the label exactly as the source wrote it, reason_state is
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


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = re.sub('[\u064b-\u0652\u0640]', '', s)
    s = s.translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    return re.sub(r'[^\w]+', '', s)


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


def goals(page):
    """[{side, minute, type, player, photo}] for the goals on the page. Empty list when the page carries none."""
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
    return out


def goal_count(scorers, side):
    return sum(1 for e in (scorers or []) if e.get('side') == side and (e.get('type') or 'normal') in GOAL_ENTRY_TYPES)


def dedupe(scorers):
    """One goal printed twice is one goal: same side, same player, same minute, same type."""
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

    Owner 2026-12-07: dropping one blindly can leave the card crediting an own goal to the team that conceded it, so
    the side kept is the one the page names for that own goal; when the page has no own goal for the player, the side
    whose count is still short of its score keeps it. Returns (scorers, dropped).
    """
    by_player = {}
    for i, e in enumerate(scorers):
        if (e.get('type') or '') == 'own' and e.get('player_name_ar'):
            by_player.setdefault(norm(e['player_name_ar']), []).append(i)
    drop = set()
    for name, idxs in by_player.items():
        sides = set(scorers[i].get('side') for i in idxs)
        if len(sides) < 2:
            continue
        page_side = [g['side'] for g in (page_goals or []) if g['type'] == 'own' and norm(g['player']) == name]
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


def merge_row(row, page_goals):
    """Add what the page has and the file does not, name what the file has but could not name. Returns (row, report)."""
    scorers = [dict(e) for e in (row.get('scorers') or [])]
    before = {'home': goal_count(scorers, 'home'), 'away': goal_count(scorers, 'away')}
    added = named = 0
    used = set()
    for g in page_goals:
        hit = None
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
                break
        # 2. the same goal under another spelling (Arabic here, Latin there): one unused entry at that minute
        if hit is None:
            same = [i for i, e in enumerate(scorers)
                    if i not in used and e.get('side') == g['side']
                    and (e.get('type') or 'normal') in (g['type'], 'normal') and e.get('minute') == g['minute']]
            if len(same) == 1:
                hit = same[0]
        if hit is None:
            scorers.append({'player_name_ar': g['player'], 'side': g['side'], 'minute': g['minute'], 'added': None,
                            'type': g['type'], 'photo': g['photo'], 'assist_ar': g.get('assist'),
                            'state': 'single_source_ysscores', 'unverified': False})
            added += 1
            continue
        used.add(hit)
        e = scorers[hit]
        if (e.get('type') or 'normal') == 'normal' and g['type'] != 'normal':
            e['type'] = g['type']   # the page knows a penalty or an own goal; a tick goal event does not
        if not e.get('player_name_ar') and g['player']:
            e['player_name_ar'] = g['player']
            e['photo'] = e.get('photo') or g['photo']
            e['state'] = 'two_source_agree'
            e['unverified'] = False
            named += 1
        elif e.get('minute') is None and g['minute'] is not None:
            e['minute'] = g['minute']
    scorers = dedupe(scorers)
    scorers, _own_dropped = one_own_goal(scorers, page_goals, row.get('final_score'))
    scorers.sort(key=lambda e: (e.get('minute') is None, e.get('minute') or 0, e.get('side') or ''))
    after = {'home': goal_count(scorers, 'home'), 'away': goal_count(scorers, 'away')}
    # 2026-12-07 (owner): a Latin name the feed printed is replaced with the map's Arabic spelling where the map has
    # one. This runs after dedupe and the own-goal pass, so it changes what a row prints and never how many goals a
    # row has: a display fix that moved a count would be the wrong kind of fix.
    _filled = fill_names_from_map(scorers, *load_name_map())
    out = dict(row)
    out['scorers'] = scorers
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

    Owner 2026-12-07: four rows of match_scorers print Latin names in an Arabic feed. Names come from a source or they
    stay as the feed printed them - nothing here transliterates by ear. An entry counts only when the map carries the
    Arabic spelling and the athlete page it was read from; a name the map has not resolved is left alone.
    """
    try:
        with open(path or NAME_MAP, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}, {}
    by_name, by_id = {}, {}
    for name, v in (doc.get('names') or {}).items():
        ar = (v.get('ar') or '').strip()
        if not ar or not (name or '').strip():
            continue
        by_name[name.strip().lower()] = v
        aid = v.get('athlete_id')
        if aid:
            by_id.setdefault(str(aid), v)
    return by_name, by_id


def athlete_id_of(photo):
    """The athlete id the photo URL carries (imagecache/.../Athletes/<id>), or None."""
    m = re.search(r'/Athletes/(\d+)', photo or '')
    return m.group(1) if m else None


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
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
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
    if any(not e.get('player_name_ar') for e in (row.get('scorers') or [])):
        return True
    fs = row.get('final_score')
    if isinstance(fs, list) and len(fs) == 2 and None not in fs:
        return goal_count(row.get('scorers'), 'home') != fs[0] or goal_count(row.get('scorers'), 'away') != fs[1]
    return True


CENTRE_GOAL_TYPE = {'goal': 'normal', 'penalty_goal': 'penalty', 'own_goal': 'own'}


def centre_scorer_rows(m, h, a):
    """The goals the centre already carries for a finished fixture, in this file's own flat shape.

    Owner 2026-12-07: the seed copied the score and dropped the goals, so 342 rows sat not_parsed while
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
    # adds up, so it is held for a person instead of published (owner's rule: nothing is guessed, and a list that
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


def seed_from_centre(doc, nows=None, centre=None):
    """Give the job a row for every finished fixture the centre carries and the file does not have.

    Owner 2026-12-07: the job started from its own published file and never read the centre, so a fixture the centre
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
    added = 0
    for m in centre.get('matches') or []:
        key = m.get('match_key')
        if not key or key in have or (m.get('status') or '').lower() != 'finished':
            continue
        sc = m.get('score') or {}
        h, a = sc.get('home'), sc.get('away')
        if not isinstance(h, int) or not isinstance(a, int):
            continue
        parts = key.split('|')
        # Owner 2026-12-07: the centre carries no ysscores match id, and this used to fall back to the first 'ys:'
        # part of the match key - which is a TEAM id, not a match id. 340 of the 342 seeded rows therefore asked for
        # /ar/match/<team id>/x and got a 404 that read like a dead source. The row keeps null instead, and the goals
        # it can already have come from the centre's own scorer lists.
        ys = m.get('ys_match_id') or None
        got = centre_scorer_rows(m, h, a)
        row = {'match_key': key, 'match_key_source': 'match_center',
               'date': m.get('date') or parts[0], 'kickoff_utc': m.get('kickoff_utc'),
               'competition': m.get('competition_ar'), 'home_name_ar': m.get('home_ar'),
               'away_name_ar': m.get('away_ar'),
               'home_slug': parts[2] if len(parts) > 2 else None,
               'away_slug': parts[3] if len(parts) > 3 else None,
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
    return doc, added


def repair_from_centre(doc, centre=None, live=None, fetch=None):
    """Fill the rows the file already carries from the centre, and drop a team id that was written as a match id.

    Owner 2026-12-07: seed_from_centre never touches a row that exists, so the 342 rows already published stayed
    empty even though match_center.json - the file this job reads - carried their goals all along. This is the same
    reading as the seed, applied to the rows that are already there: a row is parsed when the centre's goals add up
    to the centre's score, held for review when they do not, and left not_parsed when the centre has nothing.

    It also clears the ys_match_id that the old seed filled with the home team's id: 340 of the 342 carried one, and
    /ar/match/<team id>/x answers 404, which read as a dead source when the id was simply the wrong kind of id.

    Owner 2026-12-08 (main): the replacement id came from match_live and was written without ever opening its page,
    and two of the ids it wrote answer 404 today (4638377, 4795531). A repair that writes an unverified id turns a
    known-unknown into a confident wrong value, so the replacement is now read first: the page has to answer before
    the id is written, and a page that does not answer leaves the field empty with a note saying the repair did not
    confirm, rather than carrying an id nobody checked.
    """
    if centre is None:
        try:
            centre = json.load(open(CENTRE, encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - no centre, nothing to repair
            return doc, {'parsed': 0, 'needs_review': 0, 'team_id_cleared': 0, 'match_id_recovered': 0,
                         'match_id_unconfirmed': 0, 'untouched': 0}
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
    counts = {'parsed': 0, 'needs_review': 0, 'team_id_cleared': 0, 'match_id_recovered': 0,
              'match_id_unconfirmed': 0, 'untouched': 0}
    for row in doc.get('rows') or []:
        key = row.get('match_key')
        team_ids = set()
        for side in ('home_slug', 'away_slug'):
            v = row.get(side) or ''
            if v.startswith('ys:'):
                team_ids.add(v[3:])
        if row.get('ys_match_id') and str(row['ys_match_id']) in team_ids:
            real = live_ids.get(key)
            counts['team_id_cleared'] += 1
            head = ('2026-12-07: the value here was the home team id, not a match id - the old seed took the first '
                    'ys: part of the match key, and match_live.json records that same number as ys_home_team_id. ')
            if not real:
                row['ys_match_id'] = None
                row['ys_match_id_note'] = head + ('match_live carries no match id for this fixture either, so the '
                                                  'field is empty rather than wrong')
                continue
            # 2026-12-08: the id is written only when its page answers. This is the read the old repair skipped, and
            # it is why 4638377 and 4795531 sat in the file pointing at pages that do not exist.
            page = (fetch or (lambda u: get(u, 2.0, 300)))(PAGE % real)
            if not page:
                row['ys_match_id'] = None
                row['ys_match_id_note'] = head + ('match_live carries %s for this fixture, but its page did not '
                                                  'answer, so the repair did not confirm and the field is empty '
                                                  'rather than carrying an id nobody checked' % real)
                counts['match_id_unconfirmed'] += 1
                continue
            row['ys_match_id'] = real
            row['ys_match_id_note'] = head + ('It is replaced with the match id match_live carries for this '
                                              'fixture, and that page answered')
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

    Owner 2026-12-07: after the centre repair, 86 rows were still not_parsed and only 14 of them are actually missing
    an id - the rest sit in the same repo as the fixture, with the match page URL or ys_match_id written by the lane
    that read them. Reading it here is mechanical, not a scrape: nothing is fetched and nothing is guessed.

    Returns (ids, conflicts): ids maps match key to (id, source file), conflicts maps match key to the pairs that
    disagree, and a key in conflicts is never also in ids. Two files naming two ids for one fixture is not something
    this job settles on its own; the caller holds those rows for review.
    """
    root = root or ROOT
    keys = set(k for k in keys if k)
    per = dict((src, {}) for src in ID_SOURCES)

    def add(src, key, vals):
        vals = [str(v) for v in vals if v]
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


def attach_repo_ids(doc, root=None):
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
    counts = {'filled': 0, 'needs_review': 0, 'unresolved': 0}
    if not want:
        return doc, counts
    ids, conflicts = repo_match_ids(want, root=root)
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
            counts['unresolved'] += 1
            continue
        mid, src = got
        row['ys_match_id'] = mid
        row['ys_match_id_source'] = src
        row['ys_match_id_note'] = ('2026-12-07: id confirmed from %s in this repo, which records it for this fixture; '
                                   'the page itself was not opened here (ysscores answers 403 from the build sandbox), '
                                   'so whether it returns events is unknown until the next fetch' % src)
        counts['filled'] += 1
    return doc, counts


def normalize_scorers_lists(doc):
    """scorers is a list on every row; the unresolved state lives in scorers_state, never in the field's type.

    Owner 2026-12-07: 342 seeded rows carried scorers null with scorers_state not_parsed, and the file's own note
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
    return fixed


def dedupe_published_rows(doc):
    """A goal a row prints twice is one goal on the served file too, and the row then has to say so.

    Owner 2026-12-07 (parent): four rows carried the same goal twice - Harry Boyes 17' twice on a 6-2, and the same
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


def content_signature(doc):
    """Everything but the stamps: a publish whose content did not change is not a publish."""
    return json.dumps({k: v for k, v in doc.items() if k not in ('updated_at', 'updated', 'note', 'refresh_note')},
                      sort_keys=True, ensure_ascii=False)


def build(doc, only=None, limit=None, pace=2.0, budget=1800, fetch=None, offset=0, keys=None, skip_done=False,
          reason_ids=None):
    """Fill both sides of every row this run reaches. Returns (doc, stats)."""
    rows = doc.get('rows') or []
    nows = now_utc()
    stats = {'rows': len(rows), 'reached': 0, 'added': 0, 'named': 0, 'deduped': 0, 'no_page': 0,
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
            stats['no_page'] += 1
            out.append(row)
            continue
        # Owner 2026-12-07: a run that has spent its budget must stop reaching rows, not keep pacing through the
        # ones it will never fetch. Before this line the loop paced 12 s per remaining row after budget_stop, which
        # is why every scheduled run of refresh-match-scorers was killed by the 58-minute job timeout before it
        # could commit: 342 rows at 12 s is 68 minutes of wall clock, and nothing was ever saved.
        if stats.get('stop') or stats.get('budget_stop'):
            out.append(row)
            continue
        stats['reached'] += 1
        stats['seconds'] = time.time() - t0
        page = fetch(PAGE % ys_id) if fetch else get(PAGE % ys_id, pace, budget, stats=stats)
        if stats.get('stop'):
            stats['no_page'] += 1
            out.append(row)
            continue
        gs = goals(page) if page else []
        if not gs:
            stats['no_events'] += 1
            out.append(row)
            continue
        new, rep = merge_row(row, gs)
        fs = row.get('final_score')
        finished = isinstance(fs, list) and len(fs) == 2
        if finished and (rep['after']['home'] != fs[0] or rep['after']['away'] != fs[1]):
            # Owner 2026-12-07: this guard read one side only - a list with FEWER goals than the score was refused, a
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
    # owner 2026-12-07: this line was the clock, not the content. It is now set at the write (feed_stamp.save_feed),
    # which moves the marker only when a row actually changed. 21 of the 111 stamp lies in the history are this file.
    return doc, stats





TEAM_PAGE = 'https://www.ysscores.com/ar/team/%s'
DATE_SPAN = re.compile(r'<span class="date">\s*([^<]+?)\s*</span>')
MATCH_A = re.compile(r'<a\b[^>]*href="https://www\.ysscores\.com/ar/match/(\d+)/[^"]*"[^>]*>', re.S)
TITLE_RE = re.compile(r'<title>(.*?)</title>', re.S)


def _attr(tag, name):
    m = re.search(r'\b%s="([^"]*)"' % name, tag)
    return m.group(1) if m else None


def _team_id(link):
    m = re.search(r'/ar/team/(\d+)/', link or '')
    return m.group(1) if m else None


def page_fixtures(html):
    """Every fixture a page lists, each with the date heading above it when the page has one."""
    marks = [(m.start(), 'date', m) for m in DATE_SPAN.finditer(html or '')]
    marks += [(m.start(), 'match', m) for m in MATCH_A.finditer(html or '')]
    marks.sort(key=lambda x: x[0])
    out, cur = [], None
    for _, kind, m in marks:
        if kind == 'date':
            cur = m.group(1)
            continue
        tag = m.group(0)
        out.append({'id': m.group(1), 'home': _attr(tag, 'home_name'), 'away': _attr(tag, 'away_name'),
                    'home_id': _team_id(_attr(tag, 'home_link')), 'away_id': _team_id(_attr(tag, 'away_link')),
                    'date_label': cur})
    return out


def label_date(label):
    """'<weekday> 06-12-2026' -> '2026-12-06'."""
    m = re.search(r'(\d{2})-(\d{2})-(\d{4})', label or '')
    return '%s-%s-%s' % (m.group(3), m.group(2), m.group(1)) if m else None


LD_JSON = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def page_event(html):
    """What the match page itself says the fixture is: its own home/away team ids and kickoff.

    Owner 2026-12-08: the page's JSON-LD names both sides by team id, so the confirmation no longer depends on the
    Arabic spelling of a club ("غوزتيبه" in our row, "جوزتيبي" on the page; "شباب الأهلي دبي" against "شباب الأهلي").
    A spelling can differ and the id cannot.
    """
    for block in LD_JSON.findall(html or ''):
        try:
            data = json.loads(block)
        except Exception:
            continue
        for item in (data if isinstance(data, list) else [data]):
            if isinstance(item, dict) and item.get('@type') == 'SportsEvent':
                home = item.get('homeTeam') or {}
                away = item.get('awayTeam') or {}
                return {'home_id': _team_id(home.get('url')), 'away_id': _team_id(away.get('url')),
                        'home': home.get('name'), 'away': away.get('name'),
                        'start': (item.get('startDate') or '')[:19], 'name': item.get('name') or ''}
    return None


def _same(a, b):
    """Two spellings of one club name, close enough to be the same side."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    return a == b or a in b or b in a


def _same_name_in(title, name):
    t = norm(title)
    n = norm(name)
    if not n:
        return False
    return n in t or any(part in t for part in re.split(r'\s+', n) if len(part) > 3)


def resolve_match_id(row, fetch):
    """The ysscores match id for a row no file in the repo has an id for, or (None, why not).

    Owner 2026-12-08: 15 rows carry a real score and no id anywhere, so the job drops them before it opens a page.
    This reads the team's own page - the team id is already in the match key - and picks the fixture on the row's
    date by team id, so a different Arabic spelling of a club cannot break the match. Only when the key carries no
    team id does it fall back to names. The candidate is then opened and its title must name both teams and carry the
    row's score. Three facts have to agree; anything less writes no id and says why, because a guessed id sends the
    next run to the wrong match and nothing downstream can notice.
    """
    home, away = row.get('home_name_ar'), row.get('away_name_ar')
    want = row.get('date') or (row.get('match_key') or '')[:10]
    if not want:
        return None, 'the row carries no date to match a fixture against'
    teams = []
    for side in ('home_slug', 'away_slug'):
        v = row.get(side) or ''
        if v.startswith('ys:') and v[3:].isdigit():
            teams.append((side.split('_')[0], v[3:]))
    if not teams:
        return None, 'no ysscores team id in the match key, so there is no team page to read'
    tried, seen_total = [], 0
    for side, team in teams:
        html = fetch(TEAM_PAGE % team)
        if not html:
            tried.append('the team page %s did not answer' % team)
            continue
        seen = page_fixtures(html)
        seen_total += len(seen)
        on_date = [f for f in seen if label_date(f['date_label']) == want]
        hits = []
        if len(teams) == 2:
            other = teams[1][1] if side == 'home' else teams[0][1]
            for f in on_date:
                pair = (f['home_id'], f['away_id'])
                if (side == 'home' and pair == (team, other)) or (side == 'away' and pair == (other, team)):
                    hits.append(f)
        if not hits:
            hits = [f for f in on_date if _same(f['home'], home) and _same(f['away'], away)]
        if not hits:
            tried.append('team page %s lists %d fixture(s), %d of them on %s, none is %s vs %s'
                         % (team, len(seen), len(on_date), want, home, away))
            continue
        if len(hits) > 1:
            return None, ('%d fixtures on %s match (%s) - not choosing between them'
                          % (len(hits), want, ', '.join(h['id'] for h in hits)))
        mid = hits[0]['id']
        page = fetch(PAGE % mid)
        if not page:
            return None, 'the match page %s did not answer' % mid
        fs = row.get('final_score')
        score = '%d-%d' % (fs[0], fs[1]) if isinstance(fs, list) and len(fs) == 2 else None
        ev = page_event(page)
        if ev and ev.get('home_id') and ev.get('away_id'):
            ids = dict(teams)
            wrong = [side for side in ('home', 'away') if ids.get(side) and ids[side] != ev[side + '_id']]
            if wrong:
                return None, ('the page at %s is %s %s vs %s, not this fixture'
                              % (mid, ev['home'], ev['home_id'], ev['away_id']))
            if not (ev.get('start') or '').startswith(want):
                return None, 'the page at %s kicks off %s, not %s' % (mid, ev.get('start') or '?', want)
            kick = row.get('kickoff_utc') or ''
            if kick and ev.get('start') and ev['start'][:16] != kick[:16]:
                return None, 'the page at %s kicks off %s, the row says %s' % (mid, ev['start'], kick)
            if score and score not in page:
                return None, 'the page at %s does not carry the row score %s' % (mid, score)
            return mid, ('team page %s lists it on %s; the match page names team %s vs %s, kicks off %s, '
                         'and carries %s' % (team, want, ev['home_id'], ev['away_id'], ev.get('start') or '?',
                                             score or 'the row score'))
        t = TITLE_RE.search(page)
        title = t.group(1) if t else ''
        if not (_same_name_in(title, home) and _same_name_in(title, away)):
            return None, 'the page at %s does not name both teams (%r)' % (mid, title[:80])
        if score and score not in title:
            return None, 'the page at %s does not carry the row score %s (%r)' % (mid, score, title[-14:])
        return mid, ('team page %s lists it on %s, and the match page names both teams and carries the row score'
                     % (team, want))
    return None, '; '.join(tried) or 'no team page could be read'


def resolve_missing_ids(doc, fetch=None, pace=2.0, budget=600, limit=None, stats=None):
    """Give the rows with no id anywhere a proven one, and record why the others cannot be resolved."""
    counts = {'resolved': 0, 'no_source': 0}
    done = 0
    for row in doc.get('rows') or []:
        if row.get('scorers_state') != 'not_parsed' or row.get('ys_match_id'):
            continue
        if limit and done >= limit:
            break
        done += 1
        mid, why = resolve_match_id(row, fetch or (lambda u: get(u, pace, budget, stats=stats)))
        if mid:
            row['ys_match_id'] = mid
            row['ys_match_id_source'] = 'resolver: ysscores team page + match page'
            row['ys_match_id_note'] = '2026-12-08: resolved - %s' % why
            counts['resolved'] += 1
        else:
            row['ys_match_id_note'] = ('2026-12-08: no_source - %s. No id is written: the row stays not_parsed '
                                       'rather than carry a guess.' % why)
            counts['no_source'] += 1
    return doc, counts

TITLE_SCORE = re.compile(r'(\d+)\s*-\s*(\d+)\s*\|')


def page_score(page):
    """The score the page prints in its own title, or None when the title carries no score."""
    t = TITLE_RE.search(page or '')
    m = TITLE_SCORE.search(t.group(1)) if t else None
    return (int(m.group(1)), int(m.group(2))) if m else None


def heal_review_rows(doc, fetch=None, pace=2.0, budget=600, limit=None, stats=None):
    """A row held for review goes back to its page, and is published only when the page agrees with the row's score.

    Owner 2026-12-08 (main): a held row that publishes nothing is right, but a held row whose page carries the whole
    list is a row we could have published, and three of them had no mark at all. The rule here is one sentence: the
    page's own goal list and the page's own title score must both equal the row's score, and only then does the list
    get published from the page. A page that disagrees with the row's score keeps the row held and says so in its
    note, because a list that adds up to a different score is a new disagreement, not a fix. A stored id that answers
    404 is replaced only by the resolver's proven id, never by the number that failed.
    """
    counts = {'healed': 0, 'still_held': 0, 'no_page': 0}
    done = 0
    fetch = fetch or (lambda u: get(u, pace, budget, stats=stats))
    for row in doc.get('rows') or []:
        if row.get('scorers_state') != 'needs_review':
            continue
        if limit and done >= limit:
            break
        done += 1
        fs = row.get('final_score')
        if not (isinstance(fs, list) and len(fs) == 2):
            counts['still_held'] += 1
            continue
        mid = row.get('ys_match_id')
        page = fetch(PAGE % mid) if mid else None
        proven = None
        if not page:
            proven, why = resolve_match_id(row, fetch)
            if proven:
                page = fetch(PAGE % proven)
        if not page:
            row['note'] = ('%s | 2026-12-08: the page %s did not answer and no proven id was found, so the row stays '
                           'held for review' % ((row.get('note') or '').rstrip(), mid or 'none'))
            counts['no_page'] += 1
            continue
        ps = page_score(page)
        gl = goals(page)
        got = (goal_count(gl, 'home'), goal_count(gl, 'away'))
        if ps == tuple(fs) and got == tuple(fs):
            out, rep = merge_row(row, gl)
            out['scorers_state'] = 'parsed'
            out['note'] = ('%s | 2026-12-08: healed from the page - its title score is %d-%d and its own goal list '
                           'is %d-%d, both equal to this row, so the list is published from the page'
                           % ((row.get('note') or '').rstrip(), ps[0], ps[1], got[0], got[1]))
            if proven:
                out['ys_match_id'] = proven
                out['ys_match_id_source'] = 'resolver: ysscores team page + match page'
                out['ys_match_id_note'] = ('2026-12-08: the stored id %s answers 404 on ysscores; this is the id the '
                                           'resolver proved from the team page and the match page' % mid)
            row.clear()
            row.update(out)
            counts['healed'] += 1
            continue
        row['note'] = ('%s | 2026-12-08: the page says %s with a goal list of %d-%d against this row\'s %d-%d, so '
                       'the row stays held: publishing it would print a list that does not add up'
                       % ((row.get('note') or '').rstrip(),
                          ('%d-%d' % ps) if ps else 'no score', got[0], got[1], fs[0], fs[1]))
        if proven:
            row['ys_match_id'] = proven
            row['ys_match_id_source'] = 'resolver: ysscores team page + match page'
            row['ys_match_id_note'] = ('2026-12-08: the stored id %s answers 404 on ysscores; this is the id the '
                                       'resolver proved from the team page and the match page' % mid)
        counts['still_held'] += 1
    return doc, counts


def write_feed(doc, path=None):
    """Write this feed through save_feed, and refuse to publish a body whose marker did not move with it.

    Owner 2026-12-07: the served match_scorers.json was migrated from schema 2 to 3 at 19:16Z while updated_at stayed
    at 19:02Z, so every reader that caches by the marker was told the file had not changed when its shape had. A
    marker that can lie is worse than no marker: save_feed moves it with the body, and this fails loudly if a write
    ever comes back changed with the old marker, so the fault stops here instead of reaching the app.
    """
    path = path or OUT
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import feed_stamp
    with io.open(path, encoding='utf-8') as fh:
        was = feed_stamp.marker(json.load(fh))
    changed, marker = feed_stamp.save_feed(path, doc)
    if changed and marker == was:
        raise SystemExit('refusing to publish: the content changed but the marker did not move (%s)' % marker)
    return changed, was, marker


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--only')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--offset', type=int, default=0, help='skip this many rows (chunked runs on a slow source)')
    ap.add_argument('--keys-file', help='JSON list of match_keys to fill; the rest are carried untouched')
    ap.add_argument('--skip-done', action='store_true', help='skip rows that already agree with their score and are named')
    ap.add_argument('--pace', type=float, default=2.0)
    ap.add_argument('--budget', type=float, default=1800)
    ap.add_argument('--resolve-ids', action='store_true',
                    help='resolve the rows with no ysscores match id anywhere in the repo (team page + match page, '
                         'three facts must agree)')
    ap.add_argument('--resolve-limit', type=int, help='resolve at most this many rows this run')
    ap.add_argument('--heal-review', action='store_true',
                    help='re-read the page of every needs_review row and publish its list only when the page\'s own '
                         'score and its own goal list both equal the row\'s score')
    ap.add_argument('--heal-limit', type=int, help='heal at most this many held rows this run')
    a = ap.parse_args()
    doc = json.load(open(OUT, encoding='utf-8'))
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
              '%d held for review (two ids disagree), %d left without any id for the resolver'
              % (idrep['filled'], idrep['needs_review'], idrep['unresolved']))
    if a.resolve_ids:
        doc, idres = resolve_missing_ids(doc, pace=a.pace, budget=a.budget, limit=a.resolve_limit)
        if any(idres.values()):
            print('resolver: %d row(s) given an id proven by their team page and match page, %d left with no_source'
                  % (idres['resolved'], idres['no_source']))
    if a.heal_review:
        doc, hres = heal_review_rows(doc, pace=a.pace, budget=a.budget, limit=a.heal_limit)
        if any(hres.values()):
            print('review heal: %d held row(s) published from their page, %d still held, %d with no page'
                  % (hres['healed'], hres['still_held'], hres['no_page']))
    doc, seeded = seed_from_centre(doc)
    if seeded:
        print('seeded %d finished fixture(s) the centre carries and the file did not have' % seeded)
    doc2, st = build(doc, a.only, a.limit, a.pace, a.budget, offset=a.offset, keys=keys, skip_done=a.skip_done)
    if content_signature(doc2) == before:
        print('nothing filled: the content is identical to the published file, so nothing is written')
        return 0
    if len(doc2['rows']) < prev_n:
        raise SystemExit('refusing to write: %d rows over the published %d' % (len(doc2['rows']), prev_n))
    print('rows %d | reached %d | added %d | named %d | deduped %d | no_page %d | no_events %d | refused %d | reasons %d | stop %s'
          % (st['rows'], st['reached'], st['added'], st['named'], st['deduped'], st['no_page'], st['no_events'],
             len(st['refused']), st.get('reasons') or 0, st.get('stop') or st.get('http_error')))
    for r in st['refused']:
        print('REFUSED', r['match_key'], 'score', r['final_score'], 'before', r['before'], 'after', r['after'])
    if a.write:
        changed, was, marker = write_feed(doc2)
        print('written', OUT, '| changed %s | marker %s -> %s' % (changed, was, marker))


if __name__ == '__main__':
    main()
