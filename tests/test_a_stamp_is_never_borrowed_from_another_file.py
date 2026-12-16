"""A field that says "last read" is the newest read in the rows, or null - never another file's clock.

Owner 2026-12-16 (parent 23:53 EET). Measured on `origin/main`: `match_channels.json` carried
`last_read_at = 2026-12-16T19:54:30Z` while the newest read stamp in its own rows was `2026-12-16T05:41:57Z`, and 802
of its 1254 rows carry no read stamp at all. The header said "fresh" about a file nobody had read, so `lane_ages`
measured 117 minutes instead of 16 hours and no guard could see the real age.

The cause was a `fallback` argument: the published file took the reading layer's clock as its own. These tests hold
the rule at the two call sites that did it, and at the module that accepts the argument.
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import feed_stamp  # noqa: E402


def test_a_document_with_no_read_rows_gets_null_not_a_clock():
    doc = feed_stamp.stamp_from_rows({'matches': [{'match_key': 'k1'}]}, rows_key='matches', at='2026-12-16T19:54:40Z')
    assert doc['last_read_at'] is None, 'a file whose rows were never read claims a read'
    assert doc['updated'] == '2026-12-16T19:54:40Z'


def test_the_newest_read_in_the_rows_is_the_answer():
    doc = feed_stamp.stamp_from_rows({'matches': [{'read_at_utc': '2026-12-16T05:41:57Z'},
                                                  {'read_at_utc': '2026-12-16T04:00:00Z'}]},
                                     rows_key='matches', at='2026-12-16T19:54:40Z')
    assert doc['last_read_at'] == '2026-12-16T05:41:57Z'


def _source(rel):
    return io.open(os.path.join(ROOT, rel), encoding='utf-8').read()


def test_the_channels_layer_does_not_borrow_the_layer_clock():
    src = _source('scripts/ys_channel_layer.py')
    assert "stamp_from_rows(pub, fallback=" not in src, 'match_channels.json still borrows the layer clock'
    assert 'feed_stamp.stamp_from_rows(pub)' in src


def test_the_satellite_verified_file_does_not_borrow_the_channels_clock():
    src = _source('scripts/build_match_sat_verified.py')
    assert "fallback=mc.get('last_read_at')" not in src, 'a stamp is still carried from match_channels.json'
