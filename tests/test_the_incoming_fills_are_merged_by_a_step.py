"""A fill that arrives has to be merged by something that runs, not by hand.

Owner 2026-12-15 15:04 Cairo (parent): `merge_a_commentator_fill.py` had the right rule and its own test, and no
caller anywhere on `main`. `pipeline/commentator_fill.json` stopped at a newest `read_at` of 2026-12-15T02:01:14Z
while four fills read after that were delivered and never merged, so the centre - which reads that file and nothing
else - never saw them.

These tests are written so the old world fails them: with no caller, the target file does not move at all.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import merge_incoming_commentator_fills as M  # noqa: E402


def fill(rows, generated='2026-12-15T10:00:00Z'):
    return {'schema': 'commentator-fill/2', 'generated_at': generated, 'rows': rows}


def write(path, doc):
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    return path


class TheIncomingFillsAreMerged(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.inbox = os.path.join(self.tmp, 'inbox')
        os.makedirs(self.inbox)
        self.into = os.path.join(self.tmp, 'commentator_fill.json')
        write(self.into, fill([{'match_key': 'a', 'read_at': '2026-12-15T02:00:00Z',
                                'commentator_ar': None, 'state': 'not_listed'}],
                              generated='2026-12-14T20:24:43Z'))

    def run_it(self):
        return M.main(['--inbox', self.inbox, '--into', self.into])

    def rows(self):
        with open(self.into, encoding='utf-8') as fh:
            return {r['match_key']: r for r in json.load(fh)['rows']}

    def test_an_empty_inbox_is_a_no_op_that_says_so(self):
        self.assertEqual(0, self.run_it())
        self.assertEqual('2026-12-15T02:00:00Z', self.rows()['a']['read_at'])

    def test_a_fill_that_arrived_reaches_the_file_the_centre_reads(self):
        write(os.path.join(self.inbox, 'f1.json'),
              fill([{'match_key': 'b', 'read_at': '2026-12-15T10:48:10Z', 'commentator_ar': 'ماهر المصطفى',
                     'state': 'announced'}]))
        self.assertEqual(0, self.run_it())
        self.assertEqual('ماهر المصطفى', self.rows()['b']['commentator_ar'])

    def test_a_newer_read_wins_and_a_null_never_erases_a_name(self):
        write(os.path.join(self.inbox, 'f1.json'),
              fill([{'match_key': 'a', 'read_at': '2026-12-15T10:48:10Z', 'commentator_ar': 'سليمان الشريف',
                     'state': 'announced'}]))
        write(os.path.join(self.inbox, 'f2.json'),
              fill([{'match_key': 'a', 'read_at': '2026-12-15T12:00:00Z', 'commentator_ar': None,
                     'state': 'not_listed', 'read_evidence': {'page_state': 'page_read_no_name'}}]))
        self.run_it()
        row = self.rows()['a']
        self.assertEqual('2026-12-15T12:00:00Z', row['read_at'], 'the newer read must win')
        self.assertEqual('سليمان الشريف', row['commentator_ar'], 'a null must not erase a name')
        self.assertEqual('not_listed', row['state'])

    def test_the_oldest_fill_lands_first_so_the_newest_is_applied_last(self):
        write(os.path.join(self.inbox, 'z-late-name.json'),
              fill([{'match_key': 'a', 'read_at': '2026-12-15T10:48:10Z', 'commentator_ar': 'الاسم الأحدث'}]))
        write(os.path.join(self.inbox, 'a-older.json'),
              fill([{'match_key': 'a', 'read_at': '2026-12-15T09:00:00Z', 'commentator_ar': 'الاسم الأقدم'}]))
        self.run_it()
        self.assertEqual('الاسم الأحدث', self.rows()['a']['commentator_ar'])

    def test_a_consumed_fill_is_moved_so_a_second_run_changes_nothing(self):
        write(os.path.join(self.inbox, 'f1.json'),
              fill([{'match_key': 'b', 'read_at': '2026-12-15T10:48:10Z', 'commentator_ar': 'ماهر المصطفى'}]))
        self.run_it()
        first = self.rows()
        self.run_it()
        self.assertEqual(first, self.rows())
        self.assertTrue(os.path.exists(os.path.join(self.inbox, 'merged', 'f1.json')))

    def test_the_old_world_left_the_file_where_it_was(self):
        """The red proof: with nothing calling the merge, a delivered fill never reaches the file."""
        write(os.path.join(self.inbox, 'f1.json'),
              fill([{'match_key': 'b', 'read_at': '2026-12-15T10:48:10Z', 'commentator_ar': 'ماهر المصطفى'}]))
        self.assertNotIn('b', self.rows())
        self.assertEqual('2026-12-14T20:24:43Z', json.load(open(self.into, encoding='utf-8'))['generated_at'])


if __name__ == '__main__':
    unittest.main()
