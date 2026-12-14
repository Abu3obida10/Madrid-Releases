"""A Latin name is what the source printed, so it is published - in the Latin field, never in the Arabic one.

Owner 2026-12-14 (parent 09:40 Cairo): a goal that shows `Charlie Cummins` is better than a goal that shows nobody,
and a Latin name in `player_name_ar` is a lie about the script. So every entry keeps the name it has, in the field
the repo's `_ar`/`_latin` pairing gives it, with the source that printed it. Counted on the published file today:
1,174 entries - 1,156 Arabic, 17 Latin only, 1 with no name at all.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bms_latin', os.path.join(ROOT, 'scripts', 'build_match_scorers.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = load()


class ALatinNameGoesInTheLatinField(unittest.TestCase):
    def test_a_latin_name_moved_out_of_the_arabic_field_lands_in_the_latin_one(self):
        scorers = [{'player_name_ar': 'Charlie Cummins', 'minute': 19, 'side': 'home'}]
        moved = M.move_latin_names(scorers)
        self.assertEqual(moved, ['Charlie Cummins'])
        self.assertIsNone(scorers[0]['player_name_ar'])
        self.assertEqual(scorers[0]['player_name_latin'], 'Charlie Cummins')
        self.assertEqual(scorers[0]['player_name_lang'], 'latin')
        self.assertTrue(scorers[0]['player_name_latin_source'])
        self.assertEqual(scorers[0]['name_latin'], 'Charlie Cummins', 'the older spelling still reads')

    def test_an_arabic_name_is_left_alone(self):
        scorers = [{'player_name_ar': 'أكرم الهادي سليم', 'minute': 36, 'side': 'home'}]
        self.assertEqual(M.move_latin_names(scorers), [])
        self.assertEqual(scorers[0]['player_name_ar'], 'أكرم الهادي سليم')
        self.assertNotIn('player_name_latin', scorers[0])

    def test_a_row_moved_by_an_earlier_build_gets_the_field_once(self):
        doc = {'rows': [{'match_key': 'k', 'scorers': [{'name_latin': 'Taylor Perry', 'player_name_ar': None}]}]}
        self.assertEqual(M.latin_name_field(doc), 1)
        e = doc['rows'][0]['scorers'][0]
        self.assertEqual(e['player_name_latin'], 'Taylor Perry')
        self.assertEqual(e['player_name_lang'], 'latin')
        self.assertTrue(e['player_name_latin_source'])
        self.assertEqual(M.latin_name_field(doc), 0, 'a second pass changes nothing')

    def test_a_name_from_365_in_latin_is_written_to_the_latin_field_with_its_id_and_source(self):
        import json
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), 'names.json')
        json.dump({'entries': [{'match_key': 'k', 'minute': 19, 'side': 'home', 'player_365_id': 75456578,
                                'name_ar': 'Charlie Cummins', 'game_id': '4905477', 'named_from': 'game_members',
                                'name_script': 'latin', 'source_url': 'https://example.invalid/game'}]},
                  open(path, 'w', encoding='utf-8'))
        doc = {'rows': [{'match_key': 'k', 'scorers': [{'minute': 19, 'side': 'home', 'player_name_ar': None}]}]}
        out = M.apply_unnamed_goal_names(doc, path=path)
        self.assertEqual(out['filled'], 1)
        g = doc['rows'][0]['scorers'][0]
        self.assertIsNone(g['player_name_ar'])
        self.assertEqual(g['player_name_latin'], 'Charlie Cummins')
        self.assertEqual(g['player_id'], 75456578)
        self.assertEqual(g['player_365_id'], 75456578)
        self.assertIn('365scores', g['name_source'])
        self.assertTrue(g['name_source_url'])

    def test_a_name_from_365_in_arabic_is_written_to_the_arabic_field(self):
        import json
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), 'names.json')
        json.dump({'entries': [{'match_key': 'k', 'minute': 36, 'side': 'home', 'player_365_id': 90476,
                                'name_ar': 'أكرم الهادي سليم', 'named_from': 'game_members', 'name_script': 'arabic',
                                'source_url': 'https://example.invalid/game'}]}, open(path, 'w', encoding='utf-8'))
        doc = {'rows': [{'match_key': 'k', 'scorers': [{'minute': 36, 'side': 'home', 'player_name_ar': None}]}]}
        M.apply_unnamed_goal_names(doc, path=path)
        g = doc['rows'][0]['scorers'][0]
        self.assertEqual(g['player_name_ar'], 'أكرم الهادي سليم')
        self.assertEqual(g['player_name_lang'], 'arabic')
        self.assertNotIn('player_name_latin', g)

    def test_an_entry_the_map_does_not_hold_keeps_its_empty_name(self):
        import json
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), 'names.json')
        json.dump({'entries': []}, open(path, 'w', encoding='utf-8'))
        doc = {'rows': [{'match_key': 'k', 'scorers': [{'minute': 45, 'side': 'away', 'player_name_ar': None}]}]}
        out = M.apply_unnamed_goal_names(doc, path=path)
        self.assertEqual(out, {'filled': 0, 'left_null': 1})
        self.assertIsNone(doc['rows'][0]['scorers'][0]['player_name_ar'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
