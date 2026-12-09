"""A shared index, several writers, and one rule: the fields you authored, onto the document that is on disk now.

Owner 2026-12-09 (parent): at 03:17Z the lineups lane typed six fixtures `not_covered` and recorded
`post_whistle_checks` on ten entries. Seventy-four seconds later the match-details cycle wrote back the copy it had
read before that, so the state word went back to `unavailable` and the record of the read was gone. These tests hold
the merge to the three things that has to be true: a key this run never touched keeps what the file says, a key it
did touch keeps every field it did not author, and a field it authored does reach the file.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import lineup_index_merge as lim  # noqa: E402

K = '2026-12-08|11:00|ys:101646|ys:1034621'
K2 = '2026-12-09|19:00|ys:8370|ys:8315'
WRITER = os.path.join(ROOT, 'scripts', 'build_match_details.py')
STATS_WRITER = os.path.join(ROOT, 'scripts', 'build_match_stats.py')


def check(at_h=6):
    return [{'at_h': at_h, 'at': '2026-12-09T03:17:02Z', 'outcome': 'not_covered'}]


class Merge(unittest.TestCase):
    def test_an_entry_another_lane_wrote_during_the_run_is_not_cancelled(self):
        # the file, at the write site, already carries the newer write; this run never touched this key
        disk = {K: {'lineup_type': 'not_covered', 'checked_at': '2026-12-09T03:17:02Z',
                    'post_whistle_checks': check(), 'note': 'no source fixture for this match'}}
        merged = lim.merge_entries(disk, {}, {})
        self.assertEqual(merged[K]['lineup_type'], 'not_covered')
        self.assertEqual(merged[K]['post_whistle_checks'], check())
        self.assertNotIn('unavailable', merged[K]['lineup_type'])

    def test_post_whistle_checks_survive_a_details_cycle(self):
        disk = {K2: {'lineup_type': 'predicted', 'checked_at': '2026-12-08T05:51:24Z',
                     'post_whistle_checks': check(24), 'source_by_side': {'home': '365scores', 'away': '365scores'}}}
        updates = {K2: {'file': 'lineups/x.json', 'lineup_type': 'standard', 'checked_at': '2026-12-09T04:00:00Z'}}
        merged = lim.merge_entries(disk, updates, {})
        self.assertEqual(merged[K2]['lineup_type'], 'standard')
        self.assertEqual(merged[K2]['post_whistle_checks'], check(24))
        self.assertEqual(merged[K2]['file'], 'lineups/x.json')

    def test_a_change_this_run_authored_reaches_the_file(self):
        disk = {K2: {'lineup_type': 'predicted', 'note': 'a predicted XI'}}
        merged = lim.merge_entries(disk, {K2: {'lineup_type': 'none', 'note': 'the source carries no XI'}}, {})
        self.assertEqual(merged[K2]['lineup_type'], 'none')
        self.assertEqual(merged[K2]['note'], 'the source carries no XI')

    def test_a_field_removed_on_purpose_is_removed(self):
        disk = {K2: {'lineup_type': 'predicted', 'source_by_side': {'home': '365scores'}, 'rows': {'home': 1}}}
        updates = {K2: {'lineup_type': 'standard', 'source': '365scores'}}
        merged = lim.merge_entries(disk, updates, {K2: ['source_by_side', 'rows']})
        self.assertEqual(merged[K2]['lineup_type'], 'standard')
        self.assertNotIn('source_by_side', merged[K2])
        self.assertNotIn('rows', merged[K2])

    def test_an_entry_only_in_the_file_is_returned_unchanged(self):
        disk = {'other': {'lineup_type': 'standard', 'file': 'lineups/y.json'}}
        merged = lim.merge_entries(disk, {K: {'lineup_type': 'none'}}, {})
        self.assertEqual(merged['other'], disk['other'])
        self.assertEqual(merged[K]['lineup_type'], 'none')

    def test_a_key_the_file_does_not_have_is_added_from_this_run(self):
        merged = lim.merge_entries({}, {K: {'lineup_type': 'standard'}}, {})
        self.assertEqual(merged[K], {'lineup_type': 'standard'})

    def test_the_inputs_are_not_mutated(self):
        disk = {K2: {'lineup_type': 'predicted', 'post_whistle_checks': check()}}
        updates = {K2: {'lineup_type': 'standard'}}
        before_disk = {k: dict(v) for k, v in disk.items()}
        before_updates = {k: dict(v) for k, v in updates.items()}
        lim.merge_entries(disk, updates, {})
        self.assertEqual(disk, before_disk)
        self.assertEqual(updates, before_updates)

    def test_changed_names_only_the_keys_that_moved(self):
        disk = {K2: {'lineup_type': 'predicted'}}
        merged = lim.merge_entries(disk, {K2: {'lineup_type': 'standard'}, K: {'lineup_type': 'none'}}, {})
        self.assertEqual(lim.changed(disk, merged), [K, K2])


class TheWriterCallsIt(unittest.TestCase):
    """The merge is only worth anything if the lane that clobbered the file calls it: a rule tested in a module the
    caller never invokes is the defect this whole change is about."""

    def source(self):
        with open(WRITER, encoding='utf-8') as fh:
            return fh.read()

    def test_the_details_writer_imports_the_merge(self):
        src = self.source()
        self.assertIn('import lineup_index_merge', src)

    def test_the_details_writer_merges_onto_the_disk_before_writing_the_index(self):
        src = self.source()
        call = src.find('lineup_index_merge.merge_entries(')
        write = src.find('write_if_changed(os.path.join(ROOT, INDEX)')
        self.assertGreater(call, 0, 'the details writer does not call the merge')
        self.assertGreater(write, call, 'the merge must happen before the index is written')

    def test_the_details_writer_records_what_it_authored_for_each_key(self):
        src = self.source()
        self.assertIn('updates[k], pops[k] = authored, dropped', src)
        self.assertIn("idx['matches'][k] = merged", src)


class Rows(unittest.TestCase):
    """match_stats.json carries its rows as a list, and the same rule has to hold there."""

    def row(self, key='k1', **kw):
        r = {'match_key': key, 'state': 'no_stats_on_page', 'stats': None}
        r.update(kw)
        return r

    def test_a_row_another_lane_wrote_during_the_run_is_not_cancelled(self):
        # this run read 'not_started' and never touched the row; the file now says no_stats_on_page with a record
        disk = [self.row(state='no_stats_on_page', state_was='not_started', state_since_utc='2026-12-09T05:00:00Z')]
        base = [self.row(state='not_started')]
        merged = lim.merge_rows(disk, base, [self.row(state='not_started')])
        self.assertEqual(merged[0]['state'], 'no_stats_on_page')
        self.assertEqual(merged[0]['state_was'], 'not_started')

    def test_state_was_from_another_lane_survives_a_cycle_that_only_moved_the_score(self):
        disk = [self.row(stats={'goals': 2}, state_was='fotmob_unreadable')]
        base = [self.row(stats={'goals': 1})]
        merged = lim.merge_rows(disk, base, [self.row(stats={'goals': 2})])
        self.assertEqual(merged[0]['stats'], {'goals': 2})
        self.assertEqual(merged[0]['state_was'], 'fotmob_unreadable')

    def test_a_field_this_run_changed_reaches_the_file(self):
        disk = [self.row(state='not_started')]
        base = [self.row(state='not_started')]
        merged = lim.merge_rows(disk, base, [self.row(state='finished', stats={'goals': 3})])
        self.assertEqual(merged[0]['state'], 'finished')
        self.assertEqual(merged[0]['stats'], {'goals': 3})

    def test_a_field_this_run_removed_is_removed(self):
        disk = [self.row(state='no_stats_on_page', retry_after_utc='2026-12-09T09:00:00Z')]
        base = [self.row(state='no_stats_on_page', retry_after_utc='2026-12-09T09:00:00Z')]
        merged = lim.merge_rows(disk, base, [self.row(state='finished')])
        self.assertNotIn('retry_after_utc', merged[0])

    def test_a_row_this_run_withdrew_leaves_the_list(self):
        disk = [self.row('k1'), self.row('k2')]
        base = [self.row('k1'), self.row('k2')]
        merged = lim.merge_rows(disk, base, [self.row('k1')])
        self.assertEqual([r['match_key'] for r in merged], ['k1'])

    def test_a_row_another_lane_added_stays_in_the_list(self):
        disk = [self.row('k1'), self.row('k9', state='not_started')]
        base = [self.row('k1')]
        merged = lim.merge_rows(disk, base, [self.row('k1')])
        self.assertEqual([r['match_key'] for r in merged], ['k1', 'k9'])

    def test_a_row_this_run_added_is_appended(self):
        merged = lim.merge_rows([], [], [self.row('k3')])
        self.assertEqual([r['match_key'] for r in merged], ['k3'])


class TheStatsWriterCallsIt(unittest.TestCase):
    def source(self):
        with open(STATS_WRITER, encoding='utf-8') as fh:
            return fh.read()

    def test_the_stats_writer_imports_the_merge(self):
        self.assertIn('import lineup_index_merge', self.source())

    def test_the_stats_writer_merges_onto_the_disk_before_saving(self):
        src = self.source()
        call = src.find('lineup_index_merge.merge_rows(')
        # 2026-12-09: the call gained a `content=` narrowing (last_read_at is not a content change), so the marker
        # is the call's head rather than its exact spelling. The assertion is unchanged in what it protects.
        save = src.find('save_feed(out_path, doc')
        self.assertGreater(call, 0, 'the stats writer does not call the row merge')
        self.assertGreater(save, call, 'the merge must happen before the file is saved')


if __name__ == '__main__':
    unittest.main()
