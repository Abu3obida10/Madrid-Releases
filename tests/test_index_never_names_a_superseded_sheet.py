"""The index may not name a file that is the record of a replacement.

Owner 2026-12-13 (parent 11:10): 62 index rows named a shard whose `superseded_by` was set, while the live sheet for
the same fixture sat in the tree. The upgrade in index_lineups_window only fired on a higher rank, and `standard
with a file` does not rank above `standard with a file`, so the rule is a dead file rather than a rank. A key whose
entry names a dead file and that has no live sheet loses its row; the shard itself stays on disk.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import index_lineups_window as W  # noqa: E402


def write(root, name, doc):
    path = os.path.join(root, 'lineups', name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    return path


def sheet(key, source='365scores', read_at='2026-12-13T09:00:00Z', **extra):
    doc = {'match_key': key, 'lineup_type': 'standard', 'lineup_source': source, 'read_at_utc': read_at,
           'home': {'starters': [{}] * 11}, 'away': {'starters': [{}] * 11}}
    doc.update(extra)
    return doc


class TheTreeOffersOnlySheetsThatMayBeShown(unittest.TestCase):
    def test_a_superseded_file_is_not_a_candidate(self):
        with tempfile.TemporaryDirectory() as root:
            key = '2026-12-01|15:00|ys:1|ys:2'
            write(root, 'a.json', sheet(key, source='source_unknown', superseded_by='365scores'))
            write(root, 'b_365.json', sheet(key, read_at='2026-12-13T10:00:00Z'))
            files = W.tree_files(root)
            self.assertEqual(files[key]['file'], 'lineups/b_365.json')

    def test_a_withdrawn_file_is_not_a_candidate(self):
        with tempfile.TemporaryDirectory() as root:
            key = '2026-12-01|15:00|ys:1|ys:2'
            write(root, 'a.json', sheet(key, withdrawn={'why': 'banned source'}))
            self.assertEqual(W.tree_files(root), {})


class ARowNeverNamesADeadFile(unittest.TestCase):
    def test_a_row_naming_a_superseded_file_moves_to_the_live_sheet(self):
        with tempfile.TemporaryDirectory() as root:
            key = '2026-12-01|15:00|ys:1|ys:2'
            write(root, 'a.json', sheet(key, source='source_unknown', superseded_by='365scores',
                                       superseded_by_file='b_365.json'))
            write(root, 'b_365.json', sheet(key, read_at='2026-12-13T10:00:00Z'))
            entries = {key: {'file': 'lineups/a.json', 'lineup_type': 'standard', 'checked_at': '2026-12-01T00:00:00Z'}}
            on_disk = W.tree_files(root)
            W.ROOT = root
            W.upgrade_from_tree(entries, on_disk, '2026-12-13T11:00:00Z')
            self.assertEqual(entries[key]['file'], 'lineups/b_365.json')

    def test_a_missing_file_is_not_dead_here(self):
        # Owner 2026-12-13 12:16: a file that is absent is `prune_lineups_index.py`'s case, not this rule's. When
        # this returned True for a missing file, six tests in tests/test_index_lineups_window.py lost their rows:
        # their fixtures name a `lineups/x.json` that is never created. Two rules deciding one fixture is how a run
        # deletes what the other just wrote.
        with tempfile.TemporaryDirectory() as root:
            W.ROOT = root
            self.assertFalse(W.sheet_is_dead('lineups/not-there.json'))


if __name__ == '__main__':
    unittest.main()
