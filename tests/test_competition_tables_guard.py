"""The competition_standings thinning guard: it must catch a real loss and allow a build that loses nothing.

The guard is a plain count of non-null leaves compared before and after a write, and a write is refused when
the count would drop. It carries no field exceptions: an earlier attempt to skip the published_table.diff
diagnostic and to tolerate crests moving with their teams was reverted on 2026-12-07, so a build that empties
a diagnostic list is refused like any other loss and the remedy is to keep the file whole, not to widen the
guard. Changing the guard is the guard owner's call, not this test's.

2026-12-07: the renames guard_nonnull -> nonnull and crest_teams -> crest_for (dropped, crests are read off
the source team id) left four tests pointing at names that no longer exist, so the suite was red. The tests
below are written against the functions the module actually exports.
"""
import importlib.util
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('bct', os.path.join(ROOT, 'scripts', 'build_competition_tables.py'))
bct = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bct)
# A test must never write a published file: the change log belongs in a throwaway directory, not in
# pipeline/competition_tables_log.json, which is served.
bct.LOG = os.path.join(tempfile.mkdtemp(), 'competition_tables_log.json')


def row(name, crest='https://crest/1.png', points=10, rank=1):
    return {'rank': rank, 'name_ar': name, 'played': 5, 'won': 3, 'drawn': 1, 'lost': 1,
            'goals_for': 8, 'goals_against': 4, 'points': points, 'status': 'ok', 'crest': crest}


def comp(rows, diff=()):
    return {'status': 'league', 'competition_id': '1', 'source_name': 'x', 'row_count': len(rows),
            'tables': [{'group_num': 1, 'kind': 'league', 'name_ar': 'الدوري', 'row_count': len(rows), 'rows': rows}],
            'published_table': {'league_id': '1', 'published': True, 'published_rows': len(rows),
                                'agrees': not diff, 'diff_n': len(diff), 'diff': list(diff)}}


class Counts(unittest.TestCase):
    def test_every_non_null_leaf_counts(self):
        d = {'a': 1, 'published_table': {'diff': ['x', 'y'], 'agrees': True, 'diff_n': 2},
             'b': {'diff': ['also', 'counted']}}
        # a, agrees, diff_n, and all four strings: no field is skipped
        self.assertEqual(bct.nonnull(d), 7)

    def test_a_crest_is_a_leaf_like_any_other_field(self):
        self.assertEqual(bct.nonnull({'crest': 'x', 'points': 3}), 2)

    def test_none_is_not_counted(self):
        self.assertEqual(bct.nonnull({'crest': None, 'points': 3, 'name_ar': 'أ'}), 2)

    def test_rows_are_counted_through_the_nested_tables(self):
        d = {'competitions': {'c': comp([row('أ'), row('ب', crest=None)])}}
        # 11 fields on the first row and 10 on the second (one crest is None), 4 on the table, 5 in
        # published_table, 4 at competition level
        self.assertEqual(bct.nonnull(d), 34)


class Write(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'competition_standings.json')

    def put(self, doc):
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)

    def test_a_resorted_table_is_not_thinning(self):
        self.put({'competitions': {'c': comp([row('أ', rank=1), row('ب', rank=2)])}})
        new = {'competitions': {'c': comp([row('ب', rank=1), row('أ', rank=2)])}}
        self.assertTrue(bct.write(self.path, new))

    def test_a_team_that_loses_its_crest_is_refused(self):
        self.put({'competitions': {'c': comp([row('أ'), row('ب')])}})
        new = {'competitions': {'c': comp([row('أ', crest=None), row('ب')])}}
        self.assertFalse(bct.write(self.path, new))

    def test_an_emptied_diagnostic_list_is_refused_too(self):
        # the guard has no exceptions: a build that loses the diff list is refused like any other loss
        self.put({'competitions': {'c': comp([row('أ')], diff=['أ: points published 9, 365 now 10'] * 3)}})
        self.assertFalse(bct.write(self.path, {'competitions': {'c': comp([row('أ')])}}))

    def test_a_lost_stat_cell_is_still_refused(self):
        self.put({'competitions': {'c': comp([row('أ', points=10)])}})
        new = {'competitions': {'c': comp([row('أ', points=None)])}}
        self.assertFalse(bct.write(self.path, new))

    def test_a_growing_file_is_written(self):
        self.put({'competitions': {'c': comp([row('أ')])}})
        new = {'competitions': {'c': comp([row('أ'), row('ب', rank=2)])}}
        self.assertTrue(bct.write(self.path, new))


if __name__ == '__main__':
    unittest.main()
