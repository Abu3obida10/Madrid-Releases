"""A row that names the fixture carries the transponder of the channel it is on, or null.

Owner 2026-12-14 (parent): "match_channels.json مالهاش خانة تردد أصلًا ... مصدرها channels_frequencies.json بالاسم،
واللي مش موجود يبقى null مش سطر مخترع." The frequencies were published all along in the file the app reads; the row
that names the fixture had no way to reach them.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import channel_merge as cm  # noqa: E402

SAT = {'satellite': "Es'hail-2", 'position': '26.0E', 'frequency': 10810, 'polarity': 'H'}
REGISTRY = [
    {'channel_id': 'beinsports5', 'channel_ar': 'بي إن سبورت 5', 'name_key': 'beinsports5',
     'aliases_ar': ['beIN 5'], 'satellites': [SAT]},
    {'channel_id': 'starzplay-admn', 'channel_ar': 'ستارزبلاي', 'name_key': 'starzplay',
     'aliases_ar': [], 'satellites': []},
]


def test_a_broadcast_id_resolves_even_when_the_row_name_is_a_platform_label():
    rows = [{'match_key': 'k', 'channel': 'stc tv / StarzPlay',
             'broadcasts': [{'channel': 'ستارزبلاي', 'channel_id': 'starzplay-admn'},
                            {'channel': 'بي إن سبورت 5', 'channel_id': 'beinsports5'}]}]
    # the primary label names no registry channel, so the row takes the first broadcast that has a transponder
    out = cm.attach_satellites(rows, REGISTRY)
    assert rows[0]['satellites'] == [SAT]
    assert rows[0]['satellites_from'] == 'channel_id:beinsports5'
    assert out['by_id'] == 1


def test_a_name_resolves_through_the_registry_names_and_aliases():
    rows = [{'match_key': 'k', 'channel': 'بي إن سبورت 5', 'broadcasts': []}]
    cm.attach_satellites(rows, REGISTRY)
    assert rows[0]['satellites'] == [SAT]
    assert rows[0]['satellites_from'] == 'name:بي إن سبورت 5'


def test_an_unknown_channel_is_null_and_says_so():
    rows = [{'match_key': 'k', 'channel': 'قناة مش موجودة', 'broadcasts': []}]
    out = cm.attach_satellites(rows, REGISTRY)
    assert rows[0]['satellites'] is None
    assert rows[0]['satellites_from'] is None
    assert out['absent'] == 1


def test_a_known_channel_with_no_recorded_transponder_is_null_not_an_empty_list():
    rows = [{'match_key': 'k', 'channel': 'ستارزبلاي', 'broadcasts': []}]
    out = cm.attach_satellites(rows, REGISTRY)
    assert rows[0]['satellites'] is None
    assert rows[0]['satellites_from'] == 'name:ستارزبلاي'   # found, and it has none recorded
    assert out['empty'] == 1


def test_no_frequency_appears_that_the_registry_does_not_carry():
    rows = [{'match_key': 'k', 'channel': 'بي إن سبورت 5', 'broadcasts': []}]
    cm.attach_satellites(rows, REGISTRY)
    assert rows[0]['satellites'] == REGISTRY[0]['satellites']
    assert rows[0]['satellites'][0]['frequency'] == 10810
