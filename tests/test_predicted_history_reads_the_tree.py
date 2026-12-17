"""The predicted-XI history comes from lineups/ itself, and the manifest is what keeps that cheap.

Owner 2026-12-13 (parent 11:20): the history was read from lineups_index.json, which is centre-scoped - a sheet for
a fixture the centre has dropped was never in the pool even though it was on disk. Reading 734 shards every cycle
is the cost of doing it from the tree, so the manifest records each file's facts and is re-read only for a file
whose size or mtime moved.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_predicted_lineups_history as B  # noqa: E402


def shard(team_home=1, team_away=2, source='365scores', key='2026-12-01|15:00|ys:1|ys:2', **extra):
    doc = {'schema': 'match-lineup/1', 'match_key': key, 'lineup_type': 'standard', 'lineup_source': source,
           'read_at_utc': '2026-12-01T20:00:00Z',
           'home': {'team_id': team_home, 'formation': '4-4-2',
                    'starters': [{'player_id': i, 'position': 'MF'} for i in range(11)]},
           'away': {'team_id': team_away, 'formation': '4-4-2',
                    'starters': [{'player_id': 100 + i, 'position': 'MF'} for i in range(11)]}}
    doc.update(extra)
    return doc


def write(root, name, doc):
    os.makedirs(os.path.join(root, 'lineups'), exist_ok=True)
    path = os.path.join(root, 'lineups', name)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    return path


class TheTreeIsTheSource(unittest.TestCase):
    def test_a_shard_the_index_does_not_name_is_in_the_history(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, 'a.json', shard())
            rows, where = B.history_files(root)
            self.assertEqual(len(rows), 1)
            self.assertEqual(where, 'lineups/ directory listing')

    def test_the_manifest_is_used_when_it_is_there(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, 'a.json', shard())
            manifest, path = B.refresh_manifest(root)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(manifest, f)
            rows, where = B.history_files(root)
            self.assertEqual(where, 'data/lineups_files_manifest.json')
            self.assertEqual(rows[0]['file'], 'lineups/a.json')


class TheManifestOnlyRereadsWhatMoved(unittest.TestCase):
    def test_an_unchanged_file_is_reused(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, 'a.json', shard())
            first, path = B.refresh_manifest(root)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(first, f)
            second, _ = B.refresh_manifest(root)
            self.assertEqual(second['counts']['reread'], 0)
            self.assertEqual(second['counts']['reused'], 1)

    def test_a_changed_file_is_read_again(self):
        with tempfile.TemporaryDirectory() as root:
            path = write(root, 'a.json', shard())
            first, mpath = B.refresh_manifest(root)
            with open(mpath, 'w', encoding='utf-8') as f:
                json.dump(first, f)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(shard(source='espn'), f, indent=2)
            second, _ = B.refresh_manifest(root)
            self.assertEqual(second['counts']['reread'], 1)
            self.assertEqual(second['files'][0]['lineup_source'], 'espn')


class ASupersededSheetIsNotHistory(unittest.TestCase):
    def test_a_superseded_shard_is_skipped(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, 'a.json', shard(superseded_by='365scores'))
            _where, hist, skipped, _pm = B.collect_history(root, keep_teams={1, 2})
            self.assertEqual(sum(len(v) for k, v in hist.items() if k != '__source__'), 0)
            self.assertEqual(skipped['superseded_or_withdrawn'], 1)

    def test_a_side_whose_id_the_centre_does_not_hold_is_skipped(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, 'a.json', shard(team_home=99, team_away=98))
            _where, hist, skipped, _pm = B.collect_history(root, keep_teams={1, 2})
            self.assertEqual(skipped['team_id_not_in_the_centre'], 2)
            self.assertEqual(sum(len(v) for k, v in hist.items() if k != '__source__'), 0)


if __name__ == '__main__':
    unittest.main()


class TheRecordCarriesTheShardsOwnSource(unittest.TestCase):
    """The history record says which source wrote the sheet, so the side built from it is converted by its contract.

    Owner 2026-12-17 (parent 22:41 Cairo): a coordinate is only a place when the contract that produced it is proven.
    The record therefore carries `lineup_source`, and the conversion reads it.

    Measured on run 2615 of 2026-12-17 (50030655509): the record was built with `doc.get('lineup_source')` in a
    function whose shard is named `shard`, so every run died with `NameError: name 'doc' is not defined` at
    build_predicted_lineups_history.py:316 and the lane never reached its push. No test called this function, so the
    suite was green on a module that could not run.
    """

    def test_the_record_carries_the_source_the_shard_names(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, 'a.json', shard(source='365scores'))
            _where, hist, _skipped, _pm = B.collect_history(root, keep_teams={1, 2})
            sources = {rec['lineup_source'] for recs in hist.values() for rec in recs}
            self.assertEqual({'365scores'}, sources)

    def test_a_shard_with_no_source_carries_none_and_keeps_its_name(self):
        with tempfile.TemporaryDirectory() as root:
            doc = shard()
            doc.pop('lineup_source')
            write(root, 'a.json', doc)
            _where, hist, _skipped, _pm = B.collect_history(root, keep_teams={1, 2})
            self.assertEqual({None}, {rec['lineup_source'] for recs in hist.values() for rec in recs})
