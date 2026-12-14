#!/usr/bin/env python3
"""Goal events from a ysscores match page.

The regexes and the type table are the ones scripts/build_match_scorers.py has used on the published corpus since
2026-12-06 (event_name / event_id / player_a / player_s / min / class side), lifted into their own module so the live
reader and the finished-match reader cannot drift apart. Shape read off the page, not assumed:

  <div class="match-event-item goal for-team-b">
    <div class="time "> 85' <i></i></div>
    <a ... event_name="هدف" event_id="72258694" player_a="ياسر إبراهيم" player_a_image="https://imgs..."
       player_s="أشرف بن شرقي" player_s_image="...">
  - event_name is the type: هدف goal, ضربة جزاء penalty, هدف في مرماه own goal, هدف ملغي disallowed.
  - the class carries the side: for-team-a is home, for-team-b is away.
  - the page prints every event twice (one block per team column), so blocks are deduped by event_id.
  - min is the minute as an integer string; added time sits in the time div, not in min.
"""
import html
import re

BLOCK = re.compile(r'<div\s+class="match-event-item([^"]*)"')
A_TAG = re.compile(r'<a\b([^>]*)>', re.S)
EVENT_A = re.compile(r'<a\b([^>]*\bevent_name="[^"]*"[^>]*)>', re.S)
GOAL_TYPES = {'هدف': 'normal', 'ضربة جزاء': 'penalty', 'هدف في مرماه': 'own', 'هدف ملغي': 'disallowed'}
GOAL_ENTRY_TYPES = ('normal', 'penalty', 'own')
NOT_A_GOAL_TYPES = ('disallowed', 'penalty_missed')


def _attrs(s):
    return dict((k, html.unescape(v).strip()) for k, v in re.findall(r'([a-zA-Z_]+)="([^"]*)"', s))


def events(page):
    out, seen = [], set()
    pos = [(m.start(), m.group(1)) for m in BLOCK.finditer(page or '')]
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
        if eid:
            seen.add(eid)
        out.append(a)
    return out


def goals(page, include_disallowed=False):
    out = []
    for e in events(page):
        name = re.sub(r'\s+', ' ', (e.get('event_name') or '').replace('\n', ' ')).strip()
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
            photo = None
        assist = (e.get('player_s') or '').strip() or None if GOAL_TYPES[name] in ('normal', 'penalty') else None
        out.append({'side': side, 'minute': int(minute), 'type': GOAL_TYPES[name],
                    'player': (e.get('player_a') or '').strip() or None, 'photo': photo, 'assist': assist,
                    'event_id': e.get('event_id') or None})
    out.sort(key=lambda g: (g['minute'], g['side']))
    if not include_disallowed:
        out = [g for g in out if g['type'] in GOAL_ENTRY_TYPES]
    return out
