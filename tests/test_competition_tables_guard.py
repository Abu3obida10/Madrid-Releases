"""The competition_standings thinning guard: it must catch a real loss and ignore a diagnostic or a re-sort.

Owner 2026-12-07: the guard fired on a build where nothing was lost - the published_table.diff diagnostic list
emptied because the sources agreed. It also had to stop reacting to crests moving with their teams when a table
is re-sorted. Both exceptions are narrow: every other field still counts.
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
    def test_only_the_diagnostic_list_inside_published_table_is_skipped(self):
        d = {'a': 1, 'published_table': {'diff': ['x', 'y'], 'agrees': True, 'diff_n': 2},
             'b': {'diff': ['still', 'counted']}}
        # a, agrees, diff_n, and both strings under b.diff
        self.assertEqual(bct.guard_nonnull(d), 5)

    def test_crest_is_not_counted_as_a_leaf(self):
        self.assertEqual(bct.guard_nonnull({'crest': 'x', 'points': 3}), 1)

    def test_crest_teams_is_by_name(self):
        d = {'competitions': {'c': comp([row('أ'), row('ب', crest=None)])}}
        # the set is keyed by the normalised name, the same key the guard compares
        self.assertEqual(bct.crest_teams(d), {bct.norm('أ')})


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

    def test_the_diagnostic_list_emptying_is_not_thinning(self):
        self.put({'competitions': {'c': comp([row('أ')], diff=['أ: points published 9, 365 now 10'] * 3)}})
        self.assertTrue(bct.write(self.path, {'competitions': {'c': comp([row('أ')])}}))

    def test_a_lost_stat_cell_is_still_refused(self):
        self.put({'competitions': {'c': comp([row('أ', points=10)])}})
        new = {'competitions': {'c': comp([row('أ', points=None)])}}
        self.assertFalse(bct.write(self.path, new))


if __name__ == '__main__':
    unittest.main()
