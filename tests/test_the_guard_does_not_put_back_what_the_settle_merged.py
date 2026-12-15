"""The settle pass survives the guard, and the guard still holds its own rule.

Owner 2026-12-14 (parent): the settle ran and the served centre did not change, because `guard_channels_array` read
the settled array as a row losing a broadcaster and restored the array it had published - duplicates and all.
Measured on the 16:36:54Z centre: the Al Ahly row still carried «أون سبورت onsport» with 11977 and 12015 beside
«ON Sport» with no id.

Two rules meet here and both have to hold:
  * one entry per channel and one line per position, on the row the app draws;
  * a row never loses a broadcaster it published, and a transponder that stops being listed stays as a record.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_match_center as b  # noqa: E402

IDX = {'onsport': {'channel_id': 'onsport', 'satellites': []},
       'onsportplus': {'channel_id': 'onsportplus', 'satellites': []}}

DUP_PUBLISHED = [{'match_key': '2026-12-14|18:00|ys:1|ys:2', 'channels': [
    {'name': 'أون سبورت', 'channel_id': 'onsport', 'satellites': [
        {'position': '7.0W', 'frequency_mhz': 11977, 'status': 'confirmed', 'primary_line': True},
        {'position': '7.0W', 'frequency_mhz': 12015, 'status': 'recorded'}]},
    {'name': 'ON Sport', 'channel_id': None, 'satellites': []}]}]


def _settled_row():
    return {'match_key': '2026-12-14|18:00|ys:1|ys:2', 'channels': [
        {'name': 'أون سبورت', 'channel_id': 'onsport', 'satellites': [
            {'position': '7.0W', 'frequency_mhz': 11977, 'status': 'confirmed', 'primary_line': True}]}]}


def test_a_merge_is_not_a_lost_broadcaster():
    out = [_settled_row()]
    b.settle_channel_entries(out, IDX)
    conflicts = b.guard_channels_array(out, DUP_PUBLISHED, IDX)
    assert conflicts == []
    assert len(out[0]['channels']) == 1
    assert [s['frequency_mhz'] for s in out[0]['channels'][0]['satellites']] == [11977]


def test_the_published_row_is_not_mutated_by_the_floor_settle():
    out = [_settled_row()]
    b.guard_channels_array(out, DUP_PUBLISHED, IDX)
    assert len(DUP_PUBLISHED[0]['channels']) == 2
    assert DUP_PUBLISHED[0]['channels'][1]['channel_id'] is None


def test_a_broadcaster_that_really_went_is_still_restored_and_restored_once():
    out = [{'match_key': '2026-12-14|18:00|ys:1|ys:2', 'channels': []}]
    conflicts = b.guard_channels_array(out, DUP_PUBLISHED, IDX)
    assert [c['kind'] for c in conflicts] == ['fewer_broadcasters']
    assert len(out[0]['channels']) == 1
    assert out[0]['channels'][0]['name'] == 'أون سبورت'


def test_a_carried_transponder_is_a_record_and_the_settle_does_not_delete_it():
    """Owner 2026-12-15 (parent), reading the card: «أون سبورت بلس» was drawn twice on one row, 11977 and 12015,
    and the second one had been stale since 2026-12-05. The record stays in the file - beside the entry, in
    `satellites_not_listed` - and only the live line is drawn. Nothing is deleted and the counter does not call
    the record a dropped line."""
    rows = [{'match_key': 'k', 'channels': [
        {'name': 'أون سبورت', 'channel_id': 'onsport', 'satellites': [
            {'position': '7.0W', 'frequency_mhz': 11977, 'status': 'confirmed', 'primary_line': True},
            {'position': '7.0W', 'frequency_mhz': 12015, 'status': 'not_listed', 'state': 'not_listed',
             'last_seen': '2026-12-13T02:00:00Z'}]}]}]
    st = b.settle_channel_entries(rows, IDX)
    entry = rows[0]['channels'][0]
    assert [s['frequency_mhz'] for s in entry['satellites']] == [11977]
    assert [s['frequency_mhz'] for s in entry['satellites_not_listed']] == [12015]
    assert entry['satellites_not_listed'][0]['state'] == 'not_listed'
    assert entry['satellites_not_listed'][0]['last_seen'] == '2026-12-13T02:00:00Z'
    assert st['lines_dropped'] == 0
    assert st['carried_moved'] == 1


def test_a_carried_transponder_with_no_live_line_is_still_drawn():
    """Nothing live holds that position, so the carried line is the only record of it and the card keeps it."""
    rows = [{'match_key': 'k', 'channels': [
        {'name': 'أون سبورت', 'channel_id': 'onsport', 'satellites': [
            {'position': '7.0W', 'frequency_mhz': 12015, 'status': 'not_listed', 'state': 'not_listed',
             'last_seen': '2026-12-13T02:00:00Z'}]}]}]
    b.settle_channel_entries(rows, IDX)
    assert [s['frequency_mhz'] for s in rows[0]['channels'][0]['satellites']] == [12015]
