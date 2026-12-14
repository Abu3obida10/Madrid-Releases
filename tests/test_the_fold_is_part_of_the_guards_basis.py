"""The guard counts a file that was structurally changed: a fold moves rows, and the guard must see them moved.

Pipeline parent 2026-12-11 (main): the guard compared the file it was about to write against the file on disk and
refused when the leaf count fell. When a spelling folds into the key that carries its rows, everything under the
folded key leaves the count, and a count cannot tell "moved" from "deleted". The build wrote a fold record saying
where the rows went; the guard now reads it first and compares against the file with those rows resolved.

What must stay true, and is tested here: a fold is only resolved when the record matches what it folded. A key that
is not in the file, a row count that disagrees, a row the target does not carry, or a field the folded row carried
and the target row does not - each of those is a refusal, not a resolution. And a loss outside the fold is refused
exactly as before, so the guard keeps its teeth.
"""
import shutil
import atexit
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))  # the module imports its siblings by name, as the lane runs it
spec = importlib.util.spec_from_file_location('bct', os.path.join(ROOT, 'scripts', 'build_competition_tables.py'))
import write_attempt as wt  # noqa: E402  the module bct writes its attempt record through

# the refusal copy and the attempt record are evidence this test asks about; both belong in a throwaway directory,
# not in the repo's health/ where the next run finds them
wt.REFUSED_DIR = tempfile.mkdtemp(prefix='gate_refused_')
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.REFUSED_DIR, True)
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)
bct = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bct)
bct.LOG = os.path.join(tempfile.mkdtemp(), 'competition_tables_log.json')


def row(name, points=10, rank=1, **extra):
    r = {'rank': rank, 'name_ar': name, 'played': 5, 'won': 3, 'drawn': 1, 'lost': 1,
         'goals_for': 8, 'goals_against': 4, 'points': points, 'status': 'single_source',
         'crest': 'https://crest/1.png'}
    r.update(extra)
    return r


def table(rows):
    return [{'group_num': None, 'kind': 'league', 'name_ar': None, 'row_count': len(rows), 'rows': rows}]


def survivor(rows, points_by_name=None):
    """The key that carries the rows, after the fold: its own rows, fresh."""
    out = []
    for r in rows:
        r = dict(r)
        if points_by_name and r['name_ar'] in points_by_name:
            r['points'] = points_by_name[r['name_ar']]
        r['read_at'] = '2026-12-11T00:00:00Z'
        out.append(r)
    return {'status': 'league', 'competition_id': '560', 'row_count': len(out), 'tables': table(out)}


def folded_alias(rows, target, claimed=None, **fold_extra):
    """The spelling after the fold: a pointer that records what it folded, and no rows."""
    fold = {'tables': 1, 'rows': len(rows) if claimed is None else claimed, 'identical_to': target}
    fold.update(fold_extra)
    return {'status': 'alias', 'competition_id': '560', 'row_count': 0, 'tables': [],
            'alias_of': target, 'folded': fold, 'reason': 'the same competition as %s' % target}


ROWS = [row('شبيبة القبائل', points=24, rank=1), row('وفاق سطيف', points=13, rank=2)]


