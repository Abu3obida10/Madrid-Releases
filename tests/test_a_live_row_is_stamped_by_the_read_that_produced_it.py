"""A row that says `live` is stamped by the read that produced it, not by whichever field was first in a tuple.

Measured on the served centre 2026-12-15 17:16Z:
  2026-12-15|14:50|ys:101911|ys:101919   centre minute 16  tick minute 24  status_as_of 2026-12-14T00:52:43Z  updated_at null
  2026-12-15|15:00|ys:178268|ys:316504   centre minute  5  tick minute 13  status_as_of 2026-12-14T00:52:43Z  updated_at null
Both rows were read by the tick at 15:14:41Z. The stamp came from `channel_state_read_at`, the first field in
STATUS_AGE_FIELDS that carried any time at all, and it had not moved since the day before.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as B  # noqa: E402

OLD = '2026-12-14T00:52:43Z'
FRESH = '2026-12-15T15:14:41Z'


def test_a_live_row_takes_the_newest_read_not_the_first_field():
    rows = [{'match_key': 'a', 'status': 'live', 'channel_state_read_at': OLD, 'read_at_utc': FRESH}]
    B.stamp_status_age(rows)
    assert rows[0]['status_as_of'] == FRESH
    assert rows[0]['status_as_of_source'] == 'read_at_utc'


def test_a_live_row_takes_updated_at_from_that_same_read():
    rows = [{'match_key': 'a', 'status': 'live', 'channel_state_read_at': OLD, 'read_at_utc': FRESH}]
    B.stamp_status_age(rows)
    assert rows[0]['updated_at'] == FRESH, 'a live row with no updated_at is a row whose age cannot be read'


def test_an_older_read_never_overwrites_a_newer_updated_at():
    rows = [{'match_key': 'a', 'status': 'live', 'read_at_utc': OLD, 'updated_at': FRESH}]
    B.stamp_status_age(rows)
    assert rows[0]['updated_at'] == FRESH
    assert rows[0]['status_as_of'] == OLD


def test_a_finished_row_keeps_its_own_updated_at():
    rows = [{'match_key': 'b', 'status': 'finished', 'channel_state_read_at': OLD, 'read_at_utc': FRESH, 'updated_at': '2026-12-15T13:00:00Z'}]
    B.stamp_status_age(rows)
    assert rows[0]['status_as_of'] == FRESH, 'the newest read still wins for the stamp'
    assert rows[0]['updated_at'] == '2026-12-15T13:00:00Z', 'only a live row has its updated_at moved here'


def test_a_row_with_no_read_still_says_why():
    rows = [{'match_key': 'c', 'status': 'live'}]
    counts = B.stamp_status_age(rows)
    assert rows[0]['status_as_of'] is None
    assert 'no_read_stamped_this_row' in rows[0]['status_as_of_absent']
    assert counts['absent'] == 1
