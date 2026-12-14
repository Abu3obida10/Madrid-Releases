"""One entry per channel, one line per satellite, on the row the app draws.

Owner 2026-12-14 (parent), from the published centre on 2026-12-01|15:00|ys:687954|ys:205189: «أون سبورت ماكس» carried
two lines on 7.0W and the same channel came again as «On Sport Max» with no id, which is the line the screen drew as
"unknown satellite". Measured on the 15:44:36Z centre: 395 rows carry channels[], 87 repeat a channel, 80 carry a null
channel_id, 55 have two lines on one position.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_match_center as b  # noqa: E402

IDX = {'onsportmax': {'channel_id': 'onsportmax', 'satellites': []},
       'onsportplus': {'channel_id': 'onsportplus', 'satellites': []}}


def test_the_arabic_twin_wins_and_the_latin_one_is_merged_into_it():
    rows = [{'match_key': 'k', 'channels': [
        {'name': 'أون سبورت ماكس', 'channel_id': 'onsportmax',
         'satellites': [{'position': '7.0W', 'frequency_mhz': 11977, 'status': 'confirmed', 'primary_line': True}]},
        {'name': 'On Sport Max', 'channel_id': None, 'satellites': []}]}]
    st = b.settle_channel_entries(rows, IDX)
    assert len(rows[0]['channels']) == 1
    assert rows[0]['channels'][0]['name'] == 'أون سبورت ماكس'
    assert st['merged'] == 1


def test_a_null_id_is_filled_from_the_registry_so_the_app_can_merge():
    rows = [{'match_key': 'k', 'channels': [{'name': 'On Sport Plus', 'channel_id': None, 'satellites': []}]}]
    st = b.settle_channel_entries(rows, IDX)
    assert rows[0]['channels'][0]['channel_id'] == 'onsportplus'
    assert st['id_filled'] == 1


def test_one_line_per_position_and_the_confirmed_line_is_the_one_kept():
    rows = [{'match_key': 'k', 'channels': [
        {'name': 'أون سبورت ماكس', 'channel_id': 'onsportmax', 'satellites': [
            {'position': '7.0W', 'frequency_mhz': 12015, 'status': 'recorded'},
            {'position': '7.0W', 'frequency_mhz': 11977, 'status': 'confirmed', 'primary_line': True}]}]}]
    st = b.settle_channel_entries(rows, IDX)
    sats = rows[0]['channels'][0]['satellites']
    assert [s['frequency_mhz'] for s in sats] == [11977]
    assert st['lines_dropped'] == 1
    assert st['dropped'][0]['dropped_mhz'] == 12015   # the line that left is named, not silently gone


def test_two_positions_keep_both_lines():
    rows = [{'match_key': 'k', 'channels': [
        {'name': 'أون سبورت ماكس', 'channel_id': 'onsportmax', 'satellites': [
            {'position': '7.0W', 'frequency_mhz': 11977, 'status': 'confirmed'},
            {'position': '26.0E', 'frequency_mhz': 10810, 'status': 'confirmed'}]}]}]
    st = b.settle_channel_entries(rows, IDX)
    assert len(rows[0]['channels'][0]['satellites']) == 2
    assert st['lines_dropped'] == 0


def test_a_channel_nothing_resolves_is_left_alone_and_counted():
    rows = [{'match_key': 'k', 'channels': [{'name': 'قناة مجهولة', 'channel_id': None, 'satellites': []}]}]
    st = b.settle_channel_entries(rows, IDX)
    assert rows[0]['channels'][0]['channel_id'] is None
    assert st['unresolved'] == 1
