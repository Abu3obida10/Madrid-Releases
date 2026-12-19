"""The goal-page reader can be told which fixtures to read, and reads exactly those.

Owner 2026-12-19 (parent 18:54 Cairo): "شغّل قراية الـ35". The 48 rows the centre marks short are finished fixtures,
so in_play() excludes every one of them: a run with --max-fixtures could never look at them. These tests hold the
selection, the id taken from our own match_key, and the reason a page that does not answer leaves behind.
"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import fetch_live_goal_pages as F


def test_the_kickoff_comes_from_the_key():
    assert F._kickoff_of_key('2026-12-19|12:30|ys:9937|ys:10261') == '2026-12-19T12:30:00Z'
    assert F._kickoff_of_key('nonsense') is None


def test_the_ys_id_comes_from_the_key():
    assert F.ys_id_of_key('2026-12-19|12:30|ys:9937|ys:10261') == '9937'
    assert F.ys_id_of_key('2026-12-19|12:30|365:1|365:2') is None


def test_a_named_fixture_is_read_even_though_it_is_finished(tmp_path):
    root = str(tmp_path)
    os.makedirs(os.path.join(root, 'data'), exist_ok=True)
    keys = ['2026-12-02|19:00|ys:4032|ys:7854', '2026-12-05|15:00|ys:9833|ys:10253']
    json.dump({'rows': [{'match_key': keys[0], 'status': 'finished', 'kickoff_utc': '2026-12-02T19:00:00Z',
                         'ys_match_id': '4032'}]},
              open(os.path.join(root, 'match_live.json'), 'w'))
    assert F.in_play({'status': 'finished', 'kickoff_utc': '2026-12-02T19:00:00Z'},
                     F.parse_iso('2026-12-19T00:00:00Z')) is False
    F.main(['--root', root, '--offline', '--match-keys', ','.join(keys)])
    doc = json.load(open(os.path.join(root, 'data', 'live_goals_sources.json')))
    assert sorted(doc['matches']) == sorted(keys), 'only the named fixtures are read'
    assert doc['matches'][keys[1]]['ys_match_id'] == '9833', 'the second fixture is not in match_live at all'
    assert doc['matches'][keys[1]]['kickoff_utc'] == '2026-12-05T15:00:00Z'


def test_a_page_that_does_not_answer_says_why_and_adds_no_goal(tmp_path):
    root = str(tmp_path)
    os.makedirs(os.path.join(root, 'data'), exist_ok=True)
    json.dump({'matches': {'k|1': {'ys': {'status': 'ok', 'goals': [{'side': 'home', 'minute': 3,
                                                                     'player': 'x'}]}}}},
              open(os.path.join(root, 'data', 'live_goals_sources.json'), 'w'))
    F.main(['--root', root, '--offline', '--match-keys', 'k|1'])
    doc = json.load(open(os.path.join(root, 'data', 'live_goals_sources.json')))
    entry = doc['matches']['k|1']
    assert entry.get('carried_forward') == 'fixture not read this run'
    assert entry['ys']['goals'][0]['player'] == 'x', 'a goal is never lost because a run did not read the page'
