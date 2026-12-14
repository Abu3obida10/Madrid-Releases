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
bct = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bct)
import write_attempt as wt  # noqa: E402 - scripts/ is on the path just above

# the attempt record lives beside the published file now; a test keeps it in a throwaway directory so the repo's
# health/write_attempts/ is not what the run writes into
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)
# A test must never write a published file: the change log belongs in a throwaway directory, not in
# pipeline/competition_tables_log.json, which is served.
bct.LOG = os.path.join(tempfile.mkdtemp(), 'competition_tables_log.json')


class IsolatedRefusals(unittest.TestCase):
    """2026-12-13 (main): a test that asserts a refusal must not leave the evidence in the repo.

    `write_attempt.record_refusal` keeps the refused document under `health/refused/`, and
    `build_competition_tables` keeps its `.diagnostics.json` beside it. Both directories are named at module level, so
    this points them at a throwaway directory for the duration of the class and puts them back afterwards, whatever
    order the tests run in.

    The reason is measured, not theoretical. On a clean origin/main d7aa26b5c this module alone left
    `health/refused/competition_standings.json` modified and `health/refused/competition_scorers.json` untracked.
    `scripts/push.sh:207` compares a tree snapshot taken before the checks with one taken after and refuses the push
    when they differ, so `refresh-competition-tables` never published: it reset the tree, re-ran this suite, was
    dirtied the same way, five times, and reported "lost five races on main" - which was not a race. It also held
    `competition_scorers.json` back, a file nobody was watching.

    Nothing the tests assert changes: they still read the record the recorder wrote, from wherever it wrote it.
    """

    @classmethod
    def setUpClass(cls):
        cls.refused_dir = tempfile.mkdtemp(prefix='refused-')
        cls.addClassCleanup(shutil.rmtree, cls.refused_dir, ignore_errors=True)
        cls._saved_dirs = (wt.REFUSED_DIR, bct.HEALTH_REFUSED)
        wt.REFUSED_DIR = cls.refused_dir
        bct.HEALTH_REFUSED = cls.refused_dir

    @classmethod
    def tearDownClass(cls):
        wt.REFUSED_DIR, bct.HEALTH_REFUSED = cls._saved_dirs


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


class Write(IsolatedRefusals):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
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

    def test_an_emptied_diagnostic_list_publishes_and_records_its_loss(self):
        # 2026-12-13 (parent): the diff and cross-check branches are how the table was verified, not the table. This
        # replaces the 2026-12-07 rule that the guard carries no field exceptions: the exception is the diagnostic
        # branch and it is not silent - the table publishes and the lost leaves are written to health/refused/.
        # Measured cause: `competition_standings.json` was refused 51 times between 02:31:55Z and 09:18:51Z over
        # 235 lost cross-check leaves while all 1270 table rows were present, so the screen showed a 7-hour-old copy.
        self.put({'competitions': {'c': comp([row('أ')], diff=['أ: points published 9, 365 now 10'] * 3)}})
        kept = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, kept, ignore_errors=True)
        bct.HEALTH_REFUSED = kept
        self.assertTrue(bct.write(self.path, {'competitions': {'c': comp([row('أ')])}}))
        rec = json.load(open(os.path.join(kept, 'competition_standings.json.diagnostics.json'), encoding='utf-8'))
        self.assertEqual(rec['leaves_lost'], 3)
        self.assertEqual(rec['lost_in_consecutive_runs'], 1)
        self.assertEqual(rec['first_lost_at'], rec['at'])
        self.assertTrue(all('published_table/diff' in p for p in rec['paths']))

    def test_a_lost_stat_cell_is_still_refused(self):
        self.put({'competitions': {'c': comp([row('أ', points=10)])}})
        new = {'competitions': {'c': comp([row('أ', points=None)])}}
        self.assertFalse(bct.write(self.path, new))

    def test_a_growing_file_is_written(self):
        self.put({'competitions': {'c': comp([row('أ')])}})
        new = {'competitions': {'c': comp([row('أ'), row('ب', rank=2)])}}
        self.assertTrue(bct.write(self.path, new))


