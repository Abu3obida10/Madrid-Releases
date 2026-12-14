"""A confirmed sheet becomes a lineup file; a prediction never does.

Owner 2026-12-08 (parent): no lineup file was written for 2026-12-08 while expected_lineups.json carried
fixtures with both sides confirmed, eleven starters each. The announced sheet reached that file and stopped
there, because the two writers of lineups/ needed a FotMob match id or a hand-committed export and neither
carried today's elevens. These tests hold the rule that fixes it: both sides confirmed, eleven each, written
once, never over another source's sheet, and never for a prediction.
"""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'write_confirmed_lineups.py')
KEY = '2026-12-08|12:15|ys:150413|ys:1017726'


def load():
    spec = importlib.util.spec_from_file_location('write_confirmed_lineups', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def starters(n, prefix='لاعب'):
    return [{'player_id': 1000 + i, 'shirt_number': i + 1, 'name_ar': '%s %d' % (prefix, i),
             'x': 10 * i, 'y': 5 * i, 'position': 'MF'} for i in range(n)]


def side(status='confirmed', n=11, source='365scores', formation='4-2-3-1'):
    return {'team_id': 7, 'status': status, 'starters': starters(n), 'bench': starters(3, 'بديل'),
            'formation': formation, 'source': source, 'source_url': 'https://www.365scores.com/x'}


def fixture(home=None, away=None, checked_at='2026-12-08T12:29:09.005491+00:00'):
    return {'match_key': KEY, 'home': home if home is not None else side(),
            'away': away if away is not None else side(), 'checked_at': checked_at}


class TheRule(unittest.TestCase):
    def test_a_confirmed_pair_becomes_a_sheet(self):
        mod = load()
        doc = mod.sheet_for(fixture())
        self.assertIsNotNone(doc)
        self.assertEqual('standard', doc['lineup_type'])
        self.assertEqual('365scores', doc['lineup_source'])
        self.assertEqual(11, len(doc['home']['starters']))
        self.assertEqual(11, len(doc['away']['starters']))
        # the time of the read that saw the eleven, not the time this file was written
        self.assertEqual('2026-12-08T12:29:09.005491+00:00', doc['read_at_utc'])
        self.assertEqual({'x': 0, 'y': 0}, {k: doc['home']['starters'][0][k] for k in ('x', 'y')})

    def test_a_prediction_is_not_a_sheet(self):
        mod = load()
        self.assertIsNone(mod.sheet_for(fixture(home=side(status='predicted'))))
        self.assertIsNone(mod.sheet_for(fixture(away=side(status='predicted'))))

    def test_a_side_with_ten_starters_is_not_a_sheet(self):
        mod = load()
        self.assertIsNone(mod.sheet_for(fixture(home=side(n=10))))

    def test_a_missing_side_is_not_a_sheet(self):
        mod = load()
        self.assertIsNone(mod.sheet_for({'match_key': KEY, 'home': side(), 'away': {}}))
        self.assertIsNone(mod.sheet_for({'match_key': KEY, 'home': {}, 'away': side()}))
        self.assertIsNone(mod.sheet_for({'match_key': KEY, 'home': side()}))


class TheWrite(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = {'fixtures': [fixture()]}

    def test_the_file_is_named_after_the_key_and_written_once(self):
        rows = self.mod.plan(self.data, self.tmp, {})
        self.assertEqual(['new'], [r['state'] for r in rows])
        self.assertEqual('2026_12_08_12_15_ys_150413_ys_1017726.json', os.path.basename(rows[0]['path']))

        with open(rows[0]['path'], 'w', encoding='utf-8') as fh:
            fh.write(self.mod.blob(rows[0]['doc']))
        again = self.mod.plan(self.data, self.tmp, {})
        self.assertEqual(['current'], [r['state'] for r in again], 'a rerun must not rewrite the same file')

    def test_another_sources_sheet_is_not_overwritten(self):
        other = {'schema': 'match-lineup/1', 'match_key': KEY, 'lineup_type': 'standard',
                 'lineup_source': 'fotmob', 'venue': 'A stadium', 'referee': 'A referee',
                 'read_at_utc': '2026-12-08T10:00:00Z',
                 'home': {'starters': starters(11)}, 'away': {'starters': starters(11)}}
        path = os.path.join(self.tmp, '2026_12_08_12_15_ys_150413_ys_1017726.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(other, fh)

        rows = self.mod.plan(self.data, self.tmp, {})
        self.assertEqual(['kept_from_another_source'], [r['state'] for r in rows])
        with open(path, encoding='utf-8') as fh:
            self.assertEqual('fotmob', json.load(fh)['lineup_source'], 'the venue and referee were thrown away')

    def test_an_empty_file_of_ours_is_filled(self):
        path = os.path.join(self.tmp, '2026_12_08_12_15_ys_150413_ys_1017726.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'match_key': KEY, 'lineup_source': '365scores', 'home': None, 'away': None}, fh)
        rows = self.mod.plan(self.data, self.tmp, {})
        self.assertEqual(['rewritten'], [r['state'] for r in rows])

    def test_the_name_the_tree_already_has_wins(self):
        rows = self.mod.plan(self.data, self.tmp, {KEY: '2026_12_08_12_15_ys_150413_ys_1017726'})
        self.assertTrue(rows[0]['path'].endswith('2026_12_08_12_15_ys_150413_ys_1017726.json'))


class TheRowTravelsWithThePlayer(unittest.TestCase):
    def test_a_player_keeps_the_row_the_dataset_computed(self):
        # the dataset computes row_index and row_label_ar for every player; this writer's field list was the
        # one place they stopped, so the served sheet carried the eleven with no row at all.
        mod = load()
        p = mod.player({'player_id': 'ss:1', 'name_ar': 'أ', 'row_index': 3, 'row_label_ar': 'الصف الثالث'})
        self.assertEqual((p.get('row_index'), p.get('row_label_ar')), (3, 'الصف الثالث'))

    def test_a_player_with_no_row_keeps_the_key_and_carries_null(self):
        mod = load()
        p = mod.player({'player_id': 'ss:2', 'name_ar': 'ب'})
        self.assertIn('row_index', p)
        self.assertIsNone(p['row_index'])


if __name__ == '__main__':
    unittest.main()
