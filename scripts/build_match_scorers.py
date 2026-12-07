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
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'match_scorers.json')
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
PAGE = 'https://www.ysscores.com/ar/match/%s/x'

BLOCK = re.compile(r'<div\s+class="match-event-item([^"]*)"')
A_TAG = re.compile(r'<a\b([^>]*)>', re.S)
# a goal block can open with a video link before the event's own <a>: take the anchor that carries event_name
EVENT_A = re.compile(r'<a\b([^>]*\bevent_name="[^"]*"[^>]*)>', re.S)
GOAL_TYPES = {'هدف': 'normal', 'ضربة جزاء': 'penalty', 'هدف في مرماه': 'own', 'هدف ملغي': 'disallowed'}
GOAL_ENTRY_TYPES = ('normal', 'penalty', 'own')   # disallowed goals do not count towards the score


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
    out = dict(row)
    out['scorers'] = scorers
    rep = {'added': added, 'named': named, 'before': before, 'after': after,
           'dropped': max(0, (before['home'] + before['away']) - (after['home'] + after['away']))}
    return out, rep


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
    if any(not e.get('player_name_ar') for e in (row.get('scorers') or [])):
        return True
    fs = row.get('final_score')
    if isinstance(fs, list) and len(fs) == 2 and None not in fs:
        return goal_count(row.get('scorers'), 'home') != fs[0] or goal_count(row.get('scorers'), 'away') != fs[1]
    return True


def build(doc, only=None, limit=None, pace=2.0, budget=1800, fetch=None, offset=0, keys=None, skip_done=False):
    """Fill both sides of every row this run reaches. Returns (doc, stats)."""
    rows = doc.get('rows') or []
    nows = now_utc()
    stats = {'rows': len(rows), 'reached': 0, 'added': 0, 'named': 0, 'deduped': 0, 'no_page': 0,
             'no_events': 0, 'refused': [], 'requests': 0, 'budget_stop': False, 'seconds': 0.0, 'http_error': None}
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
        if stats.get('stop'):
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
        finished = isinstance(row.get('final_score'), list) and len(row['final_score']) == 2
        if finished and (rep['after']['home'] < row['final_score'][0] or rep['after']['away'] < row['final_score'][1]):
            stats['refused'].append({'match_key': key, 'before': rep['before'], 'after': rep['after'],
                                     'final_score': row.get('final_score')})
            out.append(row)
            continue
        if new.get('scorers') != (row.get('scorers') or []):
            stats['added'] += rep['added']
            stats['named'] += rep['named']
            stats['deduped'] += max(0, rep['dropped'])
            new['note'] = ('goals parsed from the ysscores match page at %s; %d added, %d named'
                           % (nows, rep['added'], rep['named']))
        out.append(new)
    doc = dict(doc)
    doc['rows'] = out
    doc['updated_at'] = nows
    return doc, stats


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
    a = ap.parse_args()
    doc = json.load(open(OUT, encoding='utf-8'))
    prev_n = len(doc.get('rows') or [])
    keys = set(json.load(open(a.keys_file, encoding='utf-8'))) if a.keys_file else None
    doc2, st = build(doc, a.only, a.limit, a.pace, a.budget, offset=a.offset, keys=keys, skip_done=a.skip_done)
    if len(doc2['rows']) < prev_n:
        raise SystemExit('refusing to write: %d rows over the published %d' % (len(doc2['rows']), prev_n))
    print('rows %d | reached %d | added %d | named %d | deduped %d | no_page %d | no_events %d | refused %d | stop %s'
          % (st['rows'], st['reached'], st['added'], st['named'], st['deduped'], st['no_page'], st['no_events'],
             len(st['refused']), st.get('stop') or st.get('http_error')))
    for r in st['refused']:
        print('REFUSED', r['match_key'], 'score', r['final_score'], 'before', r['before'], 'after', r['after'])
    if a.write:
        json.dump(doc2, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', OUT)


if __name__ == '__main__':
    main()
