"""The derived-fields record is two maps: what has ever been seen, and what is stuck now.

Owner 2026-12-15 (parent 00:21 Cairo): `known` is every (field, row) pair the guard has ever seen and only ever grows;
`live` is what is stuck now with a build count per row. The guard stops on a pair that is not in `known`, passes and
counts a pair that is, names a row stuck past three builds, and a resolved row leaves `live` while staying in `known`.
The field-level test this replaces could not tell a new value from a known one on a build whose record was empty, which
is how six ordinary values stopped two builds on 2026-12-14.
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


def test_a_pair_the_record_has_seen_does_not_stop_the_build():
    path = _tmp()
    d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path)
    recorded = d.read_record(path)
    assert d.stop_on_new([('a', 'commentator_state', 's', 'v', 'why')], recorded) == []


def test_a_new_row_on_a_known_field_does_not_stop_the_build():
    """The decision is per FIELD (parent 2026-12-15 18:19 Cairo), which is what `stop_on_new`'s docstring always said.

    Measured before the change: two ordinary rows (`2026-12-15|14:50|ys:101911|ys:101919` and
    `2026-12-15|17:30|ys:2530|ys:101915`) on the already-known field `commentator_state` stopped every centre build
    from 15:27Z, because the record was written after the stop and a stopped build commits nothing. A new row on a
    known defect is a case to burn down, not a new kind; a new FIELD still stops.
    """
    path = _tmp()
    d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path)
    recorded = d.read_record(path)
    assert d.stop_on_new([('b', 'commentator_state', 's', 'v', 'why')], recorded) == []


def test_a_field_never_seen_still_stops_the_build():
    path = _tmp()
    d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path)
    recorded = d.read_record(path)
    try:
        d.stop_on_new([('a', 'channel_state', 's', 'v', 'why')], recorded)
    except SystemExit as e:
        assert 'channel_state' in str(e)
    else:
        raise AssertionError('a field the record has never carried must stop the build')


def test_known_keeps_a_pair_after_the_value_is_resolved_and_live_lets_it_go():
    path = _tmp()
    d.record(_doc('a', 'b'), [('a', 'commentator_state', 's', 'v', 'why'),
                              ('b', 'commentator_state', 's', 'v', 'why')], path=path)
    after = d.record(_doc('a', 'b'), [('a', 'commentator_state', 's', 'v', 'why')], path=path,
                     recorded=d.read_record(path))
    assert after['known']['commentator_state']['rows'] == ['a', 'b']
    assert after['live']['commentator_state']['rows'] == ['a']
    assert 'b' not in after['live']['commentator_state']['builds']
    # and the pair that was resolved is still known, so it can never stop the build again
    assert d.stop_on_new([('b', 'commentator_state', 's', 'v', 'why')], after) == []


def test_a_clean_build_does_not_forget_what_it_has_seen():
    path = _tmp()
    d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path)
    clean = d.record(_doc('a'), [], path=path, recorded=d.read_record(path))
    assert clean['known']['commentator_state']['rows'] == ['a']
    assert d.stop_on_new([('a', 'commentator_state', 's', 'v', 'why')], clean) == []


def test_the_build_count_goes_up_while_a_row_stays_stuck():
    path = _tmp()
    recorded = None
    for _ in range(4):
        recorded = d.record(_doc('a'), [('a', 'commentator_state', 's', 'v', 'why')], path=path, recorded=recorded)
    assert recorded['live']['commentator_state']['builds']['a'] == 4
    out = d.report_long_stuck(recorded, limit=3)
    assert out and out[0][0] == 'a' and out[0][2] > 3


def test_an_empty_record_is_a_record_with_no_memory_and_does_not_stop_the_build():
    path = _tmp()
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'rows': {}, 'count': 0}, fh)
    assert d.stop_on_new([('a', 'commentator_state', 's', 'v', 'why')], d.read_record(path)) == []


def test_the_old_shape_still_reads():
    path = _tmp()
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump({'rows': {'k': {'fields': ['commentator_state']}}, 'count': 1}, fh)
    assert d.stop_on_new([('k', 'commentator_state', 's', 'v', 'why')], d.read_record(path)) == []
