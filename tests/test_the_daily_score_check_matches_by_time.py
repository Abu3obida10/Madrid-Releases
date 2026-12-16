"""The daily score check matches by time and name, counts what it could not match, and runs once a day.

Parent 2026-12-16 15:58 (Cairo): the number prints in the log every day; the matcher uses a time key; and "108 could
not be matched" is a blindness number, not a coverage number - it is not part of any ratio.

Parent 16:00 (Cairo): the gate is the day's own state file (a second run says "already checked today"), the run is
capped in requests and continues the uncovered days next cycle, and a 429 ends the run without failing the lane but
says in the log that it did not finish.

My own first pass proved the time key: matching by team names alone reported 6 wrong rows of 163, and two were the
matcher's error - the same two teams had played another fixture at another hour and the first name match won.
"""
import json
import os
import sys
import tempfile
import urllib.error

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


def a_root(rows):
    root = tempfile.mkdtemp()
    open(os.path.join(root, 'match_live.json'), 'w', encoding='utf-8').write(json.dumps({'rows': rows}))
    return root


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
    root = a_root([dict(ROW), dict(ROW, match_key='2026-12-08|21:00|ys:1|ys:2', home_ar='غير معروف',
                                away_ar='مجهول', kickoff_utc='2026-12-08T19:00:00Z')])
    C.fetch_day = lambda iso, timeout=25: [a_game(2, '2026-12-08T20:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 2.0, 1.0)]
    rc = C.main(['--root', root])
    assert rc == 0, 'a run with one agreeing row and one unmatched row returned %r, expected 0' % rc
    st = json.load(open(os.path.join(root, 'live_history', 'check-%s.json' % C.dt.datetime.utcnow().strftime('%Y-%m-%d'))))
    assert st['checked'] == 1 and st['same'] == 1 and st['unmatched'] == 1, st
    assert not st['differ'], 'the unmatched row was counted as a difference'


def test_a_differing_row_fails_only_a_strict_run():
    root = a_root([ROW])
    C.fetch_day = lambda iso, timeout=25: [a_game(2, '2026-12-08T20:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 4.0, 2.0)]
    assert C.main(['--root', root]) == 0, 'the lane run failed on a score difference instead of recording it'
    root2 = a_root([ROW])
    assert C.main(['--root', root2, '--strict']) == 1


def test_a_second_run_the_same_day_does_not_ask_the_source_again():
    root = a_root([ROW])
    calls = []

    def fake(iso, timeout=25):
        calls.append(iso)
        return [a_game(2, '2026-12-08T20:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 2.0, 1.0)]

    C.fetch_day = fake
    assert C.main(['--root', root]) == 0
    assert len(calls) == 1, 'the first run asked for %d days, expected 1' % len(calls)
    assert C.main(['--root', root]) == 0
    assert len(calls) == 1, 'the second run asked the source again instead of reading the day file'


def test_a_429_ends_the_run_without_failing_the_lane_and_says_it_did_not_finish():
    rows = [dict(ROW), dict(ROW, match_key='2026-12-09|20:00|ys:1|ys:2')]
    root = a_root(rows)

    def fake(iso, timeout=25):
        if iso == '2026-12-08':
            return [a_game(2, '2026-12-08T20:00:00+02:00', 'برشلونة', 'مانشستر سيتي', 2.0, 1.0)]
        raise urllib.error.HTTPError('u', 429, 'Too Many Requests', {}, None)

    C.fetch_day = fake
    assert C.main(['--root', root]) == 0, 'a throttled run failed the lane'
    st = json.load(open(os.path.join(root, 'live_history', 'check-%s.json' % C.dt.datetime.utcnow().strftime('%Y-%m-%d'))))
    assert st['days_covered'] == ['2026-12-08'], st
    assert not st['complete'], 'a throttled run was recorded as complete'
    assert 'throttled' in (st.get('note') or ''), st


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
