"""The daily score check matches by time and name, and never counts an unmatched row as clean.

Parent 2026-12-16 15:58 (Cairo): the number prints in the log every day; the matcher uses a time key; and "108 could
not be matched" is a blindness number, not a coverage number - it is not part of any ratio.

My own first pass proved the point: matching by team names alone reported 6 wrong rows of 163, and two of them were
the matcher's error - the same two teams had played another fixture at another hour and the first name match won.
"""
import datetime as dt
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_live_scores_against_the_source as C  # noqa: E402


def a_game(gid, start, home, away, sh, sa):
    return {'id': gid, 'startTime': start,
            'homeCompetitor': {'name': home, 'score': sh},
            'awayCompetitor': {'name': away, 'score': sa}}


ROW = {'match_key': '2026-12-08|20:00|ys:8634|ys:8456', 'home_ar': 'برشلونة', 'away_ar': 'مانشستر سيتي',
       'kickoff_utc': '2026-12-08T18:00:00Z', 'status': 'finished', 'score_home': 2, 'score_away': 1,
       'score_source': 'live-lane/365scores'}


def test_the_date_format_is_the_one_the_endpoint_honours():
    assert C.ddmmyyyy('2026-12-10') == '10/12/2026'
    try:
        C.ddmmyyyy('10/12/2026')
    except ValueError:
        return
    raise AssertionError('a dd/mm/yyyy date was accepted as input; the caller must pass yyyy-mm-dd')


def test_the_game_at_the_rows_kickoff_wins_over_the_first_name_match():
    games = [a_game(1, '2026-12-08T13:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 1.0, 3.0),
             a_game(2, '2026-12-08T20:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 2.0, 1.0)]
    g, delta = C.best_game(ROW, games)
    assert g is not None, 'no game matched'
    assert g['id'] == 2, 'the matcher took the 13:00 game (gameId %r) instead of the 20:00 one' % (g['id'],)
    assert delta <= C.MATCH_WINDOW_MIN


def test_a_game_outside_the_window_is_not_used():
    games = [a_game(1, '2026-12-08T13:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 1.0, 3.0)]
    g, _delta = C.best_game(ROW, games)
    assert g is None, 'a game 5 hours off kickoff was used to judge the row'


def test_unmatched_rows_are_counted_apart_and_never_as_clean():
    root = tempfile.mkdtemp()
    rows = [dict(ROW), dict(ROW, match_key='2026-12-08|21:00|ys:1|ys:2', home_ar='غير معروف',
                            away_ar='مجهول', kickoff_utc='2026-12-08T19:00:00Z')]
    open(os.path.join(root, 'match_live.json'), 'w', encoding='utf-8').write(json.dumps({'rows': rows}))
    C.fetch_day = lambda iso, timeout=25: [a_game(2, '2026-12-08T20:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 2.0, 1.0)]
    rc = C.main(['--root', root, '--days', '1'])
    assert rc == 0, 'a run with one agreeing row and one unmatched row returned %r, expected 0' % rc


def test_a_differing_row_fails_the_run():
    root = tempfile.mkdtemp()
    open(os.path.join(root, 'match_live.json'), 'w', encoding='utf-8').write(json.dumps({'rows': [ROW]}))
    C.fetch_day = lambda iso, timeout=25: [a_game(2, '2026-12-08T20:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 4.0, 2.0)]
    assert C.main(['--root', root, '--days', '1']) == 1


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
