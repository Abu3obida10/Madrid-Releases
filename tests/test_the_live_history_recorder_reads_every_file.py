"""The live-history recorder records the rows that are in play in ANY file the lane wrote, not in the first one.

Owner 2026-12-16 14:00Z, measured on the mirror: its guard printed "in play by status: 2026-12-16|14:30|ys:177356|...,
14:45|..., 15:00|..., 14:30|..." and the recorder printed "0 row(s) in play - nothing to record" in the same run.
match_live.json holds 406 rows of its own, so the first non-empty list won and live_ticks.json - where the four live
rows were - was never opened. The recorder shipped in b16e9f85c without this module, which is why nothing caught it.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import record_live_history as R  # noqa: E402

KEY = '2026-12-16|14:30|ys:177356|ys:1523706'


def a_root(match_live_rows, ticks):
    root = tempfile.mkdtemp()
    open(os.path.join(root, 'match_live.json'), 'w', encoding='utf-8').write(json.dumps({'rows': match_live_rows}))
    open(os.path.join(root, 'live_ticks.json'), 'w', encoding='utf-8').write(json.dumps({'matches': ticks}))
    return root


def lines(root, day='2026-12-16'):
    p = os.path.join(root, 'live_history', '%s.jsonl' % day)
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()]


def test_a_live_row_in_the_ticks_file_is_recorded_when_the_other_file_has_rows():
    root = a_root([{'match_key': '2026-12-16|20:00|ys:1|ys:2', 'status': 'scheduled', 'score_home': None,
                    'score_away': None}],
                  {KEY: {'match_key': KEY, 'status': 'LIVE', 'minute': 34, 'score_home': 1, 'score_away': 0}})
    assert R.main(['--root', root, '--now', '2026-12-16T14:35:00Z']) == 0
    got = lines(root)
    assert len(got) == 1, 'the live row in live_ticks.json was not recorded (got %d line(s))' % len(got)
    assert got[0]['match_key'] == KEY and got[0]['minute'] == 34


def test_the_extra_time_states_count_as_in_play():
    for st in ('live_et', 'live_pens', 'HT', 'LIVE'):
        root = a_root([], {KEY: {'match_key': KEY, 'status': st, 'minute': 100}})
        assert R.main(['--root', root, '--now', '2026-12-16T14:35:00Z']) == 0
        assert len(lines(root)) == 1, 'a row with status %r was not treated as in play' % st


def test_the_same_match_at_the_same_minute_is_written_once():
    root = a_root([], {KEY: {'match_key': KEY, 'status': 'LIVE', 'minute': 34}})
    R.main(['--root', root, '--now', '2026-12-16T14:35:00Z'])
    R.main(['--root', root, '--now', '2026-12-16T14:35:20Z'])
    assert len(lines(root)) == 1, 'the same minute was written twice'


def test_a_cycle_with_nothing_in_play_writes_no_file():
    root = a_root([{'match_key': '2026-12-16|20:00|ys:1|ys:2', 'status': 'finished'}], {})
    assert R.main(['--root', root, '--now', '2026-12-16T14:35:00Z']) == 0
    assert lines(root) == [], 'a file was written with nothing in play'


def test_a_row_the_tick_does_not_carry_is_not_written():
    """Owner 2026-12-18 (parent 08:38 Cairo): one file, one vocabulary.

    The tick is the live source; a `match_live.json` row the tick does not carry would arrive with its own word
    (`finished`, `not_started`) beside the tick's (`FT`, `LIVE`), and a reader comparing the two compares words. The
    filter used to run only when the ticks set was non-empty, so "no ticks" read as "do not filter".
    """
    root = a_root([{'match_key': '2026-12-16|20:00|ys:1|ys:2', 'status': 'finished'}],
                  {KEY: {'match_key': KEY, 'status': 'FT', 'minute': 90}})
    assert R.main(['--root', root, '--now', '2026-12-16T14:35:00Z']) == 0
    got = lines(root)
    assert [g['match_key'] for g in got] == [KEY], 'a row the tick does not carry was written: %r' % got
    assert got[0]['status'] == 'FT'


def test_an_unreadable_ticks_file_records_nothing_and_says_why(capsys):
    root = tempfile.mkdtemp()
    open(os.path.join(root, 'match_live.json'), 'w', encoding='utf-8').write(
        json.dumps({'rows': [{'match_key': KEY, 'status': 'LIVE', 'minute': 10}]}))
    open(os.path.join(root, 'live_ticks.json'), 'w', encoding='utf-8').write('{not json')
    assert R.main(['--root', root, '--now', '2026-12-16T14:35:00Z']) == 0
    assert lines(root) == [], 'a line was written with no tick to agree with'
    assert 'no readable live_ticks.json' in capsys.readouterr().out


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
