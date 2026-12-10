"""A file whose bytes never change is the shape the integrity checker could not see.

Every other verdict asks whether a served file is valid and whether it lost rows. A lane that runs green and writes
nothing, and a file with no writer at all, pass all of them. These tests hold the two halves of the fix: the file's
own last change is remembered across runs (moved_at), and a file that has not moved in longer than STALL_HOURS is
reported, while the 27 files whose missing writer is already recorded are not reported again every run.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_integrity as P  # noqa: E402

LONG_AGO = '2020-01-01T00:00:00Z'


def test_a_first_sighting_claims_nothing():
    # no stored hash behind it, so "it moved today" is not a claim this run can support
    assert P.moved_at({}, 'sha-a', '2026-12-10T10:00:00Z') == '2026-12-10T10:00:00Z'


def test_the_same_hash_carries_the_stored_movement():
    known = {'sha256': 'sha-a', 'moved_at': LONG_AGO}
    assert P.moved_at(known, 'sha-a', '2026-12-10T10:00:00Z') == LONG_AGO


def test_a_new_hash_moves_the_file_today():
    known = {'sha256': 'sha-a', 'moved_at': LONG_AGO}
    assert P.moved_at(known, 'sha-b', '2026-12-10T10:00:00Z') == '2026-12-10T10:00:00Z'


def test_a_stored_hash_with_no_moved_at_is_not_a_stall():
    # a state file written before this field existed: the first run after it records now and claims nothing
    known = {'sha256': 'sha-a'}
    assert P.moved_at(known, 'sha-a', '2026-12-10T10:00:00Z') == '2026-12-10T10:00:00Z'


def test_an_unmoved_file_is_reported_with_its_age():
    now = {'match_stats.json': {'moved_at': LONG_AGO}}
    stalled = P.stalled_files(now)
    assert [n for n, _ in stalled] == ['match_stats.json']
    assert stalled[0][1] > P.STALL_HOURS


def test_an_archived_file_is_not_reported_again():
    archived = sorted(P.ARCHIVED_FILES)[0]
    now = {archived: {'moved_at': LONG_AGO}, 'match_stats.json': {'moved_at': LONG_AGO}}
    assert [n for n, _ in P.stalled_files(now)] == ['match_stats.json']


def test_a_file_with_no_usable_stamp_is_left_out():
    assert P.stalled_files({'x.json': {}, 'y.json': {'moved_at': 'not a date'}}) == []


def test_the_longest_stall_comes_first():
    now = {'a.json': {'moved_at': '2025-01-01T00:00:00Z'}, 'b.json': {'moved_at': LONG_AGO}}
    assert [n for n, _ in P.stalled_files(now)] == ['b.json', 'a.json']
