"""Every published lineup shard is named by the index, and the index and the shard agree on its key.

Contract: docs/state-contract.md §13. Measured 2026-12-11 on the served tree: 392 shards on disk, 707 index entries,
**232 entries naming a file whose own `match_key` was the old slug form** while the index keyed it by the ys id form
(`2026-12-01|10:00|kashiwa-reysol|cong-an-ha-noi-fc` against `2026-12-01|10:00|ys:8699|ys:614354`), and 3 shards no
entry named at all. A shard the index does not name is a shard no screen can open.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import check_every_lineup_file_is_indexed as guard  # noqa: E402
import build_match_details as B
import check_every_lineup_file_is_indexed as G


def tree(shards, entries):
    tmp = tempfile.mkdtemp()
    os.makedirs(os.path.join(tmp, 'lineups'))
    for name, doc in shards.items():
        with open(os.path.join(tmp, 'lineups', name), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
    with open(os.path.join(tmp, 'lineups_index.json'), 'w', encoding='utf-8') as fh:
        json.dump({'matches': entries, 'counts': {}}, fh)
    return tmp


class TheNameAndTheKey(unittest.TestCase):
    def test_a_file_name_becomes_the_index_key(self):
        self.assertEqual(G.key_from_name('2026_11_29_01_30_ys_867280_ys_1427963.json'),
                         '2026-11-29|01:30|ys:867280|ys:1427963')

    def test_a_shard_carrying_the_old_key_takes_the_index_key(self):
        tmp = tree({'a_b_c_d_ys_1_ys_2.json': {'match_key': '2026-12-01|10:00|kashiwa|ha-noi'}},
                   {'2026-12-01|10:00|ys:1|ys:2': {'file': 'lineups/a_b_c_d_ys_1_ys_2.json'}})
        try:
            idx = json.load(open(os.path.join(tmp, 'lineups_index.json')))
            self.assertEqual(B.rekey_lineup_shards(tmp, idx), 1)
            doc = json.load(open(os.path.join(tmp, 'lineups', 'a_b_c_d_ys_1_ys_2.json')))
            self.assertEqual(doc['match_key'], '2026-12-01|10:00|ys:1|ys:2')
            self.assertEqual(doc['rekeyed_from'], '2026-12-01|10:00|kashiwa|ha-noi')
        finally:
            import shutil
            shutil.rmtree(tmp)

    def test_a_shard_no_entry_names_gets_an_entry(self):
        tmp = tree({'a_b_c_d_ys_9_ys_8.json': {'match_key': '2026-12-01|10:00|ys:9|ys:8', 'lineup_type': 'standard'}}, {})
        try:
            idx = json.load(open(os.path.join(tmp, 'lineups_index.json')))
            self.assertEqual(B.recover_unindexed_lineups(tmp, idx), 1)
            self.assertIn('2026-12-01|10:00|ys:9|ys:8', idx['matches'])
            self.assertIn('recovered_from', idx['matches']['2026-12-01|10:00|ys:9|ys:8'])
        finally:
            import shutil
            shutil.rmtree(tmp)

    def test_a_shard_whose_key_is_taken_is_named_as_an_orphan(self):
        tmp = tree({'x.json': {'match_key': 'k'}}, {'k': {'file': 'lineups/other.json'}})
        try:
            idx = json.load(open(os.path.join(tmp, 'lineups_index.json')))
            self.assertEqual(B.recover_unindexed_lineups(tmp, idx), 1)
            self.assertEqual(idx['orphan_shards'][0]['file'], 'lineups/x.json')
        finally:
            import shutil
            shutil.rmtree(tmp)


class TheCoverage(unittest.TestCase):
    def test_the_three_numbers_and_the_verdict(self):
        tmp = tree({'a_b_c_d_ys_1_ys_2.json': {'match_key': '2026-12-01|10:00|ys:1|ys:2'}},
                   {'2026-12-01|10:00|ys:1|ys:2': {'file': 'lineups/a_b_c_d_ys_1_ys_2.json'}})
        old = G.ROOT
        G.ROOT = tmp
        try:
            m = G.measure()
            self.assertEqual(m['lineup_coverage'], {'claimed': 1, 'verified': 1, 'not_read': 0})
            self.assertEqual(m['lineup_files_unindexed'], 0)
        finally:
            G.ROOT = old
            import shutil
            shutil.rmtree(tmp)

    def test_a_shard_with_no_entry_is_not_read(self):
        tmp = tree({'a_b_c_d_ys_1_ys_2.json': {'match_key': '2026-12-01|10:00|ys:1|ys:2'}}, {})
        old = G.ROOT
        G.ROOT = tmp
        try:
            self.assertEqual(G.measure()['lineup_coverage']['not_read'], 1)
        finally:
            G.ROOT = old
            import shutil
            shutil.rmtree(tmp)


class AnUnexplainedShardFailsTheRun(unittest.TestCase):
    """2026-12-11 (parent 18:24): the guard printed RESULT: UNINDEXED and returned 0. A guard that says failure and
    reports success is worse than no guard, because the reader trusts it."""

    def _tree(self, tmp, marked):
        os.makedirs(os.path.join(tmp, 'lineups'), exist_ok=True)
        os.makedirs(os.path.join(tmp, 'data'), exist_ok=True)
        shard = os.path.join(tmp, 'lineups', 'a.json')
        with open(shard, 'w', encoding='utf-8') as fh:
            json.dump({'match_key': '2026-12-07|18:15|ys:2529|ys:102117'}, fh)
        with open(os.path.join(tmp, 'lineups_index.json'), 'w', encoding='utf-8') as fh:
            json.dump({'matches': {}}, fh)
        with open(os.path.join(tmp, 'data', 'lineup_shards_out_of_scope.json'), 'w', encoding='utf-8') as fh:
            json.dump({'shards': ([{'file': 'lineups/a.json', 'reason': 'out_of_scope_34'}] if marked else [])}, fh)

    def test_a_shard_with_no_index_entry_and_no_reason_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, marked=False)
            old = guard.ROOT
            guard.ROOT = tmp
            try:
                self.assertEqual(1, guard.main([]))
            finally:
                guard.ROOT = old

    def test_a_shard_with_a_written_reason_is_skipped_and_the_run_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, marked=True)
            old = guard.ROOT
            guard.ROOT = tmp
            try:
                self.assertEqual(0, guard.main([]))
                self.assertEqual(guard.measure()['skipped_out_of_scope'], 1)
            finally:
                guard.ROOT = old


if __name__ == '__main__':
    unittest.main()
