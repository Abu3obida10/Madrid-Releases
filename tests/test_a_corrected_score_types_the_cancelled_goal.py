#!/usr/bin/env python3
"""A correction that lowers a score leaves the cancelled goal in the list, typed disallowed.

The row 2026-12-17|20:00|ys:10200|ys:10204 published 1-1 with a score_correction_note_ar saying the 83' goal was
still in the list typed «ملغي», while the list carried it as a goal that counted. type_the_cancelled_goals() reads
the tick; this cancellation came from data/score_corrections.json, which it never saw.
Run: python3 tests/test_a_corrected_score_types_the_cancelled_goal.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as b  # noqa: E402


def main():
    rec = {
        'match_key': '2026-12-17|20:00|ys:10200|ys:10204',
        'score': {'home': 1, 'away': 2, 'source': 'live-lane/365scores'},
        'scorers': {
            'home': [{'player': 'كوستولاس', 'minute': 32, 'type': 'goal'}],
            'away': [{'player': 'بيليستري', 'minute': 62, 'type': 'goal'},
                     {'player': 'ياسين العياري', 'minute': 83, 'type': 'goal'}],
        },
    }
    corr = {'home': 1, 'away': 1,
            'superseded': {'home': 1, 'away': 2, 'source': 'live-lane/365scores',
                           'as_of': '2026-12-17T23:01:15Z'},
            'source': '365scores',
            'source_url': 'https://webws.365scores.com/web/game/?gameId=4828834',
            'read_at_utc': '2026-12-18T00:16:00Z',
            'says': 'the page reads 1 - 1 on a finished match; the published 1-2 counted the 83\' goal that the same source cancelled at 85\'',
            'note_ar': 'الصح 1-1، مش 1-2.'}
    fails = []
    if b.apply_score_corrections(rec, corr) != 1:
        fails.append('the correction was not applied')
    away = rec['scorers']['away']
    typed = [e for e in away if e.get('type') == 'disallowed']
    if len(typed) != 1:
        fails.append('expected exactly one disallowed goal, got %d' % len(typed))
    elif typed[0].get('minute') != 83:
        fails.append('the wrong goal was typed: minute %r' % (typed[0].get('minute'),))
    else:
        basis = typed[0].get('disallowed_basis') or {}
        if basis.get('event') != 'score_correction':
            fails.append('disallowed_basis.event is %r' % (basis.get('event'),))
        if basis.get('seen_at') != corr['read_at_utc']:
            fails.append('disallowed_basis.seen_at is %r' % (basis.get('seen_at'),))
        if not basis.get('says'):
            fails.append('disallowed_basis carries no page reading')
    counted = b.counting_goals_of(rec)
    if (counted.get('home'), counted.get('away')) != (1, 1):
        fails.append('counting goals are %r, expected 1-1' % (counted,))
    absent = rec.get('absent') or {}
    if 'goals' in absent:
        fails.append('the row still says its list belongs to the superseded score: %r' % (absent['goals'][:80],))
    if (rec.get('score_home'), rec.get('score_away')) != (1, 1):
        fails.append('the score was not corrected to 1-1: %r-%r' % (rec.get('score_home'), rec.get('score_away')))
    if len(away) != 2:
        fails.append('the goal was removed from the list instead of typed: %d entries' % len(away))
    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK the cancelled goal stays in the list, typed disallowed, with the page it was read from')
    return 0


if __name__ == '__main__':
    sys.exit(main())
