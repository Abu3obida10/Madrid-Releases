"""A reaper that cannot measure feeding must not report zero feeding.

Parent 2026-12-16 14:05 (Cairo). Measured on origin/main: the rows
2026-12-16|10:00|ys:4397|ys:194011 and 2026-12-16|10:00|ys:6582|ys:8699 were
preseeded_from_channels at 10:00Z with no minute and no score. A run at 12:04Z
read a lane document from 08:19:59Z (13,273 s old; the run printed that it was
stale), found no feeding in it, and drop_unfed_preseed removed both at 124
minutes past kickoff against UNFED_PRESEED_DROP_MIN 30. The scope filter was
not the remover: both keys were present after load and gone before it.

Absence of measurement is not measurement of absence. A stale document may
leave a row as it is and may add one; it may not remove one. Both directions are
tested here, because a fix that simply stops deleting hides in "deletes
correctly" otherwise.
"""
import copy
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import live_from_lane as L  # noqa: E402

NOW = '2026-12-16T12:04:00Z'


def a_row():
    return {'match_key': '2026-12-16|10:00|ys:4397|ys:194011', 'date': '2026-12-16',
            'kickoff_utc': '2026-12-16T10:00:00Z', 'state': 'preseeded_from_channels',
            'status': 'not_started', 'minute': None, 'score_home': None, 'score_away': None}


def live_with(row):
    return {'rows': [row]}


def test_a_stale_lane_does_not_drop_the_row():
    live = live_with(a_row())
    lane = {'generated_utc': '2026-12-16T08:19:59Z'}  # 13,241 s old at NOW
    dropped = L.drop_unfed_preseed(live, NOW, lane=lane)
    assert dropped == 0, 'a stale lane dropped %d row(s)' % dropped
    assert len(live['rows']) == 1, 'the row was removed on a stale document'


def test_an_unknown_age_does_not_drop_the_row():
    live = live_with(a_row())
    dropped = L.drop_unfed_preseed(live, NOW, lane={})
    assert dropped == 0, 'an unmeasurable age dropped %d row(s)' % dropped
    assert len(live['rows']) == 1


def test_a_fresh_lane_still_drops_the_row():
    live = live_with(a_row())
    lane = {'generated_utc': '2026-12-16T12:03:00Z'}  # 60 s old at NOW
    dropped = L.drop_unfed_preseed(live, NOW, lane=lane)
    assert dropped == 1, 'a fresh lane dropped %d row(s), expected the unfed row to go' % dropped
    assert live['rows'] == []


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)

def test_every_call_site_says_which_rows_were_already_published():
    """A rule enforced at two of three call sites is enforced at none.

    Measured on run 49806361735 at 13:20:50Z: the paused path called drop_unfed_preseed without published_keys and
    removed the two 10:00Z rows, while the main path printed "no row dropped". The paused path is the one that runs
    most of the day.
    """
    import io as _io
    src = _io.open(os.path.join(ROOT, 'scripts', 'live_from_lane.py'), encoding='utf-8').read()
    calls = [ln.strip() for ln in src.splitlines()
             if 'drop_unfed_preseed(' in ln and 'def drop_unfed_preseed' not in ln]
    assert calls, 'no call site found'
    missing = [c for c in calls if 'published_keys=' not in c]
    assert not missing, 'a call site does not say which rows were already published: %r' % (missing,)


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
