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

GAME = 'https://webws.365scores.com/web/game/?' + b365.C365 + '&gameId=%s'
SCHEMA = 'expected-lineups/1'
POSITION = {1: ('GK', 'حارس مرمى'), 2: ('DF', 'الدفاع'), 3: ('MF', 'الوسط'), 4: ('FW', 'الهجوم')}
PHOTO = 'https://imagecache.365scores.com/image/upload/v%s/Athletes/%s'
NO_XI_AR = 'المصدر لا يحمل تشكيلة متوقعة لهذه المباراة'


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def cairo_day(iso):
    t = b365.parse_iso(iso)
    return (t + dt.timedelta(hours=2)).strftime('%Y-%m-%d') if t else None


def player(m, photo_by_id):
    pos = POSITION.get((m.get('position') or {}).get('id'))
    if not pos:
        return None
    a = photo_by_id.get(m.get('id')) or {}
    return {
        'player_id': m.get('id'),
        'name_ar': a.get('name'),
        'name_latin': None,
        'name_ar_source': '365scores',
        'position': pos[0],
        'position_ar': pos[1],
        'shirt_number': a.get('jerseyNumber'),
        'photo': (PHOTO % (a.get('imageVersion'), a.get('athleteId'))) if a.get('athleteId') else None,
        'x': None,
        'y': None,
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
    return {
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
    for row in centre.get('matches') or []:
        t = b365.parse_iso(row.get('kickoff_utc'))
        if not t or not (lo <= t <= hi):
            continue
        key = row.get('match_key')
        day = cairo_day(row.get('kickoff_utc'))
        if day not in days:
            ds = '%s/%s/%s' % (day[8:10], day[5:7], day[0:4])
            try:
                days[day] = b365.get_json(b365.ALLSCORES % (ds, ds), 'day_%s.json' % day, a.refresh).get('games') or []
            except Exception as e:  # a source that will not answer is a state, not a crash
                days[day] = []
                print('listing %s failed: %s' % (day, e), file=sys.stderr)
        game, why, ev = b365.pick_game(row, days.get(day) or [], cross)
        base = {'match_key': key, 'kickoff_utc': row.get('kickoff_utc'),
                'competition_ar': row.get('competition_ar'),
                'home_name_ar': row.get('home_ar'), 'away_name_ar': row.get('away_ar')}
        if not game:
            unmapped.append(dict(base, home_ar=row.get('home_ar'), away_ar=row.get('away_ar'),
                                 reason='no_365_game', detail=why))
            continue
        gid = game.get('id')
        base.update({'game_365_id': gid, 'match_score': None, 'competition_match': ev})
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
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps({'out': a.out, 'counts': doc['counts'], 'fill': doc['fill'],
                      'unmapped_reasons': sorted({u['reason'] for u in unmapped})}, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
