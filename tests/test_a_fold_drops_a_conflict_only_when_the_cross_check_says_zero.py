"""A fold may drop a `conflict` record only when this run's cross-check reports no conflict.

Owner 2026-12-14 (parent 12:39 Cairo). `refresh-competition-tables` refused to publish competition_standings.json for
hours, and the reason was two fields, not the 667 the report line above it counted:

  الدوري التركي / الدوري التركي الممتاز: the row(s) folded into الدوري التركي do not carry 2 field(s) the folded
  copy had: طرابزون سبور / conflict, فنربخشة / conflict

The source was healthy - 18 rows under both spellings, `ys cross-check Süper Lig compared=17 verified=17 conflict=0` -
and the two `conflict` records on disk came from an older cross-check that has since agreed. A fixed declaration would
have silenced the guard on this competition for good; the parent's rule is that the allowance is tied to the reading
in the same run, so a conflict that comes back refuses again the night it appears.
"""
import copy
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

spec = importlib.util.spec_from_file_location('bct', os.path.join(ROOT, 'scripts', 'build_competition_tables.py'))
BCT = importlib.util.module_from_spec(spec)
spec.loader.exec_module(BCT)


def row(name, **fields):
    out = {'name_ar': name}
    out.update(fields)
    return out


FOLD = {'folded': {'identical_to': 'الدوري التركي', 'rows': 2}}


def on_disk():
    return {'competitions': {
        'الدوري التركي': {'status': 'league', 'tables': [{'kind': 'league', 'rows': [
            row('طرابزون سبور', points=35), row('فنبخشة', points=25)]}]},
        'الدوري التركي الممتاز': {
            'status': 'league', 'tables': [{'kind': 'league', 'rows': []}],
            'merged_entries': {'الدوري التركي الممتاز': dict(FOLD, tables=[{'kind': 'league', 'rows': [
                row('طرابزون سبور', conflict={'against': 'ysscores'}),
                row('فنبخشة', conflict={'against': 'ysscores'})]}])},
        },
    }}


def doc_with_cross_check(conflict):
    table = {'kind': 'league', 'rows': [row('طرابزون سبور', points=35), row('فنبخشة', points=25)]}
    if conflict is not None:
        table['cross_check'] = [{'source': 'ysscores', 'compared': 17, 'verified': 15, 'conflict': conflict}]
    return {'competitions': {
        'الدوري التركي': {'status': 'league', 'tables': [table]},
        'الدوري التركي الممتاز': {
            'status': 'league', 'tables': [{'kind': 'league', 'rows': []}],
            'merged_entries': {'الدوري التركي الممتاز': dict(FOLD)},
        },
    }}


class AFoldDropsAConflictOnlyWhenTheCrossCheckSaysZero(unittest.TestCase):
    def setUp(self):
        self.disk = on_disk()

    def test_conflict_zero_lets_the_fold_resolve(self):
        rebased, problems, resolved = BCT.resolve_folds(doc_with_cross_check(0), copy.deepcopy(self.disk))
        self.assertEqual([], problems, 'the disagreement is gone, so the record that noted it is gone too')
        self.assertEqual(1, resolved)

    def test_a_conflict_that_is_still_there_still_refuses(self):
        rebased, problems, resolved = BCT.resolve_folds(doc_with_cross_check(2), copy.deepcopy(self.disk))
        self.assertEqual(1, len(problems), problems)
        self.assertIn('conflict', problems[0])
        self.assertEqual(0, resolved, 'a live disagreement may not be folded away')

    def test_no_cross_check_at_all_is_not_a_zero(self):
        rebased, problems, resolved = BCT.resolve_folds(doc_with_cross_check(None), copy.deepcopy(self.disk))
        self.assertEqual(1, len(problems), 'an absent reading is not a zero, and a fold may not lean on it')
        self.assertEqual(0, resolved)

    def test_the_reading_is_read_from_the_competition_being_written(self):
        self.assertEqual(0, BCT._cross_check_conflicts(doc_with_cross_check(0)['competitions']['الدوري التركي']))
        self.assertEqual(2, BCT._cross_check_conflicts(doc_with_cross_check(2)['competitions']['الدوري التركي']))
        self.assertIsNone(BCT._cross_check_conflicts(doc_with_cross_check(None)['competitions']['الدوري التركي']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