def player(name):
    return {'rank': 1, 'player_ar': name, 'team_ar': 'اتحاد العاصمة', 'value': 2, 'source': '365scores',
            'status': 'single_source'}


CHURN = {'scorers': {'rows': 2,
                     'in': [{'name': 'أحمد خالدي', 'rank': 1, 'team': 'اتحاد العاصمة'}],
                     'out': [{'name': 'Ahmed Khaldi', 'rank': 1, 'team': 'اتحاد العاصمة'}]},
         'at': '2026-12-10T15:46:24Z'}


class AChurnRecordRetiresOnEvidence(IsolatedRefusals):
    """Pipeline parent 2026-12-11 (main): a list_churn record describes one build's change, and it retires.

    Once the change it describes is in the published file - the names that went out are gone from the list and the
    names that came in are on it - and the list has stopped changing, the record is history and its leaves leaving
    the file are not a loss. This is a retirement on evidence, not an exemption: the guard proves both halves from
    the two files, and every test below is one of the halves failing.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'competition_scorers.json')

    def seed(self, scorers, churn=CHURN):
        rec = {'status': 'ok', 'scorers': scorers, 'assists': []}
        if churn:
            rec['list_churn'] = churn
        bct.write(self.path, {'competitions': {'A': rec}}, guard=False)

    def test_a_record_whose_change_is_published_and_whose_list_stopped_is_retired(self):
        self.seed([player('أحمد خالدي'), player('ايمي تندينج')])
        # the record is gone and nothing else changed: the eight leaves it carried are not a loss
        self.assertTrue(bct.write(self.path, {'competitions': {
            'A': {'status': 'ok', 'scorers': [player('أحمد خالدي'), player('ايمي تندينج')], 'assists': []}}}))

    def test_a_record_whose_out_name_is_still_in_the_list_is_still_counted(self):
        self.seed([player('أحمد خالدي'), player('Ahmed Khaldi')])
        self.assertFalse(bct.write(self.path, {'competitions': {
            'A': {'status': 'ok', 'scorers': [player('أحمد خالدي'), player('Ahmed Khaldi')], 'assists': []}}}))

    def test_a_record_whose_in_name_is_not_in_the_list_is_still_counted(self):
        self.seed([player('ايمي تندينج'), player('لاعب آخر')])
        self.assertFalse(bct.write(self.path, {'competitions': {
            'A': {'status': 'ok', 'scorers': [player('ايمي تندينج'), player('لاعب آخر')], 'assists': []}}}))

    def test_a_record_on_a_list_that_changed_again_is_still_counted(self):
        self.seed([player('أحمد خالدي'), player('ايمي تندينج')])
        self.assertFalse(bct.write(self.path, {'competitions': {
            'A': {'status': 'ok', 'scorers': [player('أحمد خالدي'), player('لاعب جديد')], 'assists': []}}}))


CONFLICT = {'competition': 'A', 'spelling': 'F', 'field': 'tables', 'rows_only_in_this_spelling': 2,
            'rows_shared_with_survivor': 0,
            'note': 'the two spellings do not carry the same rows; a row that exists only under this spelling is a '
                    'conflict for a person to settle'}


def folded_table(rows):
    return [{'group_num': None, 'kind': 'league', 'name_ar': None, 'row_count': len(rows), 'rows': rows}]


class AConflictRecordRetiresOnTheFoldsEvidence(IsolatedRefusals):
    """Pipeline parent 2026-12-11 (main): a row_conflicts record is refuted by the fold that settles it.

    The record says a spelling carries rows the published entry does not. When that spelling folds into the key that
    carries its rows, every row it carried is on that key with every field it carried - so the claim is false and
    the record has finished its job. Nothing the fold cannot show retires, and the retirement prints what it retired
    and the evidence that refuted it: a record removed without a trace is the defect this file keeps paying for.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'competition_standings.json')

    def rows(self):
        return [{'rank': 1, 'name_ar': 'شبيبة القبائل', 'played': 12, 'points': 24, 'status': 'single_source'},
                {'rank': 2, 'name_ar': 'وفاق سطيف', 'played': 12, 'points': 13, 'status': 'single_source'}]

    def seed(self):
        rows = self.rows()
        bct.write(self.path, {'competitions': {'A': {'status': 'league', 'tables': folded_table(rows),
                                                     'merged_entries': {'F': {'status': 'league',
                                                                              'tables': folded_table(rows)}}}},
                              'row_conflicts': [CONFLICT]}, guard=False)

    def folded_doc(self, rows=None):
        rows = rows if rows is not None else self.rows()
        return {'competitions': {'A': {'status': 'league', 'tables': folded_table(rows),
                                       'merged_entries': {'F': {'status': 'alias', 'tables': [],
                                                                'folded': {'tables': 1, 'rows': 2,
                                                                           'identical_to': 'A'}}}}},
                'row_conflicts': []}

    def test_a_conflict_record_the_fold_refutes_retires_and_says_why(self):
        import contextlib
        import io as _io
        self.seed()
        out = _io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(bct.write(self.path, self.folded_doc()))
        printed = out.getvalue()
        self.assertIn('retired its row_conflicts record for F', printed)
        self.assertIn('2 row(s) existed only under that spelling', printed)
        self.assertIn('all 2 row(s) on A', printed)

    def test_a_conflict_record_dropped_without_a_fold_is_still_counted(self):
        self.seed()
        doc = self.folded_doc()
        # the spelling keeps its rows and records no fold, so nothing has been settled and the record still stands
        doc['competitions']['A']['merged_entries']['F'] = {'status': 'league', 'tables': folded_table(self.rows())}
        self.assertFalse(bct.write(self.path, doc))

    def test_a_fold_that_cannot_place_every_row_still_refuses(self):
        self.seed()
        # the key the fold names does not carry وفاق سطيف, so neither the fold nor the record can be resolved
        self.assertFalse(bct.write(self.path, self.folded_doc(rows=self.rows()[:1])))


