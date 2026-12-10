"""A number copied from the live feed is not a FotMob id until a page says it is.

`ys_id_same_numbering` said the two sites number matches the same way. On the
served file the 288 rows carrying it were three populations - 191 the FotMob page itself confirmed as this fixture,
19 whose number has no page at all, 70 no run had ever checked - and one label cannot say that. The label now names
which of the three it is, a refuted number leaves `fotmob_match_id`, and numbers behind an unproved id are kept but
stop counting as confirmed stats.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_stats as bms  # noqa: E402

YS_NUMBER = '85740088'


def _run(row):
    """The pass replaces the row it is given with a copy, so read the result back out of the mapping."""
    rows = {'k': row}
    out = bms.label_ys_ids(rows)
    return rows['k'], out


def _row(**kw):
    row = {'match_key': '2026-11-29|12:30|ys:582823|ys:67810243',
           'fotmob_match_id': YS_NUMBER,
           'fotmob_id_source': 'ys_id_same_numbering',
           'stats': [{'key': 'possession', 'status': 'single-source'}]}
    row.update(kw)
    return row


class Labels(unittest.TestCase):
    def test_a_page_that_proved_the_id_keeps_it_and_says_the_page_proved_it(self):
        row, out = _run(_row(id_check='verified'))
        self.assertEqual(row['fotmob_match_id'], YS_NUMBER)
        self.assertEqual(row['fotmob_id_source'], 'ys_number_page_verified')
        self.assertTrue(row['stats'])
        self.assertEqual(out['page_verified'], 1)
        self.assertEqual(out['ids_withdrawn'], 0)

    def test_a_stale_team_id_is_still_this_fixtures_page(self):
        row, _ = _run(_row(id_check='stale_team_id'))
        self.assertEqual(row['fotmob_id_source'], 'ys_number_page_verified')
        self.assertEqual(row['fotmob_match_id'], YS_NUMBER)

    def test_a_number_with_no_page_leaves_the_id_and_the_ys_numbers_stay(self):
        row, out = _run(_row(id_check='unchecked', state='ys_only'))
        self.assertIsNone(row['fotmob_match_id'])
        self.assertEqual(row['fotmob_id_source'], 'ys_only')
        self.assertEqual(row['fotmob_id_rejected'], YS_NUMBER)
        # the numbers were read at that same number from YSscores: they are this fixture's, so they stay
        self.assertTrue(row['stats'])
        self.assertNotIn('stats_unverified', row)
        self.assertEqual(out['ids_withdrawn'], 1)

    def test_a_number_no_run_checked_is_not_served_as_confirmed(self):
        row, out = _run(_row())
        self.assertEqual(row['fotmob_id_source'], 'ys_number_unverified')
        self.assertNotIn('stats', row)
        self.assertTrue(row['stats_unverified'])
        self.assertEqual(row['stats_state'], 'unverified_id')
        self.assertIn('not confirmed', row['stats_unverified_reason'])
        self.assertEqual(out['stats_demoted'], 1)

    def test_a_read_that_proves_the_id_puts_the_numbers_back(self):
        row = _row(id_check='verified', fotmob_id_source='ys_number_unverified',
                   stats_unverified=[{'key': 'possession'}], stats_state='unverified_id',
                   stats_unverified_reason='x')
        row.pop('stats')
        row, _ = _run(row)
        self.assertTrue(row['stats'])
        self.assertNotIn('stats_unverified', row)
        self.assertNotIn('stats_state', row)
        self.assertNotIn('stats_unverified_reason', row)

    def test_a_row_with_no_numbers_is_labelled_and_left_alone(self):
        row = _row(id_check='unchecked')
        row.pop('stats')
        row, _ = _run(row)
        self.assertIsNone(row['fotmob_match_id'])
        self.assertNotIn('stats_unverified', row)

    def test_a_row_that_is_not_a_ys_number_is_not_touched(self):
        row, _ = _run(_row(id_check='unchecked', fotmob_id_source='resolver_verified'))
        self.assertEqual(row['fotmob_match_id'], YS_NUMBER)
        self.assertEqual(row['fotmob_id_source'], 'resolver_verified')

    def test_running_it_twice_changes_nothing(self):
        row, _ = _run(_row())
        first = dict(row)
        row, out = _run(row)
        self.assertEqual(first, row)
        self.assertEqual(out['stats_demoted'], 0)
        self.assertEqual(out['ids_withdrawn'], 0)


class GuardAccounts(unittest.TestCase):
    def test_a_withdrawn_id_is_an_accounted_drop(self):
        self.assertTrue(bms.guard_allows(444, 425, 362, 332, 30, 444, 444, 0, withdrawn_ids=19))

    def test_a_real_shrink_is_still_refused(self):
        self.assertFalse(bms.guard_allows(444, 424, 362, 362, 0, 444, 444, 0, withdrawn_ids=19))
        self.assertFalse(bms.guard_allows(444, 425, 362, 331, 30, 444, 444, 0, withdrawn_ids=19))


class ARunLeavesNoRowClaimingAnUnprovedId(unittest.TestCase):
    def test_the_written_file_carries_the_four_states_and_no_old_label(self):
        tmp = tempfile.mkdtemp(prefix='bms-ys-')
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copytree(os.path.join(ROOT, 'scripts'), os.path.join(tmp, 'scripts'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('match_live.json', 'match_center.json', 'match_channels.json', 'match_stats.json'):
            src = os.path.join(ROOT, name)
            if os.path.isfile(src):
                shutil.copy(src, os.path.join(tmp, name))
        if os.path.isdir(os.path.join(ROOT, 'data')):
            shutil.copytree(os.path.join(ROOT, 'data'), os.path.join(tmp, 'data'))
        env = dict(os.environ)
        env.update({'N_STATS': '0', 'N_STATS_FINISHED': '0', 'N_STATS_NO_STATS_RETRIES': '0',
                    'STATS_SPACING': '0'})
        run = subprocess.run([sys.executable, os.path.join(tmp, 'scripts', 'build_match_stats.py')],
                             cwd=tmp, env=env, capture_output=True, text=True, timeout=600)
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])
        self.assertIn('STATS_DONE', run.stdout, run.stdout[-2000:])
        with open(os.path.join(tmp, 'match_stats.json'), encoding='utf-8') as fh:
            doc = json.load(fh)
        rows = doc.get('matches') or []
        self.assertTrue(rows)
        self.assertEqual([r for r in rows if r.get('fotmob_id_source') == 'ys_id_same_numbering'], [])
        for r in rows:
            if r.get('stats'):
                # 2026-12-10: a row may now serve the fields two independent sources agree on while its id is still
                # unproved. What the file must never do is serve numbers and leave the reader unable to tell why, so
                # a row serving stats under an unproved id names its source, and every field it serves is one both
                # sources carried the same numbers for.
                if r.get('stats_state') == 'unverified_id':
                    self.assertEqual(r.get('stats_source'), 'two_sources',
                                     'a row serves stats under an unproved id and does not say why: %s'
                                     % r.get('match_key'))
                    self.assertTrue(all(f.get('status') == 'verified' for f in r['stats']),
                                    'a row serves a field no second source confirmed: %s' % r.get('match_key'))
                self.assertEqual(r.get('stats_fields_present'), [f.get('key') for f in r['stats']],
                                 'the served-key list is not the row\'s served fields: %s' % r.get('match_key'))
            if r.get('stats_unverified'):
                self.assertEqual(r.get('stats_state'), 'unverified_id')
        counts = doc.get('counts') or {}
        for key in ('ys_number_page_verified', 'ys_only', 'ys_number_unverified', 'stats_unverified_id'):
            self.assertIn(key, counts)
        # every row that carries one of the new labels carries exactly one of them
        labelled = [r for r in rows if str(r.get('fotmob_id_source') or '').startswith('ys_')]
        self.assertEqual(len(labelled),
                         counts['ys_number_page_verified'] + counts['ys_only'] + counts['ys_number_unverified'])
        self.assertEqual(counts['ys_only'], len([r for r in rows if r.get('fotmob_id_source') == 'ys_only']))


if __name__ == '__main__':
    unittest.main()
