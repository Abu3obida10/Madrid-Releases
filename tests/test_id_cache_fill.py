#!/usr/bin/env python3
"""The id maps are a cache the build fills, not a source a person edits.

Owner 2026-12-08 (parent): a file one lane writes and no other lane reads is the whole disease in one line.
data/fotmob_id_fixes.json was written by scripts/resolve_fotmob_ids.py and read by build_match_stats.py only, so
a proved id changed nothing on a details screen. These are the rules that make the map fill itself: a proved fix
fills a gap, an unproved record never becomes an id, the resolve is bounded to the served window, and the proof is
the resolver's own.
"""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402


class FakeResolver:
    """Stands in for scripts/resolve_fotmob_ids: same two calls the build makes, no network."""

    def __init__(self, result):
        self.result = result
        self.calls = 0

    def load_maps(self):
        return ({}, {}, {})

    def one(self, row, ctx):
        self.calls += 1
        return row['match_key'], self.result

    def boom(self):
        raise RuntimeError('team page failed')


class MergingTheResolversFile(unittest.TestCase):
    def test_a_verified_fix_fills_a_gap(self):
        ids = {}
        filled = b.merge_id_fixes(ids, {'fixes': {'k1': {'status': 'found', 'new_id': '123', 'verified': True,
                                                         'evidence_url': 'https://www.fotmob.com/match/123'}}})
        self.assertEqual(filled, 1)
        self.assertEqual(b.proved_id(ids['k1']), '123')
        self.assertEqual(ids['k1']['proved_by'], 'data/fotmob_id_fixes.json')

    def test_an_unverified_record_never_becomes_an_id(self):
        ids = {}
        filled = b.merge_id_fixes(ids, {'fixes': {'k1': {'status': 'unverified', 'new_id': '123',
                                                         'verified': False}}})
        self.assertEqual(filled, 0)
        self.assertEqual(ids, {})

    def test_an_id_the_map_already_proves_is_not_overwritten(self):
        ids = {'k1': {'fotmob_id': '999', 'status': 'verified'}}
        b.merge_id_fixes(ids, {'fixes': {'k1': {'new_id': '123', 'verified': True}}})
        self.assertEqual(ids['k1']['fotmob_id'], '999')


class TheWindow(unittest.TestCase):
    def test_a_fixture_inside_the_window_is_resolved(self):
        now = time.time()
        rec = {'kickoff_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now + 3 * 86400))}
        self.assertTrue(b.in_resolve_window(rec, now=now))

    def test_a_fixture_far_outside_the_window_is_not(self):
        now = time.time()
        rec = {'kickoff_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now + 90 * 86400))}
        self.assertFalse(b.in_resolve_window(rec, now=now))

    def test_a_played_fixture_the_h2h_backfill_still_reads_is_resolved(self):
        # Forward ten days is right because nothing reads a fixture that far out yet. Backward it was wrong: the h2h
        # backfill reads 400 days and only queues a fixture that already has an id, so a played fixture outside the
        # old ten-day window could never be given the id that would let it be read. Measured 2026-12-11: 486 played
        # rows sat behind that closed window.
        now = time.time()
        rec = {'kickoff_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now - 60 * 86400))}
        self.assertTrue(b.in_resolve_window(rec, now=now))

    def test_a_fixture_older_than_the_h2h_backfill_is_not_resolved(self):
        now = time.time()
        rec = {'kickoff_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now - 401 * 86400))}
        self.assertFalse(b.in_resolve_window(rec, now=now))

    def test_a_key_with_no_kickoff_is_not_resolved(self):
        self.assertFalse(b.in_resolve_window({'kickoff_utc': ''}))


class ResolvingOne(unittest.TestCase):
    REC = {'match_key': 'k1', 'kickoff_utc': '2026-12-09T18:00:00Z'}

    def test_a_proved_resolve_is_written_into_the_map(self):
        ids = {}
        fake = FakeResolver({'status': 'found', 'new_id': '6054518', 'verified': True,
                             'evidence_url': 'https://www.fotmob.com/match/6054518'})
        b.resolve_id(self.REC, ids, resolve_module=fake)
        self.assertEqual(fake.calls, 1)
        self.assertEqual(b.proved_id(ids['k1']), '6054518')
        self.assertEqual(ids['k1']['proved_by'], 'resolve_fotmob_ids.one')

    def test_an_unproved_resolve_leaves_the_fixture_unresolved_with_its_reason(self):
        ids = {}
        fake = FakeResolver({'status': 'not_found', 'tried': ['home team fixtures: no row at 2026-12-09T18:00']})
        result = b.resolve_id(self.REC, ids, resolve_module=fake)
        self.assertEqual(ids, {})
        self.assertEqual(result['status'], 'not_found')

    def test_a_resolver_that_raises_does_not_stop_the_build(self):
        class Broken:
            def load_maps(self):
                return ({}, {}, {})

            def one(self, row, ctx):
                raise RuntimeError('team page failed')

        ids = {}
        result = b.resolve_id(self.REC, ids, resolve_module=Broken())
        self.assertEqual(ids, {})
        self.assertEqual(result['status'], 'resolver_error')
        self.assertIn('RuntimeError', result['reason'])


if __name__ == '__main__':
    unittest.main()
