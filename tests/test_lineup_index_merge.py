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


if __name__ == '__main__':
    unittest.main()