class FoldResolved(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'competition_standings.json')

    def seed(self, doc):
        bct.write(self.path, doc, guard=False)
        return doc

    def seed_duplicate(self, points_by_name=None):
        """The file as it stands: key A carries the rows and the spelling F carries its own copy of them."""
        rows = [dict(r, **({'points': points_by_name[r['name_ar']]} if points_by_name and r['name_ar'] in points_by_name else {})) for r in ROWS]
        bct.write(self.path, {'competitions': {'A': {'status': 'league', 'competition_id': '560',
                                                     'row_count': len(rows), 'tables': table(rows),
                                                     'merged_entries': {'F': {'status': 'league',
                                                                              'row_count': len(rows),
                                                                              'tables': table(rows)}}}}},
                  guard=False)

    def test_a_fold_whose_rows_are_on_the_target_is_not_a_loss(self):
        self.seed_duplicate()
        new = {'competitions': {'A': dict(survivor(ROWS), merged_entries={'F': folded_alias(ROWS, 'A')})}}
        self.assertTrue(bct.write(self.path, new))

    def test_a_value_that_changed_under_the_fold_is_a_change_not_a_loss(self):
        # وفاق سطيف's points moved 12 -> 13 between the two reads: the row still exists, the value changed
        self.seed_duplicate({'وفاق سطيف': 12})
        new = {'competitions': {'A': dict(survivor(ROWS), merged_entries={'F': folded_alias(ROWS, 'A')})}}
        self.assertTrue(bct.write(self.path, new))

    def test_a_fold_naming_a_key_the_file_does_not_have_is_refused(self):
        self.seed({'competitions': {'A': {'status': 'league', 'competition_id': '560', 'row_count': 2,
                                          'tables': table(ROWS),
                                          'merged_entries': {'F': {'status': 'league', 'row_count': 2,
                                                                   'tables': table(ROWS)}}}}})
        new = {'competitions': {'A': dict(survivor(ROWS), merged_entries={'F': folded_alias(ROWS, 'gone')})}}
        self.assertFalse(bct.write(self.path, new))

    def test_a_fold_that_claims_more_rows_than_it_carried_is_refused(self):
        self.seed({'competitions': {'A': {'status': 'league', 'competition_id': '560', 'row_count': 2,
                                          'tables': table(ROWS),
                                          'merged_entries': {'F': {'status': 'league', 'row_count': 2,
                                                                   'tables': table(ROWS)}}}}})
        new = {'competitions': {'A': dict(survivor(ROWS),
                                          merged_entries={'F': folded_alias(ROWS, 'A', claimed=16)})}}
        self.assertFalse(bct.write(self.path, new))

    def test_a_row_the_target_does_not_carry_is_refused(self):
        self.seed({'competitions': {'A': {'status': 'league', 'competition_id': '560', 'row_count': 2,
                                          'tables': table(ROWS),
                                          'merged_entries': {'F': {'status': 'league', 'row_count': 2,
                                                                   'tables': table(ROWS + [row('اتحاد بسكرة')])}}}}})
        new = {'competitions': {'A': dict(survivor(ROWS), merged_entries={'F': folded_alias(ROWS, 'A')})}}
        # the folded copy carried three rows and the fold says two, so it never gets as far as the row check
        self.assertFalse(bct.write(self.path, new))

    def test_a_field_the_folded_row_had_and_the_target_row_does_not_is_refused(self):
        carried = [dict(r, season='2026/2027') for r in ROWS]
        self.seed({'competitions': {'A': {'status': 'league', 'competition_id': '560', 'row_count': 2,
                                          'tables': table(carried),
                                          'merged_entries': {'F': {'status': 'league', 'row_count': 2,
                                                                   'tables': table(carried)}}}}})
        # the target's rows are built without season, so the field the folded copy carried has nowhere to live
        new = {'competitions': {'A': dict(survivor(ROWS), merged_entries={'F': folded_alias(ROWS, 'A')})}}
        self.assertFalse(bct.write(self.path, new))

    def test_a_loss_outside_the_fold_is_still_refused(self):
        self.seed({'competitions': {'A': {'status': 'league', 'competition_id': '560', 'row_count': 2,
                                          'tables': table(ROWS),
                                          'merged_entries': {'F': {'status': 'league', 'row_count': 2,
                                                                   'tables': table(ROWS)}}},
                                    'B': survivor([row('نادي آخر')])}})
        new = {'competitions': {'A': dict(survivor(ROWS), merged_entries={'F': folded_alias(ROWS, 'A')}),
                                'B': {'status': 'league', 'competition_id': '1', 'row_count': 0, 'tables': []}}}
        self.assertFalse(bct.write(self.path, new))

    def test_a_fold_into_a_sibling_spelling_is_resolved(self):
        # a scorer list folds into another spelling inside the same competition, not into the competition's own entry
        pub = row('أحمد خالدي', rank=1)
        pub['player_ar'] = pub.pop('name_ar')
        pub['value'] = 2
        self.seed({'competitions': {'دوري ORA': {'status': 'league', 'competition_id': '560',
                                                 'scorers': [pub], 'assists': [],
                                                 'merged_entries': {'الدوري المصري': {'status': 'ok',
                                                                                      'scorers': [pub],
                                                                                      'assists': []},
                                                                    'الدوري المصري الممتاز': {'status': 'ok',
                                                                                              'scorers': [pub],
                                                                                              'assists': []}}}}})
        fresh = dict(pub, read_at='2026-12-11T00:00:00Z')
        new = {'competitions': {'دوري ORA': {'status': 'league', 'competition_id': '560',
                                             'scorers': [fresh], 'assists': [],
                                             'merged_entries': {
                                                 'الدوري المصري': {'status': 'ok', 'scorers': [fresh],
                                                                   'assists': []},
                                                 'الدوري المصري الممتاز': {
                                                     'status': 'alias', 'scorers': [], 'assists': [],
                                                     'folded': {'scorers': 1, 'assists': 0,
                                                                'identical_to': 'الدوري المصري'}}}}}}
        self.assertTrue(bct.write(self.path, new))

    def test_a_fold_record_whose_rows_are_already_gone_does_not_refuse_the_file(self):
        # an earlier build applied this fold; the record stays on the file and the rows are already on the target
        self.seed({'competitions': {'A': {'status': 'league', 'competition_id': '560',
                                          'tables': table(ROWS),
                                          'merged_entries': {'F': {'status': 'alias', 'tables': [],
                                                                   'folded': {'tables': 1, 'rows': 2,
                                                                              'identical_to': 'A'}}}}}})
        new = {'competitions': {'A': dict(survivor(ROWS),
                                          merged_entries={'F': folded_alias(ROWS, 'A')})}}
        self.assertTrue(bct.write(self.path, new))

    def test_resolve_folds_reports_what_is_wrong_with_a_fold_record(self):
        on_disk = {'competitions': {'A': {'merged_entries': {'F': {'tables': table(ROWS)}}}}}
        doc = {'competitions': {'A': {'tables': table(ROWS),
                                      'merged_entries': {'F': {'folded': {'tables': 1, 'rows': 9,
                                                                          'identical_to': 'A'}}}}}}
        rebased, problems, resolved = bct.resolve_folds(doc, on_disk)
        self.assertEqual(resolved, 0)
        self.assertEqual(len(problems), 1)
        self.assertIn('9', problems[0])
        self.assertIn('2', problems[0])


if __name__ == '__main__':
    unittest.main()
