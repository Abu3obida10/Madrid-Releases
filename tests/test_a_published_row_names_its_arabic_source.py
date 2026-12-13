"""Every player row that prints an Arabic name says where the spelling came from, or stops printing it.

Owner 2026-12-13 (parent 11:24): ten refresh-lineups runs refused to push because 436 rows printed an Arabic name
and said `name_ar_source: missing`. The row is the evidence: the map records the source of every spelling it holds,
so a row the map can name carries that source; a row it cannot name keeps the spelling on the row as
`name_ar_unattributed` and prints the Latin name it can account for.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import label_arabic_name_sources as L  # noqa: E402
import player_names_rule as names_guard  # noqa: E402

ALLOWED = {'365scores', 'curated', 'latin'}


def row(latin, ar, source):
    return {'name_latin': latin, 'name_ar': ar, 'name_ar_source': source}


class ARowThatPrintsArabicNamesItsSource(unittest.TestCase):
    def test_a_spelling_the_map_holds_takes_the_maps_source(self):
        rec, _how = names_guard.load().resolve('Mostafa Shobeir')
        self.assertTrue(rec, 'the map must hold this name for the test to mean anything')
        r = row('Mostafa Shobeir', rec['ar'], 'missing')
        how, changed = L.label(r)
        self.assertEqual(how, 'relabelled')
        self.assertTrue(changed)
        self.assertIn(r['name_ar_source'], ALLOWED)
        self.assertEqual(r['name_ar'], rec['ar'])

    def test_a_spelling_the_map_does_not_hold_stops_being_printed(self):
        r = row('Nobody Atall', 'اسم مخترع', 'missing')
        how, changed = L.label(r)
        self.assertEqual(how, 'moved')
        self.assertTrue(changed)
        self.assertIsNone(r['name_ar'])
        self.assertEqual(r['name_ar_unattributed'], 'اسم مخترع')
        self.assertEqual(r['name_ar_source'], 'latin')

    def test_a_row_the_map_spells_differently_is_not_rewritten(self):
        rec, _how = names_guard.load().resolve('Mostafa Shobeir')
        self.assertTrue(rec)
        r = row('Mostafa Shobeir', 'اسم تاني', 'missing')
        how, _changed = L.label(r)
        self.assertEqual(how, 'moved')
        self.assertIsNone(r['name_ar'])

    def test_a_row_already_labelled_is_left_alone(self):
        r = row('Mostafa Shobeir', 'مصطفى شوبير', '365scores')
        how, changed = L.label(r)
        self.assertEqual((how, changed), ('allowed', False))

    def test_a_row_with_no_arabic_name_prints_latin_and_says_so(self):
        # 2026-12-13 (parent): run 49137396153 published 59 Latin-only rows still labelled `missing`, and this
        # pass left every one of them alone because both arms of the no-Arabic branch returned 'unchanged'.
        r = {'name_latin': 'Rodri', 'name_ar': None, 'name_ar_source': 'missing'}
        how, changed = L.label(r)
        self.assertEqual((how, changed), ('relabelled', True))
        self.assertEqual(r['name_ar_source'], 'latin')
        self.assertIsNone(r['name_ar'])

    def test_a_row_with_neither_name_keeps_its_label(self):
        r = {'name_latin': None, 'name_ar': None, 'name_ar_source': 'missing'}
        self.assertEqual(L.label(r), ('unchanged', False))
        self.assertEqual(r['name_ar_source'], 'missing')

    def test_the_pass_is_idempotent(self):
        r = row('Nobody Atall', 'اسم مخترع', 'missing')
        L.label(r)
        how, changed = L.label(r)
        self.assertFalse(changed)


class ThePassRunsOverTheDocument(unittest.TestCase):
    def test_every_row_in_the_file_is_accounted_for(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'expected_lineups.json')
            rec, _how = names_guard.load().resolve('Mostafa Shobeir')
            doc = {'fixtures': [{'match_key': 'k',
                                 'home': {'starters': [row('Mostafa Shobeir', rec['ar'], 'missing')],
                                          'bench': [row('Nobody Atall', 'اسم', 'missing')]},
                                 'away': {}}]}
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f)
            L.main(['--write', '--file', path])
            with open(path, encoding='utf-8') as f:
                out = json.load(f)
            labels = out['name_ar_source_labels']
            self.assertEqual(labels['rows'], 2)
            self.assertEqual(labels['relabelled_from_the_map'], 1)
            self.assertEqual(labels['moved_to_unattributed'], 1)
            for p in out['fixtures'][0]['home']['starters'] + out['fixtures'][0]['home']['bench']:
                self.assertIn(p['name_ar_source'], ALLOWED)


if __name__ == '__main__':
    unittest.main()
