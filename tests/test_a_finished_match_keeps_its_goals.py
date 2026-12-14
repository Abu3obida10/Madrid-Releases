"""A finished match keeps its goals: the centre publishes the list its own detail page stated.

Owner 2026-12-15 (parent 00:42 Cairo): the centre carried no goals at all - 859 rows and four fields - so a match that
left the live window took its goal list with it and the app's "goals under each team" had nothing to draw. The details
feed already carries `goals[]` per match and nothing published it. These tests hold the shape: the list is copied
unchanged, a goal with no name stays nameless, `name_source` is set only where a name is there, and a row with no
detail file gets no goals rather than an invented empty list.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as B  # noqa: E402


def _feed(tmpdir, match_key, goals, written='2026-12-14T20:00:00Z'):
    with open(os.path.join(tmpdir, match_key.replace('-', '_').replace('|', '_').replace(':', '_') + '.json'),
              'w', encoding='utf-8') as fh:
        json.dump({'match_key': match_key, 'goals': goals, 'written_at': written}, fh, ensure_ascii=False)


def _doc(*keys):
    return {'matches': [{'match_key': k} for k in keys]}


def test_the_goals_a_detail_page_states_reach_the_row(monkeypatch=None):
    d = tempfile.mkdtemp()
    key = '2026-12-04|12:30|a|b'
    _feed(d, key, [{'minute': 36, 'team': 'home', 'type': 'goal', 'player_ar': 'جودوين فرايداي',
                    'player_photo': 'p.png', 'state': 'single_source', 'source_urls': ['u']},
                   {'minute': 56, 'team': 'home', 'type': 'goal', 'player_ar': None,
                    'player_photo': None, 'state': 'live_ticks_365', 'source_urls': []}])
    old = B.MATCH_DETAILS_DIR
    B.MATCH_DETAILS_DIR = d
    try:
        doc = _doc(key, '2026-12-05|12:30|c|d')
        assert B.attach_goals_from_details(doc) == 1
        row = doc['matches'][0]
        assert len(row['goals']) == 2
        assert row['goals_source'] == 'match_details'
        assert row['goals_as_of'] == '2026-12-14T20:00:00Z'
        assert row['goals'][0]['player_ar'] == 'جودوين فرايداي'
        assert row['goals'][0]['name_source'] == 'match_details'
        # an unnamed goal keeps its minute and gets no invented name and no source
        assert row['goals'][1]['player_ar'] is None
        assert row['goals'][1]['name_source'] is None
        # a row with no detail file gets no goals at all
        assert 'goals' not in doc['matches'][1]
    finally:
        B.MATCH_DETAILS_DIR = old


def test_a_goal_list_is_never_invented_for_a_row_whose_page_states_none():
    d = tempfile.mkdtemp()
    key = '2026-12-06|12:30|e|f'
    _feed(d, key, [])
    old = B.MATCH_DETAILS_DIR
    B.MATCH_DETAILS_DIR = d
    try:
        doc = _doc(key)
        assert B.attach_goals_from_details(doc) == 0
        assert 'goals' not in doc['matches'][0]
    finally:
        B.MATCH_DETAILS_DIR = old
