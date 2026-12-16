"""Every fixture in the window gets an index entry, with the state that says what is true.

Owner 2026-12-07: 47 of the 68 matches in the next three days had no lineups_index entry, so the day shards
said not_indexed for two thirds of them. An entry is added for each fixture the app serves; an existing entry is
never overwritten, and a fixture with no published XI is indexed as not_covered rather than left out (the state was called
`unavailable` until 2026-12-09, which read as "a read failed" and was reported as five broken reads on 2026-12-08).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'index_lineups_window.py')


def run(script, *args):
    """The copy inside the temp tree, so the script's ROOT is that tree and not this repo."""
    return subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True)


class Window(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(os.path.join(self.d, 'scripts'))
        self.script = os.path.join(self.d, 'scripts', 'index_lineups_window.py')
        with open(SCRIPT, encoding='utf-8') as src, open(self.script, 'w', encoding='utf-8') as dst:
            dst.write(src.read())
        json.dump({'matches': [
            {'match_key': '2026-12-07|17:00|ys:1|ys:2'},
            {'match_key': '2026-12-07|19:00|ys:3|ys:4'},
            {'match_key': '2026-12-20|19:00|ys:5|ys:6'},
        ]}, open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 1},
                   'matches': {'2026-12-07|19:00|ys:3|ys:4': {'file': 'lineups/x.json', 'lineup_type': 'standard'}}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        json.dump({'fixtures': []}, open(os.path.join(self.d, 'expected_lineups.json'), 'w'))

    def test_a_window_fixture_with_no_entry_gets_one_and_nothing_else_changes(self):
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertEqual(idx['matches']['2026-12-07|17:00|ys:1|ys:2']['lineup_type'], 'not_covered')
        self.assertEqual(idx['matches']['2026-12-07|19:00|ys:3|ys:4']['lineup_type'], 'standard')   # untouched
        self.assertNotIn('2026-12-20|19:00|ys:5|ys:6', idx['matches'])                              # outside the window

    def test_a_fixture_with_a_predicted_xi_is_indexed_as_predicted(self):
        json.dump({'fixtures': [{'match_key': '2026-12-07|17:00|ys:1|ys:2',
                                 'home': {'starters': [{'name_ar': 'لاعب'}]}}]},
                  open(os.path.join(self.d, 'expected_lineups.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertEqual(idx['matches']['2026-12-07|17:00|ys:1|ys:2']['lineup_type'], 'predicted')

    def test_an_entry_follows_a_centre_key_that_moved(self):
        # the centre rekeyed 277 rows on 2026-12-07 and keeps the old key in legacy_keys: an entry under the old
        # key must move with the row, or the shard built from the new key loses a lineup the index already knew.
        json.dump({'matches': [{'match_key': '2026-12-07|19:00|ys:3|ys:4',
                                'legacy_keys': ['2026-12-07|19:00|old-slug|old-slug']}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 1},
                   'matches': {'2026-12-07|19:00|old-slug|old-slug':
                               {'file': 'lineups/x.json', 'lineup_type': 'standard'}}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))['matches']
        self.assertNotIn('2026-12-07|19:00|old-slug|old-slug', idx)
        self.assertEqual(idx['2026-12-07|19:00|ys:3|ys:4']['lineup_type'], 'standard')

    def test_a_published_sheet_is_not_traded_for_a_placeholder_at_the_new_key(self):
        # the old code deleted the entry that followed the moved key whenever the new key already
        # had one. A standard row pointing at a real lineup file went, a placeholder stayed, and the run counted
        # the fixture as followed. Two rows for one fixture merge by what they know now.
        json.dump({'matches': [{'match_key': '2026-12-07|19:00|ys:3|ys:4',
                                'legacy_keys': ['2026-12-07|19:00|old-slug|old-slug']}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 2},
                   'matches': {'2026-12-07|19:00|old-slug|old-slug':
                               {'file': 'lineups/x.json', 'lineup_type': 'standard', 'bytes': 10},
                               '2026-12-07|19:00|ys:3|ys:4':
                               {'file': None, 'lineup_type': 'unavailable', 'bytes': None}}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(os.path.join(self.d, 'lineups_index.json')))['matches']
        self.assertNotIn('2026-12-07|19:00|old-slug|old-slug', idx)
        e = idx['2026-12-07|19:00|ys:3|ys:4']
        self.assertEqual(e['lineup_type'], 'standard')
        self.assertEqual(e['file'], 'lineups/x.json')
        self.assertEqual(e['merged_from']['key'], '2026-12-07|19:00|old-slug|old-slug')
        self.assertIn('upgraded 1', r.stdout)
        self.assertIn('downgraded 0', r.stdout)
        self.assertIn('dropped 0', r.stdout)

    def test_two_sheets_for_one_fixture_name_the_one_that_was_replaced(self):
        # the one loss a merge can still cause: both rows point at a file. The row keeps the higher state and names
        # the file it replaced, and the counter counts it - a loss is never a silent success.
        json.dump({'matches': [{'match_key': '2026-12-07|19:00|ys:3|ys:4',
                                'legacy_keys': ['2026-12-07|19:00|old-slug|old-slug']}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 2},
                   'matches': {'2026-12-07|19:00|old-slug|old-slug':
                               {'file': 'lineups/a.json', 'lineup_type': 'standard', 'bytes': 10},
                               '2026-12-07|19:00|ys:3|ys:4':
                               {'file': 'lineups/b.json', 'lineup_type': 'standard', 'bytes': 11}}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        e = json.load(open(os.path.join(self.d, 'lineups_index.json')))['matches']['2026-12-07|19:00|ys:3|ys:4']
        self.assertEqual(e['file'], 'lineups/b.json')
        self.assertEqual(e['replaced']['file'], 'lineups/a.json')
        self.assertIn('dropped 1', r.stdout)
        self.assertIn('downgraded 0', r.stdout)

    def test_a_sheet_on_disk_the_index_does_not_point_at_upgrades_the_row(self):
        # this is the live shape. A sheet was written after the index row was built, the row kept
        # saying predicted with no file, and the shard served a prediction for a fixture whose announced XI was
        # already in lineups/. The tree answers for itself.
        os.makedirs(os.path.join(self.d, 'lineups'))
        json.dump({'match_key': '2026-12-07|17:00|ys:1|ys:2', 'lineup_type': 'standard',
                   'lineup_source': 'enetpulse', 'read_at_utc': '2026-12-07T20:26:02Z',
                   'home': {'starters': [{'name_ar': 'لاعب'}] * 11},
                   'away': {'starters': [{'name_ar': 'لاعب'}] * 11}},
                  open(os.path.join(self.d, 'lineups', '2026_12_07_1700_ys_1_ys_2.json'), 'w'))
        json.dump({'fixtures': [{'match_key': '2026-12-07|17:00|ys:1|ys:2',
                                 'home': {'starters': [{'name_ar': 'لاعب'}]}}]},
                  open(os.path.join(self.d, 'expected_lineups.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        e = json.load(open(os.path.join(self.d, 'lineups_index.json')))['matches']['2026-12-07|17:00|ys:1|ys:2']
        self.assertEqual(e['lineup_type'], 'standard')
        self.assertEqual(e['file'], 'lineups/2026_12_07_1700_ys_1_ys_2.json')
        self.assertEqual(e['source'], 'enetpulse')
        self.assertIn('the tree carried a lineup file', e['note'])
        self.assertIn('upgraded 1', r.stdout)

    def test_a_file_with_no_starters_does_not_upgrade_a_row(self):
        os.makedirs(os.path.join(self.d, 'lineups'))
        json.dump({'match_key': '2026-12-07|17:00|ys:1|ys:2', 'lineup_type': 'standard',
                   'home': {'starters': []}, 'away': {'starters': []}},
                  open(os.path.join(self.d, 'lineups', '2026_12_07_1700_ys_1_ys_2.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        e = json.load(open(os.path.join(self.d, 'lineups_index.json')))['matches']['2026-12-07|17:00|ys:1|ys:2']
        self.assertNotEqual(e['lineup_type'], 'standard')
        self.assertIn('upgraded 0', r.stdout)

    def test_the_counts_are_recomputed_from_the_rows_after_an_upgrade(self):
        # the Venezia run upgraded one row and left `lineup_standard: 286` beside 287 rows. A count
        # derived from the rows is computed from them at the end of the run, never carried and adjusted.
        os.makedirs(os.path.join(self.d, 'lineups'))
        json.dump({'match_key': '2026-12-07|17:00|ys:1|ys:2', 'lineup_type': 'standard',
                   'home': {'starters': [{'name_ar': '\u0644\u0627\u0639\u0628'}] * 11},
                   'away': {'starters': [{'name_ar': '\u0644\u0627\u0639\u0628'}] * 11}},
                  open(os.path.join(self.d, 'lineups', 'sheet.json'), 'w'))
        json.dump({'schema': 1, 'counts': {'matches': 9, 'lineup_standard': 0, 'predicted': 7},
                   'matches': {'2026-12-07|17:00|ys:1|ys:2': {'file': None, 'lineup_type': 'predicted'}}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertEqual(doc['counts']['lineup_standard'], 1)
        self.assertEqual(doc['counts']['predicted'], 0)
        self.assertEqual(doc['counts']['matches'], 2)
        self.assertIn('standard 1 | predicted 0', r.stdout)

    def test_a_file_no_row_points_at_is_not_counted(self):
        # a file nothing points at is not coverage: counting it would count the defect
        os.makedirs(os.path.join(self.d, 'lineups'))
        json.dump({'match_key': '2026-12-19|19:00|ys:9|ys:8', 'lineup_type': 'standard',
                   'home': {'starters': [{'name_ar': '\u0644\u0627\u0639\u0628'}] * 11},
                   'away': {'starters': [{'name_ar': '\u0644\u0627\u0639\u0628'}] * 11}},
                  open(os.path.join(self.d, 'lineups', 'orphan.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertEqual(doc['counts']['matches'], 2)
        self.assertEqual(doc['counts']['lineup_standard'], 1)   # ys:3|ys:4 only; the orphan is not a row

    def test_a_runs_total_is_not_a_field_in_the_file(self):
        # `indexed_from_center` described what a run added, not what the file holds - carried at 5
        # while 17 rows said they were indexed from the centre, and unrepairable because the note it would have to be
        # derived from is itself overwritten. A number that describes a run is a log line, not a field.
        json.dump({'schema': 1, 'counts': {'matches': 1, 'indexed_from_center': 5}, 'matches': {}},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        r = run(self.script, '--window', '1', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.load(open(os.path.join(self.d, 'lineups_index.json')))
        self.assertNotIn('indexed_from_center', doc['counts'])
        self.assertIn('added entries:', r.stdout)

    def test_the_counter_line_says_what_the_index_knows_after_the_merge(self):
        r = run(self.script, '--window', '1', '--today', '2026-12-07')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r'index rows \d+ \| upgraded 0 \| downgraded 0 \| dropped 0')

    def test_dry_run_writes_nothing(self):
        before = open(os.path.join(self.d, 'lineups_index.json')).read()
        r = run(self.script, '--window', '1', '--today', '2026-12-07')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(os.path.join(self.d, 'lineups_index.json')).read(), before)


class TheTwoWritersCountTheSameRows(unittest.TestCase):
    """Two scripts write this counts block. One rule, or the file says two things on the same day."""

    def test_recount_agrees_with_the_merge(self):
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import merge_lineups_export as M
        import index_lineups_window as W
        rows = {'a': {'lineup_type': 'standard', 'file': 'lineups/a.json'},
                'b': {'lineup_type': 'predicted', 'source': '365scores'},
                'c': {'lineup_type': 'standard', 'source': 'sofascore', 'error': 'x'},
                'd': {'lineup_type': None},
                'e': None}
        one = M.recount({'matches': dict(rows), 'counts': {}})
        two = W.recount({'matches': dict(rows), 'counts': {}})
        self.assertEqual(one, two)
        # a row with no `lineup_type` is a `standard` row: that is the type the index writer gives a row it creates
        # without one (index_lineups_window.py, the row it appends), so the counter and the writer agree. Rows a, c,
        # d and e are standard, b is predicted.
        self.assertEqual(two['lineup_standard'], 4)
        self.assertEqual(two['predicted'], 1)
        self.assertEqual(two['errors'], 1)
        self.assertEqual(two['matches'], 5)
        # a run's own total is not a property of the rows, so neither writer keeps it
        for f in (M.recount, W.recount):
            self.assertNotIn('indexed_from_center', f({'matches': {}, 'counts': {'indexed_from_center': 5}}))


if __name__ == '__main__':
    unittest.main()


class UpgradeFromTree(unittest.TestCase):
    """A lineup file in the tree is a row in the index, whatever day the match is on.

    Owner 2026-12-09 01:02 Cairo (parent): the per-day upgrade only walks the window, and the window runs forward
    from today, so a sheet for a match that has dropped out of it was never pointed at. The index said "no file"
    for a fixture whose lineup was sitting in lineups/.
    """

    def test_a_row_outside_the_window_takes_the_file_it_knows_nothing_about(self):
        # the real case: 2026-12-07|17:30 had a row with file: null and a sheet in lineups/, and the window runs
        # forward from today, so the row was never looked at again
        import index_lineups_window as W
        entries = {'2026-12-07|17:30|ys:7881|ys:7943': {'file': None, 'lineup_type': 'unavailable'}}
        disk = {'2026-12-07|17:30|ys:7881|ys:7943': {'file': 'lineups/a.json', 'lineup_type': 'standard',
                                                    'checked_at': '2026-12-07T18:00:00Z', 'bytes': 10}}
        self.assertEqual(W.upgrade_from_tree(entries, disk, 'now'), 1)
        self.assertEqual(entries['2026-12-07|17:30|ys:7881|ys:7943']['file'], 'lineups/a.json')

    def test_a_file_with_no_row_is_not_made_into_one(self):
        import index_lineups_window as W
        entries = {'k': {'file': 'lineups/k.json', 'lineup_type': 'standard'}}
        disk = {'orphan': {'file': 'lineups/orphan.json', 'lineup_type': 'standard'}}
        self.assertEqual(W.upgrade_from_tree(entries, disk, 'now'), 0)
        self.assertNotIn('orphan', entries)

    def test_a_row_that_knows_nothing_takes_the_file(self):
        import index_lineups_window as W
        entries = {'k': {'file': None, 'lineup_type': 'unavailable'}}
        disk = {'k': {'file': 'lineups/k.json', 'lineup_type': 'standard', 'checked_at': '2026-12-08T00:00:00Z'}}
        self.assertEqual(W.upgrade_from_tree(entries, disk, 'now'), 1)
        self.assertEqual(entries['k']['file'], 'lineups/k.json')

    def test_a_row_that_already_points_at_the_file_is_untouched(self):
        import index_lineups_window as W
        entries = {'k': {'file': 'lineups/k.json', 'lineup_type': 'standard'}}
        before = dict(entries['k'])
        disk = {'k': {'file': 'lineups/k.json', 'lineup_type': 'standard'}}
        self.assertEqual(W.upgrade_from_tree(entries, disk, 'now'), 0)
        self.assertEqual(entries['k'], before)

    def test_the_newer_read_wins_between_two_names_for_one_fixture(self):
        import index_lineups_window as W
        import os
        import tempfile
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        os.makedirs(os.path.join(root, 'lineups'))
        side = {'starters': [{'player_id': 1}]}
        for fn, stamp in (('2026_12_07_1815_ys_1_ys_2.json', '2026-12-07T18:00:00Z'),
                          ('2026_12_07_18_15_ys_1_ys_2.json', '2026-12-07T19:00:00Z')):
            json.dump({'match_key': 'k', 'read_at_utc': stamp, 'lineup_type': 'standard',
                       'home': side, 'away': side}, open(os.path.join(root, 'lineups', fn), 'w'))
        got = W.tree_files(root)
        self.assertEqual(got['k']['file'], 'lineups/2026_12_07_18_15_ys_1_ys_2.json')


class TheSlotTheCentreCarries(unittest.TestCase):
    """A row whose ids the centre carries under another slot is the same fixture at a different time.

    Owner 2026-12-09 (parent): measured on the file published at 2026-12-09T03:44Z, 17 rows served a lineup under a
    slot the centre does not have - 12 three hours later, 4 three hours earlier, one on a date the centre had moved.
    The app joins on the key, so those sheets were in the index and never on the screen. The ids are the fixture.
    """

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(os.path.join(self.d, 'scripts'))
        self.script = os.path.join(self.d, 'scripts', 'index_lineups_window.py')
        with open(SCRIPT, encoding='utf-8') as src, open(self.script, 'w', encoding='utf-8') as dst:
            dst.write(src.read())
        json.dump({'matches': [
            {'match_key': '2026-12-07|17:00|ys:1|ys:2'},
            {'match_key': '2026-12-07|19:00|ys:3|ys:4'},
            {'match_key': '2026-12-20|19:00|ys:5|ys:6'},
        ]}, open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'fixtures': []}, open(os.path.join(self.d, 'expected_lineups.json'), 'w'))

    def _index(self, entries):
        json.dump({'schema': 1, 'counts': {'matches': len(entries)}, 'matches': entries},
                  open(os.path.join(self.d, 'lineups_index.json'), 'w'))

    def _after(self, *args):
        r = run(self.script, *(args + ('--today', '2026-12-07', '--write')))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.load(open(os.path.join(self.d, 'lineups_index.json')))['matches'], r.stdout

    def test_an_entry_follows_the_centre_to_the_slot_it_carries(self):
        self._index({'2026-12-07|20:00|ys:3|ys:4': {'file': 'lineups/x.json', 'lineup_type': 'standard'}})
        idx, out = self._after('--window', '1')
        self.assertNotIn('2026-12-07|20:00|ys:3|ys:4', idx)
        self.assertEqual(idx['2026-12-07|19:00|ys:3|ys:4']['file'], 'lineups/x.json')
        self.assertIn('followed the centre to the slot it carries: 1', out)

    def test_two_slots_for_one_pair_are_left_alone_and_counted(self):
        json.dump({'matches': [{'match_key': '2026-12-20|19:00|ys:5|ys:6'},
                               {'match_key': '2026-12-21|19:00|ys:5|ys:6'}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        self._index({'2026-12-20|16:00|ys:5|ys:6': {'file': 'lineups/y.json', 'lineup_type': 'standard'}})
        idx, out = self._after('--window', '1')
        self.assertIn('2026-12-20|16:00|ys:5|ys:6', idx)
        self.assertNotIn('2026-12-20|19:00|ys:5|ys:6', idx)
        self.assertNotIn('2026-12-21|19:00|ys:5|ys:6', idx)
        self.assertIn('more than one slot: 1', out)

    def test_an_entry_the_centre_does_not_carry_is_left_where_it_is(self):
        self._index({'2026-12-07|20:00|ys:9|ys:10': {'file': 'lineups/z.json', 'lineup_type': 'standard'}})
        idx, _ = self._after('--window', '1')
        self.assertIn('2026-12-07|20:00|ys:9|ys:10', idx)

    def test_full_reaches_a_day_outside_the_window(self):
        self._index({})
        idx, _ = self._after('--full')
        self.assertEqual(idx['2026-12-20|19:00|ys:5|ys:6']['lineup_type'], 'not_covered')

    def test_full_does_not_add_a_day_behind_today(self):
        json.dump({'matches': [{'match_key': '2026-12-06|19:00|ys:7|ys:8'},
                               {'match_key': '2026-12-20|19:00|ys:5|ys:6'}]},
                  open(os.path.join(self.d, 'match_center.json'), 'w'))
        self._index({})
        idx, _ = self._after('--full')
        self.assertNotIn('2026-12-06|19:00|ys:7|ys:8', idx)
        self.assertIn('2026-12-20|19:00|ys:5|ys:6', idx)

    def test_a_stale_slot_merges_into_the_row_the_centre_carries(self):
        # the file published at 03:44Z carried both slots for 12 fixtures: the stale one, and the row the centre
        # carries. Moving the stale row into an existing row must delete the stale key, not leave the pair.
        self._index({'2026-12-07|20:00|ys:3|ys:4': {'file': 'lineups/old.json', 'lineup_type': 'standard'},
                     '2026-12-07|19:00|ys:3|ys:4': {'file': None, 'lineup_type': 'not_covered'}})
        idx, _ = self._after('--window', '1')
        self.assertNotIn('2026-12-07|20:00|ys:3|ys:4', idx)
        self.assertEqual(idx['2026-12-07|19:00|ys:3|ys:4']['file'], 'lineups/old.json')
        self.assertEqual(idx['2026-12-07|19:00|ys:3|ys:4']['lineup_type'], 'standard')


class TheWriterField(unittest.TestCase):
    """built_from_sha names the code that wrote the file, so it never counts as a content change (owner 2026-12-09)."""

    def test_it_is_stripped_from_the_comparison(self):
        import index_lineups_window as W
        self.assertEqual(W.comparable({'updated_at': 'x', 'built_from_sha': 'a' * 40, 'matches': {}}),
                         {'updated_at': 'x', 'matches': {}})

    def test_a_rerun_that_only_differs_by_the_writer_writes_nothing(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        os.makedirs(os.path.join(d, 'scripts'))
        script = os.path.join(d, 'scripts', 'index_lineups_window.py')
        with open(SCRIPT, encoding='utf-8') as src, open(script, 'w', encoding='utf-8') as dst:
            dst.write(src.read())
        json.dump({'matches': [{'match_key': '2026-12-07|19:00|ys:3|ys:4'}]},
                  open(os.path.join(d, 'match_center.json'), 'w'))
        json.dump({'fixtures': []}, open(os.path.join(d, 'expected_lineups.json'), 'w'))
        json.dump({'schema': 1, 'updated_at': '2026-12-09T00:00:00Z', 'built_from_sha': 'a' * 40,
                   'counts': {'matches': 1},
                   'matches': {'2026-12-07|19:00|ys:3|ys:4': {'file': 'lineups/x.json', 'lineup_type': 'standard'}}},
                  open(os.path.join(d, 'lineups_index.json'), 'w'))
        first = run(script, '--window', '0', '--today', '2026-12-07', '--write')   # settle the file once
        self.assertEqual(first.returncode, 0, first.stderr)
        path = os.path.join(d, 'lineups_index.json')
        settled = json.load(open(path))
        settled['built_from_sha'] = 'b' * 40                                       # a different code revision
        json.dump(settled, open(path, 'w'))
        r = run(script, '--window', '0', '--today', '2026-12-07', '--write')
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = json.load(open(path))
        self.assertEqual(idx['updated_at'], settled['updated_at'])
        self.assertIn('nothing added', r.stdout)
