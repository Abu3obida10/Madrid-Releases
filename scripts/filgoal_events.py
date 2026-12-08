#!/usr/bin/env python3
"""Goal events from a FilGoal match page.

Owner 2026-12-08 (parent): 355 goals in match_scorers.json are named by ysscores alone, and the merge only ever
reads the ys page, so nothing can confirm them from FilGoal even when FilGoal has the goal. This reads the events
block FilGoal prints on its own match page.

Shape, read off four live pages and not assumed:
  <ul class="match-events-container" data-match-id="374234">
    <li><h3>انتهت</h3></li>                                   a phase marker, not an event
    <li><span class="extra"> 90 <b>+5</b> </span>
        <p class="l"><img alt="بطاقة حمراء"> <a href="/players/237298/…">name</a></p></li>
    <li><span class=""> 83 </span>
        <p class="r"><img alt="هدف"> <a href="/players/235294/…">name</a></p></li>
  </ul>
  - the minute is the first span's text; added time sits in a <b> inside it, so 90 + 5 reads 90+5
  - the side is the <p> class: r is the home side and l is the away side. That is not a guess: on three pages the
    goals per side matched the fixture's own score (3-1 with three r and one l, 1-0 with one r, 1-1 with one l and
    one r).
  - the event type is the img alt in Arabic. Two are goals: هدف and هدف عكسي.
  - the scorer is the anchor to /players/<id>/<slug>, which also carries a player id.

Anything this cannot read is rejected with a reason, never guessed: an alt it does not know (a penalty has not been
seen on a page yet), a minute that is not a number, a missing player, a missing side, and no events block at all.
"""
import argparse
import collections
import io
import json
import re
import sys

# 2026-12-08: a penalty goal was an unknown alt until the fetch read 54 pages and found it 10 times
# (إحراز ركلة جزاء, "scoring a penalty kick"). إهدار ركلة جزاء - missing one - has not been seen and stays unknown,
# so the two are not folded together: only the scoring one is a goal.
GOAL_TYPES = {'هدف': 'goal', 'هدف عكسي': 'own_goal', 'إحراز ركلة جزاء': 'goal'}
# طرد بإنذارين is a dismissal for two yellows: a red card by another name, and still not a goal.
OTHER_TYPES = {'بطاقة صفراء': 'yellow', 'بطاقة حمراء': 'red', 'طرد بإنذارين': 'red'}
KNOWN_ALTS = dict(GOAL_TYPES, **OTHER_TYPES)
SIDE = {'r': 'home', 'l': 'away'}

BLOCK = re.compile(r'<ul class="match-events-container"([^>]*)>(.*?)</ul>', re.S)
ITEM = re.compile(r'<li>(.*?)</li>', re.S)
MINUTE = re.compile(r'<span[^>]*>\s*(\d+)\s*(?:<b>\s*(\+\d+)\s*</b>)?\s*</span>')
PARA = re.compile(r'<p class="([lr])"')
ALT = re.compile(r'<img[^>]*alt="([^"]*)"')
PLAYER = re.compile(r'<a[^>]*href="/players/(\d+)/[^"]*"[^>]*>([^<]+)</a>')


def parse_events(html):
    """Every event the page prints, with the ones it could not read and why."""
    m = BLOCK.search(html or '')
    if not m:
        return {'match_id': None, 'events': [], 'goals': [], 'rejected': [{'reason': 'no_events_block'}],
                'unknown_alts': {}, 'phases': []}
    match_id = re.search(r'data-match-id="(\d+)"', m.group(1))
    events, rejected, unknown, phases = [], [], collections.Counter(), []
    for li in ITEM.findall(m.group(2)):
        h3 = re.search(r'<h3>(.*?)</h3>', li, re.S)
        if h3:
            phases.append(re.sub(r'\s+', ' ', h3.group(1)).strip())
            continue
        alt = ALT.search(li)
        player = PLAYER.search(li)
        minute = MINUTE.search(li)
        side = PARA.search(li)
        raw = {'alt': alt.group(1) if alt else None, 'player': player.group(2).strip() if player else None,
               'minute': (minute.group(1) + (minute.group(2) or '')) if minute else None,
               'side': side.group(1) if side else None}
        if alt and alt.group(1) not in KNOWN_ALTS:
            unknown[alt.group(1)] += 1
            rejected.append(dict(raw, reason='unknown_alt'))
            continue
        if not alt:
            rejected.append(dict(raw, reason='no_type'))
            continue
        if not minute:
            rejected.append(dict(raw, reason='minute_not_numeric'))
            continue
        if not player:
            rejected.append(dict(raw, reason='no_player'))
            continue
        if not side:
            rejected.append(dict(raw, reason='no_side'))
            continue
        events.append({'minute': int(minute.group(1)),
                       'added': int((minute.group(2) or '+0').replace('+', '')),
                       'side': SIDE[side.group(1)],
                       'type': KNOWN_ALTS[alt.group(1)],
                       'player': player.group(2).strip(),
                       'player_id': player.group(1)})
    goals = [e for e in events if e['type'] in ('goal', 'own_goal')]
    return {'match_id': match_id.group(1) if match_id else None, 'events': events, 'goals': goals,
            'rejected': rejected, 'unknown_alts': dict(unknown), 'phases': phases}


def summarise(html, name=''):
    r = parse_events(html)
    per_side = collections.Counter(g['side'] for g in r['goals'])
    reasons = collections.Counter(x['reason'] for x in r['rejected'])
    return {'page': name, 'match_id': r['match_id'], 'events': len(r['events']), 'goals': len(r['goals']),
            'goals_home': per_side.get('home', 0), 'goals_away': per_side.get('away', 0),
            'own_goals': sum(1 for g in r['goals'] if g['type'] == 'own_goal'),
            'rejected': len(r['rejected']), 'rejected_reasons': dict(reasons), 'unknown_alts': r['unknown_alts']}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', action='append', required=True)
    a = ap.parse_args()
    out = []
    for p in a.file:
        with io.open(p, encoding='utf-8') as f:
            out.append(summarise(f.read(), p))
    for row in out:
        print(json.dumps(row, ensure_ascii=False))
    tot = sum(r['goals'] for r in out)
    rej = sum(r['rejected'] for r in out)
    print('pages %d | goals %d | rejected %d | unknown alts %s'
          % (len(out), tot, rej, sorted({k for r in out for k in r['unknown_alts']})))
    return 0


if __name__ == '__main__':
    sys.exit(main())
