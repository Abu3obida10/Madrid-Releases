"""match_goals.json: the goals of every match, small enough to be served beside the centre.

Owner 2026-12-15 (parent 00:45 Cairo): the centre published 1230 goals inside a 10 MB file nobody reads, and the served
document carried `with_goals = 0`. The app reads what is served, so the goals get their own small file. These tests hold
the contract the app is being built against: `team` is home or away and is required, `player` is the Arabic name or
null and is never invented, `type` says whether the goal counts, and `source` says where a name came from.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_goals as G  # noqa: E402


def _feed(tmpdir, match_key, goals):
    p = os.path.join(tmpdir, match_key.replace('-', '_').replace('|', '_').replace(':', '_') + '.json')
    with open(p, 'w', encoding='utf-8') as fh:
        json.dump({'match_key': match_key, 'goals': goals}, fh, ensure_ascii=False)


def test_the_contract_fields_and_the_type_map():
    d = tempfile.mkdtemp()
    _feed(d, '2026-12-04|12:30|a|b', [
        {'minute': 36, 'team': 'home', 'type': 'goal', 'player_ar': 'جودوين فرايداي'},
        {'minute': 56, 'team': 'away', 'type': 'penalty', 'player_ar': None},
        {'minute': 70, 'team': 'home', 'type': 'own_goal', 'player_ar': 'س'},
        {'minute': 80, 'team': 'away', 'type': 'goal_disallowed', 'player_ar': 'ص'},
    ])
    old = G.DETAILS
    G.DETAILS = d
    try:
        doc = G.build()
    finally:
        G.DETAILS = old
    gs = doc['goals']['2026-12-04|12:30|a|b']
    assert doc['schema'] == 1 and 'generated_utc' in doc
    assert [g['type'] for g in gs] == ['goal', 'pen', 'own', 'disallowed']
    assert gs[0]['player'] == 'جودوين فرايداي' and gs[0]['source'] == 'match_details'
    # a goal whose page named nobody keeps null and gets no source
    assert gs[1]['player'] is None and gs[1]['source'] is None
    assert gs[0]['team'] == 'home' and gs[1]['team'] == 'away'


def test_a_goal_with_no_side_is_not_published():
    d = tempfile.mkdtemp()
    _feed(d, '2026-12-05|12:30|c|d', [{'minute': 10, 'team': None, 'type': 'goal', 'player_ar': 'x'}])
    old = G.DETAILS
    G.DETAILS = d
    try:
        doc = G.build()
    finally:
        G.DETAILS = old
    assert '2026-12-05|12:30|c|d' not in doc['goals']


def test_a_match_with_no_goals_has_no_key():
    d = tempfile.mkdtemp()
    _feed(d, '2026-12-06|12:30|e|f', [])
    old, oldt = G.DETAILS, G.LIVE_TICKS
    G.DETAILS, G.LIVE_TICKS = d, os.path.join(d, 'no_live_ticks.json')
    try:
        doc = G.build()
    finally:
        G.DETAILS, G.LIVE_TICKS = old, oldt
    assert doc['goals'] == {}


def test_a_penalty_the_source_calls_penalty_goal_is_a_pen():
    d = tempfile.mkdtemp()
    _feed(d, '2026-12-07|12:30|g|h', [{'minute': 20, 'team': 'home', 'type': 'penalty_goal', 'player_ar': 'س'}])
    old = G.DETAILS
    G.DETAILS = d
    try:
        doc = G.build()
    finally:
        G.DETAILS = old
    assert doc['goals']['2026-12-07|12:30|g|h'][0]['type'] == 'pen'


def test_a_cancelled_goal_is_published_with_its_type_not_dropped():
    import json as _json
    d = tempfile.mkdtemp()
    _feed(d, '2026-12-08|12:30|i|j', [{'minute': 21, 'team': 'away', 'type': 'goal', 'player_ar': 'ع'}])
    ticks = os.path.join(d, 'live_ticks.json')
    with open(ticks, 'w', encoding='utf-8') as fh:
        _json.dump({'matches': {'2026-12-08|12:30|i|j': {'events': [
            {'type': 'goal_disallowed', 'minute': 44, 'team': 'away'}]}}}, fh)
    old_d, old_t = G.DETAILS, G.LIVE_TICKS
    G.DETAILS, G.LIVE_TICKS = d, ticks
    try:
        doc = G.build()
    finally:
        G.DETAILS, G.LIVE_TICKS = old_d, old_t
    gs = doc['goals']['2026-12-08|12:30|i|j']
    assert [g['type'] for g in gs] == ['goal', 'disallowed']
    assert gs[1]['player'] is None
