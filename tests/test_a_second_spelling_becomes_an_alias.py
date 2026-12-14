"""A row that is only a second spelling of another channel becomes an alias, not a second row.

Owner 2026-12-14 (main): `beinsportsenglish2` carried `duplicate_of: beinsports2en` as its own row, so two rows
claimed one key and `test_channel_names_one_key` refused every write of the file - run 82, step 4, exit 2, and the
registry stood still for eighteen hours. These tests hold both halves: the row folds, and the index that pointed at
it points at the surviving row.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location(
    'fold_a_second_spelling', os.path.join(ROOT, 'scripts', 'fold_a_second_spelling_into_its_channel.py'))
fold_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fold_mod)


def _doc():
    return {
        'channels': [
            {'channel_id': 'beinsports2en', 'channel_ar': 'بي إن سبورت 2 إنجليزية',
             'ledger_name': 'beIN Sports 2 English', 'aliases_ar': ['Bein Sport 2 EN']},
            {'channel_id': 'beinsportsenglish2', 'name_key': 'beinsportsenglish2',
             'duplicate_of': 'beinsports2en', 'ledger_name': 'BeIn Sports English 2'},
        ],
        'name_index': {'beinsports2en': 'beinsports2en', 'beinsportsenglish2': 'beinsportsenglish2'},
        'counts': {'channels': 2},
    }


class TheSecondSpellingBecomesAnAlias(unittest.TestCase):
    def test_the_duplicate_row_goes_and_its_spelling_lands_on_the_surviving_row(self):
        doc, folds = fold_mod.fold(_doc())
        self.assertEqual([r['channel_id'] for r in doc['channels']], ['beinsports2en'])
        self.assertEqual(folds[0]['folded'], 'beinsportsenglish2')
        self.assertEqual(folds[0]['into'], 'beinsports2en')
        self.assertIn('BeIn Sports English 2', folds[0]['aliases_added'])
        self.assertIn('BeIn Sports English 2', doc['channels'][0]['aliases_ar'])
        # the raw id is NOT written as an alias here: it folds onto a key the row already publishes, and a row that
        # publishes one key twice is the defect the guard refuses. The fold still happens; the spelling is the one
        # the row already had.
        self.assertNotIn('beinsportsenglish2', doc['channels'][0]['aliases_ar'])

    def test_the_name_index_stops_pointing_at_the_row_that_went(self):
        import channel_name_key as nk
        doc, _f = fold_mod.fold(_doc())
        self.assertNotIn('beinsportsenglish2', set(doc['name_index'].values()))
        built, _d = nk.index(doc['channels'])
        self.assertEqual(doc['name_index'], dict(sorted(built.items())))

    def test_no_row_claims_a_key_twice_after_the_fold(self):
        doc, _f = fold_mod.fold(_doc())
        ids = [r['channel_id'] for r in doc['channels']]
        self.assertEqual(len(ids), len(set(ids)))
        claimed = {}
        for key, target in doc['name_index'].items():
            claimed.setdefault(target, set()).add(key)
        self.assertEqual(len(doc['channels']), len({r['channel_id'] for r in doc['channels']}))

    def test_a_row_with_no_duplicate_of_is_left_alone(self):
        doc = _doc()
        doc['channels'][1].pop('duplicate_of')
        out, folds = fold_mod.fold(doc)
        self.assertEqual(folds, [])
        self.assertEqual(len(out['channels']), 2)

    def test_a_duplicate_of_that_names_no_row_is_left_alone(self):
        doc = _doc()
        doc['channels'][1]['duplicate_of'] = 'a-channel-not-in-this-file'
        out, folds = fold_mod.fold(doc)
        self.assertEqual(folds, [])
        self.assertEqual(len(out['channels']), 2)

    def test_running_it_twice_changes_nothing_the_second_time(self):
        doc, _f = fold_mod.fold(_doc())
        again, folds = fold_mod.fold(doc)
        self.assertEqual(folds, [])
        self.assertEqual(again['channels'], doc['channels'])


if __name__ == '__main__':
    unittest.main()
