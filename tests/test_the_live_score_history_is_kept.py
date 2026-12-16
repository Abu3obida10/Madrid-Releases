"""The live recorder keeps a line per in-play match per minute, and never stops the lane.

Parent 2026-12-16 15:43 (Cairo): "مفيش تاريخ هي الإجابة". match_live.json carries a final score and a read clock,
live_ticks.json carries the current state only, so "did the live count add a goal or did the settlement?" cannot be
answered after a match. Four rows were confirmed wrong against the 365 page with kickoff-aware matching, and without
a history the cause of each is unrecoverable.

The recorder must also never be the reason a lane fails: a recorder that stops the publish is a recorder that costs
more than the data it keeps.
"""
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import record_live_history as R  # noqa: E402


def a_root(rows):
    d = tempfile.mkdtemp()
    io.open(os.path.join(d, 'match_live.json'), 'w', encoding='utf-8').write(
        json.dumps({'rows': rows}, ensure_ascii=False))
    return d


LIVE_ROW = {'match_key': 'k1', 'home_ar': 'أ', 'away_ar': 'ب', 'minute': "37'", 'status': 'live',
            'score_home': 1, 'score_away': 0, 'score_source': 'live-lane/365scores'}


def test_a_live_row_is_recorded_once_per_minute():
    root = a_root([LIVE_ROW])
    assert R.main(['--root', root, '--now', '2026-12-16T14:35:00Z']) == 0
    p = os.path.join(root, 'live_history', '2026-12-16.jsonl')
    assert os.path.exists(p), 'no history file was written'
    lines = io.open(p, encoding='utf-8').read().strip().splitlines()
    assert len(lines) == 1, 'expected one line, got %d' % len(lines)
    rec = json.loads(lines[0])
    assert rec['match_key'] == 'k1' and rec['minute'] == "37'" and rec['score_home'] == 1


def test_the_same_minute_twice_is_one_line():
    root = a_root([LIVE_ROW])
    R.main(['--root', root, '--now', '2026-12-16T14:35:00Z'])
    R.main(['--root', root, '--now', '2026-12-16T14:35:40Z'])
    p = os.path.join(root, 'live_history', '2026-12-16.jsonl')
    assert len(io.open(p, encoding='utf-8').read().strip().splitlines()) == 1


def test_a_new_minute_is_a_new_line():
    root = a_root([LIVE_ROW])
    R.main(['--root', root, '--now', '2026-12-16T14:35:00Z'])
    row = dict(LIVE_ROW, minute="38'", score_home=1, score_away=1)
    root2 = root
    io.open(os.path.join(root2, 'match_live.json'), 'w', encoding='utf-8').write(json.dumps({'rows': [row]}))
    R.main(['--root', root2, '--now', '2026-12-16T14:36:00Z'])
    p = os.path.join(root, 'live_history', '2026-12-16.jsonl')
    assert len(io.open(p, encoding='utf-8').read().strip().splitlines()) == 2


def test_nothing_in_play_writes_nothing_and_does_not_fail():
    root = a_root([dict(LIVE_ROW, status='finished')])
    assert R.main(['--root', root, '--now', '2026-12-16T14:35:00Z']) == 0
    assert not os.path.exists(os.path.join(root, 'live_history', '2026-12-16.jsonl'))


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
