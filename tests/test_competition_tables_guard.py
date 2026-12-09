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
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))  # the module imports its siblings by name, as the lane runs it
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


class RefusalIsOnTheFile(unittest.TestCase):
    """2026-12-08 (parent): a refusal that lives only in a log nobody reads is a refusal nobody knows about.

    competition_scorers.json sat unchanged from the previous evening while the lane's own commits said the
    file was refused for thinning. The file now carries the reason, and the record must not become the reason
    the file can never be written again.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'competition_scorers.json')

    def seed(self, rows):
        doc = {'schema': 1, 'block': 'competition_scorers', 'updated_at': '2026-12-07T19:40:54Z',
               'competitions': {str(i): row('player %d' % i) for i in range(rows)}}
        bct.write(self.path, doc, guard=False)
        return json.load(open(self.path, encoding='utf-8'))

    def thin(self, rows):
        return {'schema': 1, 'block': 'competition_scorers', 'updated_at': '2026-12-08T07:00:00Z',
                'competitions': {str(i): row('player %d' % i) for i in range(rows)}}

    def test_a_refused_write_keeps_every_value_and_says_why(self):
        before = self.seed(5)
        self.assertFalse(bct.write(self.path, self.thin(2)))
        after = json.load(open(self.path, encoding='utf-8'))
        # every published value is still there, byte for byte on the data it had
        self.assertEqual(after['competitions'], before['competitions'])
        self.assertEqual(after['updated_at'], before['updated_at'])
        # and the file says the build was refused, with both counts
        self.assertTrue(after['write_attempt']['refused'])
        self.assertGreater(after['write_attempt']['non_null'], 0)
        self.assertIn('T', after['write_attempt']['at'])

    def test_the_record_of_a_refusal_does_not_lock_the_file(self):
        self.seed(5)
        self.assertFalse(bct.write(self.path, self.thin(2)))
        # the same build, unchanged, must still be refused - the block is not a way around the guard
        self.assertFalse(bct.write(self.path, self.thin(2)))
        # but a build that carries everything the file has is written, refusal block and all
        grown = self.thin(6)
        grown['competitions']['99'] = row('a new scorer')
        self.assertTrue(bct.write(self.path, grown))
        written = json.load(open(self.path, encoding='utf-8'))
        self.assertFalse(written['write_attempt']['refused'])
        self.assertEqual(len(written['competitions']), 7)

    def test_the_block_does_not_mask_a_real_loss(self):
        self.seed(5)
        bct.write(self.path, self.thin(2))  # leaves a refusal on disk
        self.assertFalse(bct.write(self.path, self.thin(1)))
        self.assertEqual(len(json.load(open(self.path, encoding='utf-8'))['competitions']), 5)


class TheGateMeasuresEveryFileItGates(unittest.TestCase):
    """2026-12-08 (parent): the freshness gate read competition_standings.json alone and skipped the build for
    three files. The push loop re-commits the carried standings, so the gate read "0 minute(s) ago" all night
    while the scorers and the name map had not been built since the previous evening."""

    def test_the_gate_names_every_file_the_build_writes(self):
        path = os.path.join(ROOT, '.github', 'workflows', 'refresh-competition-tables.yml')
        text = open(path, encoding='utf-8').read()
        step = text[text.index('Freshness guard'):]
        step = step[:step.index('- name:', 10)]
        for name in ('competition_standings.json', 'competition_scorers.json', 'player_names_ar.json'):
            self.assertIn(name, step, '%s is built by this workflow but the gate does not measure it' % name)
        self.assertIn('OLDEST', step, 'the gate must decide on the oldest file, not on one of them')
