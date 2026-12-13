"""A fixture whose two sheets name each other as the replacement has no sheet at all, and that is the bug.

Owner 2026-12-13 12:10: the first reconcile only looked at live files. A pair that had already been marked against
each other was invisible to it, both files were excluded by every reader, and the fixture showed no sheet. Measured
on the published tree at 2026-12-13T10:09Z: 29 fixtures in that shape, the centre fell from 379 sheets with eleven a
side to 348, and 32 played fixtures lost their sheet. The repair is one direction per fixture, decided the same way
every run: the newest attributable sheet is the keeper, the keeper's own mark is cleared when it names a dead file,
and every other sheet is marked against the keeper.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import backfill_played_lineups_365 as B  # noqa: E402


def sheet(key='2026-12-01|10:00|ys:1|ys:2', source='365scores', read_at='2026-12-13T09:00:00Z', **extra):
    doc = {'schema': 'match-lineup/1', 'match_key': key, 'lineup_type': 'standard', 'lineup_source': source,
           'read_at_utc': read_at,
           'home': {'starters': [{}] * 11}, 'away': {'starters': [{}] * 11}}
    doc.update(extra)
    return doc


def write(root, name, doc):
    os.makedirs(os.path.join(root, 'lineups'), exist_ok=True)
    path = os.path.join(root, 'lineups', name)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    return path


class ACycleIsBrokenInFavourOfTheSheetThatMayBeShown(unittest.TestCase):
    def test_the_attributable_newer_sheet_is_reinstated(self):
        with tempfile.TemporaryDirectory() as root:
            B.LINEUP_DIR = os.path.join(root, 'lineups')
            old = sheet(source='source_unknown', read_at='2026-12-06T21:22:18Z',
                        superseded_by='365scores', superseded_by_file='new_365.json')
            new = sheet(read_at='2026-12-13T09:03:32Z',
                        superseded_by='source_unknown', superseded_by_file='lineups/old.json')
            write(root, 'old.json', old)
            write(root, 'new_365.json', new)
            B.reconcile(True, '2026-12-13T12:10:00Z')
            with open(os.path.join(root, 'lineups', 'new_365.json'), encoding='utf-8') as f:
                fixed = json.load(f)
            self.assertNotIn('superseded_by', fixed)
            self.assertIn('reinstated_reason', fixed)
            with open(os.path.join(root, 'lineups', 'old.json'), encoding='utf-8') as f:
                loser = json.load(f)
            self.assertEqual(loser['superseded_by'], '365scores')
            self.assertEqual(loser['superseded_by_file'], 'new_365.json')

    def test_two_sheets_nobody_may_show_are_left_alone(self):
        with tempfile.TemporaryDirectory() as root:
            B.LINEUP_DIR = os.path.join(root, 'lineups')
            write(root, 'a.json', sheet(source='source_unknown', superseded_by='x', superseded_by_file='b.json'))
            write(root, 'b.json', sheet(source='source_unknown', read_at='2026-12-13T10:00:00Z',
                                        superseded_by='y', superseded_by_file='a.json'))
            before = {n: open(os.path.join(root, 'lineups', n), encoding='utf-8').read() for n in ('a.json', 'b.json')}
            B.reconcile(True, '2026-12-13T12:10:00Z')
            after = {n: open(os.path.join(root, 'lineups', n), encoding='utf-8').read() for n in ('a.json', 'b.json')}
            self.assertEqual(before, after)

    def test_one_direction_is_written_every_run(self):
        with tempfile.TemporaryDirectory() as root:
            B.LINEUP_DIR = os.path.join(root, 'lineups')
            write(root, 'old.json', sheet(source='source_unknown', read_at='2026-12-06T00:00:00Z'))
            write(root, 'new_365.json', sheet(read_at='2026-12-13T09:00:00Z'))
            B.reconcile(True, '2026-12-13T12:10:00Z')
            again = B.reconcile(True, '2026-12-13T12:20:00Z')
            self.assertEqual(again, [])


if __name__ == '__main__':
    unittest.main()
