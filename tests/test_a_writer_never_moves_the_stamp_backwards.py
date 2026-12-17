"""A stamp moves forward or the bytes do not change.

Owner 2026-12-17 (parent 06:43 EET). Measured cause: a run cut at 112s wrote
`last_read_at 2026-12-16T05:41:57Z` over the `2026-12-17T04:36:48Z` a completed run had just written. One
interrupted run moved freshness backwards and every reader after it reported stale - correctly, for the bytes it
was handed. This test holds the writer to the rule.
"""
import contextlib
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import feed_stamp  # noqa: E402


def _write(path, doc):
    with io.open(path, 'w', encoding='utf8') as f:
        json.dump(doc, f, ensure_ascii=False)


def _read(path):
    with io.open(path, encoding='utf8') as f:
        return json.load(f)


def test_an_older_stamp_is_refused_and_nothing_is_written():
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_channels.json')
        _write(path, {'matches': [{'match_key': 'a'}], 'last_read_at': '2026-12-17T04:36:48Z'})
        before = _read(path)
        doc = {'matches': [{'match_key': 'b'}], 'last_read_at': '2026-12-16T05:41:57Z'}
        with contextlib.redirect_stdout(out):
            try:
                feed_stamp.save_feed(path, doc, read_at='2026-12-16T05:41:57Z',
                                     scope={'merged': False, 'by': 'test'})
            except ValueError as e:
                refused = str(e)
            else:
                refused = ''
        assert refused, 'an older stamp was written; the writer has no guard'
        assert 'is older than on-disk' in refused, refused
        assert '2026-12-16T05:41:57Z' in refused and '2026-12-17T04:36:48Z' in refused, refused
        assert _read(path) == before, 'the file changed on a refused write'
    assert 'refused: new last_read_at' in out.getvalue(), out.getvalue()


def test_a_forward_stamp_still_writes():
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_channels.json')
        _write(path, {'matches': [{'match_key': 'a'}], 'last_read_at': '2026-12-17T04:36:48Z'})
        doc = {'matches': [{'match_key': 'b'}], 'last_read_at': '2026-12-17T05:00:00Z'}
        with contextlib.redirect_stdout(out):
            feed_stamp.save_feed(path, doc, read_at='2026-12-17T05:00:00Z',
                                 scope={'merged': False, 'by': 'test'})
        after = _read(path)
        assert after['last_read_at'] == '2026-12-17T05:00:00Z', after.get('last_read_at')
        assert after['matches'] == [{'match_key': 'b'}], after.get('matches')
    assert 'refused' not in out.getvalue(), out.getvalue()


def test_two_stamps_in_the_same_second_both_write():
    """A stamp with milliseconds and one without name the same instant; the guard is not a millisecond ruler."""
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_channels.json')
        _write(path, {'matches': [{'match_key': 'a'}], 'last_read_at': '2026-12-17T04:32:22Z'})
        doc = {'matches': [{'match_key': 'b'}], 'last_read_at': '2026-12-17T04:32:22.283Z'}
        with contextlib.redirect_stdout(out):
            feed_stamp.save_feed(path, doc, read_at='2026-12-17T04:32:22.283Z',
                                 scope={'merged': False, 'by': 'test'})
        after = _read(path)
        assert after['matches'] == [{'match_key': 'b'}], after.get('matches')
    assert 'refused' not in out.getvalue(), out.getvalue()


def test_less_than_two_seconds_older_passes():
    """1.9s older is the same read written at two moments; the owner's tolerance is two full seconds."""
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_channels.json')
        _write(path, {'matches': [{'match_key': 'a'}], 'last_read_at': '2026-12-17T04:32:22.900Z'})
        doc = {'matches': [{'match_key': 'b'}], 'last_read_at': '2026-12-17T04:32:21.000Z'}
        with contextlib.redirect_stdout(out):
            feed_stamp.save_feed(path, doc, read_at='2026-12-17T04:32:21.000Z',
                                 scope={'merged': False, 'by': 'test'})
        assert _read(path)['matches'] == [{'match_key': 'b'}], 'a 1.9s gap was refused'
    assert 'refused' not in out.getvalue(), out.getvalue()


def test_two_full_seconds_older_is_refused():
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'match_channels.json')
        _write(path, {'matches': [{'match_key': 'a'}], 'last_read_at': '2026-12-17T04:32:23.100Z'})
        doc = {'matches': [{'match_key': 'b'}], 'last_read_at': '2026-12-17T04:32:21.000Z'}
        with contextlib.redirect_stdout(out):
            try:
                feed_stamp.save_feed(path, doc, read_at='2026-12-17T04:32:21.000Z',
                                     scope={'merged': False, 'by': 'test'})
            except ValueError as e:
                refused = str(e)
            else:
                refused = ''
        assert 'is older than on-disk' in refused, refused
