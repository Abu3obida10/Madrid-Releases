"""A row whose fixture has kicked off keeps its place until the match is over.

Owner 2026-12-19 16:07 EET (parent): «صف بدأ لعبًا مايتشالش من ملف القنوات لحد ما يخلص». Measured on run
50492877255: four rows left match_satellite_verified.json for fixtures that kicked off at 12:30Z and were still
being played (سوانزي×بريستون، ميلوال×تشارلتون، بريستول×كارديف، واتفورد×بولتون), and guard_content_not_lost refused
the publish with «nothing on the row proves it is over». The guard was right; the build had nothing to say about
them because their channel is still pending.

The carry is bounded: the row leaves at kickoff + 150 minutes (2.5 h), which is the owner's ceiling - a row still
carried six hours in would be a dead row pretending to be live.
"""
import datetime
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(ROOT, 'scripts', 'derive_match_satellite.py')
NOW = datetime.datetime(2026, 12, 19, 13, 38, tzinfo=datetime.timezone.utc)


def _module():
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    spec = importlib.util.spec_from_file_location('derive_match_satellite_under_test', MOD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PUBLISHED = {
    'generated_at': '2026-12-19T13:12:00Z',
    'matches': [
        {'match_key': '2026-12-19|12:30|ys:10003|ys:8411', 'home': 'سوانزي سيتي', 'away': 'بريستون',
         'broadcasts': [{'channel': 'Sky Sports', 'access': 'satellite'}]},
        {'match_key': '2026-12-19|09:00|ys:1|ys:2', 'home': 'قديم', 'away': 'قديم',
         'broadcasts': [{'channel': 'x', 'access': 'satellite'}]},
        {'match_key': '2026-12-20|14:00|ys:3|ys:4', 'home': 'بكرة', 'away': 'بكرة', 'broadcasts': []},
    ],
}


def test_a_fixture_sixty_minutes_in_is_carried_with_its_stamp():
    carried, left = _module().carry_in_play_rows(
        {'2026-12-19|12:30|ys:10003|ys:8411'}, PUBLISHED, NOW)
    assert len(carried) == 1 and not left
    row = carried[0]
    assert row['carried_while_in_play'] is True
    assert row['last_verified_utc'] == '2026-12-19T13:12:00Z'
    assert row['last_verified_age_minutes'] == 26, 'the age is measured from the published stamp'
    assert '68 min' in row['carried_because']
    assert row['broadcasts'], 'the carried row keeps what the published file carried'


def test_a_fixture_four_hours_in_leaves():
    carried, left = _module().carry_in_play_rows({'2026-12-19|09:00|ys:1|ys:2'}, PUBLISHED, NOW)
    assert not carried
    assert left == ['2026-12-19|09:00|ys:1|ys:2']


def test_a_fixture_that_has_not_started_is_not_carried_by_this_rule():
    carried, left = _module().carry_in_play_rows({'2026-12-20|14:00|ys:3|ys:4'}, PUBLISHED, NOW)
    assert not carried and left == ['2026-12-20|14:00|ys:3|ys:4']


def test_a_row_the_published_file_never_carried_is_not_invented():
    carried, left = _module().carry_in_play_rows({'2026-12-19|13:00|ys:9|ys:9'}, PUBLISHED, NOW)
    assert not carried and left == ['2026-12-19|13:00|ys:9|ys:9']


def test_the_ceiling_is_two_and_a_half_hours():
    assert _module().CARRY_MAX_MIN == 150
