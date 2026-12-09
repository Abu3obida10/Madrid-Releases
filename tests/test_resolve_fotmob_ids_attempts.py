"""The attempt log: a fixture the source already answered "no page" for is not asked again inside the week, the
record of a fixture that left the centre is dropped, and a row still in the centre never loses its history."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import resolve_fotmob_ids as r  # noqa: E402

NOW = '2026-12-09T06:00:00Z'


def row(key, kick='2026-12-12T18:00:00Z'):
    return {'match_key': key, 'kickoff_utc': kick, 'followed': True}


def rec(status, at, kick='2026-12-12T18:00:00Z'):
    return {'status': status, 'attempted_at_utc': at, 'kickoff_utc': kick}


class TheSkip(unittest.TestCase):
    def test_a_not_found_from_three_days_ago_is_not_read_again(self):
        kept, skipped = r.skip_attempted([row('a')], {'a': rec('not_found', '2026-12-06T06:00:00Z')}, NOW)
        self.assertEqual([x['match_key'] for x in kept], [])
        self.assertEqual([x['match_key'] for x in skipped], ['a'])

    def test_a_not_found_older_than_the_week_is_read_again(self):
        kept, _ = r.skip_attempted([row('a')], {'a': rec('not_found', '2026-11-30T06:00:00Z')}, NOW)
        self.assertEqual([x['match_key'] for x in kept], ['a'])

    def test_a_found_or_unverified_row_is_never_skipped(self):
        prev = {'a': rec('found', '2026-12-09T05:00:00Z'), 'b': rec('unverified', '2026-12-09T05:00:00Z')}
        kept, skipped = r.skip_attempted([row('a'), row('b')], prev, NOW)
        self.assertEqual(len(kept), 2)
        self.assertEqual(skipped, [])

    def test_no_team_ids_is_never_skipped(self):
        kept, _ = r.skip_attempted([row('a')], {'a': rec('no_team_ids', '2026-12-09T05:00:00Z')}, NOW)
        self.assertEqual([x['match_key'] for x in kept], ['a'])

    def test_a_record_whose_kickoff_moved_skips_nothing(self):
        prev = {'a': rec('not_found', '2026-12-09T05:00:00Z', kick='2026-12-11T18:00:00Z')}
        kept, _ = r.skip_attempted([row('a', '2026-12-12T18:00:00Z')], prev, NOW)
        self.assertEqual([x['match_key'] for x in kept], ['a'])

    def test_a_record_with_no_attempt_time_is_dated_by_the_files_own_stamp(self):
        prev = {'a': {'status': 'not_found', 'kickoff_utc': '2026-12-12T18:00:00Z'}}
        kept, skipped = r.skip_attempted([row('a')], prev, NOW, fallback_iso='2026-12-06T21:32:17Z')
        self.assertEqual((len(kept), len(skipped)), (0, 1))
        kept2, _ = r.skip_attempted([row('a')], prev, NOW, fallback_iso='2026-11-01T00:00:00Z')
        self.assertEqual(len(kept2), 1)

    def test_a_record_with_no_time_and_no_stamp_is_read_again(self):
        kept, _ = r.skip_attempted([row('a')], {'a': {'status': 'not_found'}}, NOW)
        self.assertEqual(len(kept), 1)


class ThePrune(unittest.TestCase):
    def test_a_record_for_a_fixture_the_centre_dropped_is_removed(self):
        prev = {'a': rec('not_found', NOW), 'gone': rec('found', NOW)}
        out = r.prune_prev(prev, {'a'})
        self.assertEqual(sorted(out), ['a'])

    def test_a_record_for_a_fixture_still_in_the_centre_is_kept_whatever_its_status(self):
        prev = {'a': rec('not_found', NOW), 'b': rec('no_team_ids', NOW), 'c': rec('found', NOW)}
        out = r.prune_prev(prev, {'a', 'b', 'c'})
        self.assertEqual(sorted(out), ['a', 'b', 'c'])

    def test_pruning_then_skipping_never_loses_a_row_still_in_the_centre(self):
        prev = {'a': rec('not_found', '2026-12-09T05:00:00Z')}
        pruned = r.prune_prev(prev, {'a'})
        kept, skipped = r.skip_attempted([row('a')], pruned, NOW)
        self.assertEqual((len(kept), len(skipped)), (0, 1))


if __name__ == '__main__':
    unittest.main()
