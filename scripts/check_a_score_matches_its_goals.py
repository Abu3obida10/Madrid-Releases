#!/usr/bin/env python3
"""A finished row's goal list has to add up to its score, in the centre and in the events file.

2026-12-13 (parent 22:37): "الحارس الجديد: يفشل ويسمّي أي صف finished مجموع أهدافه ≠ سكوره ... وميقررش مين الصح".

Measured on the served document at 22:40 Cairo: 37 of the 806 rows carried a goal list whose count was not the
score. Where a page had been read (11 of them) the page agreed with the centre every time, so this guard does not
decide which side is right - it names the row and both numbers and stops, and a person settles it.

Two things are counted and never fail, because they are the documented state of the data and not a new defect:
`withheld` - the events lane held a row's list back on purpose (it carries `events_withheld` with the numbers), and
`no_page` - a scored row that names no page its score was read from. A guard that stays red for a number it already
knows is a guard people learn to walk past.
"""
import json
import sys


def check(centre, events):
    by_key = {r.get('match_key'): r for r in (events.get('matches') or []) if isinstance(r, dict) and r.get('match_key')}
    bad, withheld, no_page, scored, scored_unproven = [], 0, 0, 0, 0
    for rec in centre.get('matches') or []:
        if not isinstance(rec, dict):
            continue
        if str(rec.get('status') or '').strip().lower() != 'finished':
            continue
        sh, sa = rec.get('score_home'), rec.get('score_away')
        if not (isinstance(sh, int) and isinstance(sa, int)):
            continue
        scored += 1
        want = sh + sa
        key = rec.get('match_key')
        if not rec.get('score_read_url'):
            no_page += 1
        if rec.get('score_verified') is False:
            scored_unproven += 1
        # the centre's own list, built from its own events
        sc = rec.get('scorers') if isinstance(rec.get('scorers'), dict) else {}
        got = len(sc.get('home') or []) + len(sc.get('away') or [])
        if got and got != want:
            bad.append('%s centre scorers=%d score=%d-%d' % (key, got, sh, sa))
        ev = by_key.get(key) or {}
        if ev.get('events_withheld'):
            withheld += 1
            continue
        goals = sum(1 for x in (ev.get('events') or []) if isinstance(x, dict) and x.get('type') == 'goal')
        if goals and goals != want:
            bad.append('%s match_events goals=%d score=%d-%d' % (key, goals, sh, sa))
    print('scored_finished=%d | no_page=%d | marked_unproven=%d | events_withheld=%d | disagreeing=%d'
          % (scored, no_page, scored_unproven, withheld, len(bad)))
    if bad:
        return ('%d finished row(s) whose goal list does not add up to the score: %s'
                % (len(bad), '; '.join(bad[:8])))
    return None


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as fh:
        _centre = json.load(fh)
    with open(sys.argv[2], encoding='utf-8') as fh:
        _events = json.load(fh)
    error = check(_centre, _events)
    if error:
        print('::error title=a score matches its goals::' + error)
    sys.exit(1 if error else 0)
