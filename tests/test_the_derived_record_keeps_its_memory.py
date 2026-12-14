"""The derived-fields record keeps a memory of every field it has ever seen, and counts how long a row stays stuck.

Owner 2026-12-15 (parent 00:18 Cairo): the record stood at {"rows": 0, "fields": ""} on three consecutive commits, so
the guard's "a known backlog publishes with a mark" path could never engage and it stopped the build on six ordinary
values. A field once seen is known and passes; a field never seen stops the build; a row stuck past three builds is
named as an error instead of sitting there quietly; and a value that moves leaves the record.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import derived_fields as d  # noqa: E402


def _tmp():
    fd, path = tempfile.mkstemp(suffix='.json')
    os.close(fd)
    os.unlink(path)
    return path


def _doc(*keys):
    return {'matches': [{'match_key': k, 'updated_at': '2026-12-14T20:00:00Z'} for k in keys]}


def test_a_field_the_record_has_seen_does_not_stop_the_build():
    path = _tmp()
    d.record(_doc('a'), [('a', 'commentator_state', 's', 'not_announced_yet', 'why')], path=path)
    recorded = d.read_record(path)
    # a later build where the same field is stuck on a different row: known, so it publishes
    assert d.stop_on_new([('b', 'commentator_state', 's', 'x', 'why')], recorded) == []


def test_a_field_never_seen_stops_the_build():
    path = _tmp()
    d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path)
    recorded = d.read_record(path)
    try:
        d.stop_on_new([('b', 'channel_state', 's', 'v', 'why')], recorded)
    except SystemExit as e:
        assert 'channel_state' in str(e)
    else:
        raise AssertionError('an unseen field must stop the build')


def test_the_first_seen_build_is_kept_and_the_build_count_goes_up():
    path = _tmp()
    first = d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path)
    seen = first['fields']['commentator_state']['first_seen_build']
    second = d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path,
                      recorded=d.read_record(path))
    entry = second['fields']['commentator_state']
    assert entry['first_seen_build'] == seen
    assert entry['builds']['a'] == 2


def test_a_resolved_value_leaves_the_record():
    path = _tmp()
    d.record(_doc('a', 'b'), [('a', 'commentator_state', 's', 'v', 'why'),
                              ('b', 'commentator_state', 's', 'v', 'why')], path=path)
    after = d.record(_doc('a', 'b'), [('a', 'commentator_state', 's', 'v', 'why')], path=path,
                     recorded=d.read_record(path))
    assert after['fields']['commentator_state']['rows'] == ['a']
    assert 'b' not in after['fields']['commentator_state']['builds']


def test_a_row_stuck_past_three_builds_is_named_as_an_error(capsys=None):
    path = _tmp()
    recorded = None
    for _ in range(4):
        recorded = d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path, recorded=recorded)
    out = d.report_long_stuck(recorded, limit=3)
    assert out and out[0][0] == 'a' and out[0][1] == 'commentator_state' and out[0][2] > 3


def test_the_old_shape_still_reads():
    path = _tmp()
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'rows': {'k': {'fields': ['commentator_state']}}, 'count': 1}, fh)
    assert d.stop_on_new([('k2', 'commentator_state', 's', 'v', 'why')], d.read_record(path)) == []


def test_an_empty_record_is_a_record_with_no_memory_and_does_not_stop_the_build():
    path = _tmp()
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'rows': {}, 'count': 0, 'fields': {}}, fh)
    # measured 2026-12-14: the record stood at {"rows": 0, "fields": ""} and stopped two builds on six ordinary values
    assert d.stop_on_new([('a', 'commentator_state', 's', 'v', 'why')], d.read_record(path)) == []