if __name__ == '__main__':
    unittest.main()


class RefusalIsOnTheFile(IsolatedRefusals):
    """2026-12-08 (parent): a refusal that lives only in a log nobody reads is a refusal nobody knows about.

    competition_scorers.json sat unchanged from the previous evening while the lane's own commits said the
    file was refused for thinning. The file now carries the reason, and the record must not become the reason
    the file can never be written again.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'competition_scorers.json')

    def seed(self, rows):
        doc = {'schema': 1, 'block': 'competition_scorers', 'updated_at': '2026-12-07T19:40:54Z',
               'competitions': {str(i): row('player %d' % i) for i in range(rows)}}
        bct.write(self.path, doc, guard=False)
        return json.load(open(self.path, encoding='utf-8'))

    def attempt(self):
        """The attempt record for this file: it lives beside the published file now, not inside it."""
        with open(wt.attempt_path(self.path), encoding='utf-8') as f:
            return json.load(f)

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
        self.assertTrue(self.attempt()['refused'])
        self.assertGreater(self.attempt()['non_null'], 0)
        self.assertIn('T', self.attempt()['at'])
        # and the published file itself is data only
        self.assertNotIn('write_attempt', after)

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
        self.assertFalse(self.attempt()['refused'])
        self.assertEqual(len(written['competitions']), 7)

    def test_the_block_does_not_mask_a_real_loss(self):
        self.seed(5)
        bct.write(self.path, self.thin(2))  # leaves a refusal on disk
        self.assertFalse(bct.write(self.path, self.thin(1)))
        self.assertEqual(len(json.load(open(self.path, encoding='utf-8'))['competitions']), 5)


class TheGateMeasuresEveryFileItGates(IsolatedRefusals):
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
