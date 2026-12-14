"""A row the scope fence deletes is written down, committed, and says why and where it came from.

`match_scorers.json` lost 139 rows at 23:51Z when the 34-competition fence landed, and
`data/scope_dropped_scorers.json` - the file that names every one of them - was written in the runner and thrown away,
because the lane's commit step staged `match_scorers.json state.json` only. A decision that cannot be read back is not
a record. These tests hold the two halves: the lane commits the file, and every row in it carries the match, the
competition and the reason.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_scorers as B  # noqa: E402

WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-match-scorers.yml')


class TheLaneCommitsTheRecord(unittest.TestCase):
    def test_the_dropped_rows_file_is_staged_by_the_commit_step(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn('data/scope_dropped_scorers.json', text,
                      'the record of the deleted rows is written but never committed')
        staged = [line for line in text.splitlines()
                  if 'git add' in line and 'scope_dropped_scorers.json' in line]
        self.assertTrue(staged, 'no git add line stages the record')
        # it is absent on a run that deleted nothing, and `set -euo pipefail` would kill the step on a bare add
        self.assertIn('-f data/scope_dropped_scorers.json', staged[0],
                      'a missing record file would fail the commit step instead of being skipped')


class EveryDroppedRowSaysWhy(unittest.TestCase):
    def setUp(self):
        # the writer defaults to data/scope_dropped_scorers.json in the repo; a test never writes the repo
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.record = os.path.join(self.dir, 'scope_dropped_scorers.json')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def doc(self):
        return {'rows': [
            {'match_key': '2026-12-01|18:00|ys:1|ys:2', 'competition': 'الدوري الهولندي'},
            {'match_key': '2026-12-01|20:00|ys:3|ys:4', 'competition': 'الدوري المصري'},
            {'match_key': '2026-12-01|22:00|ys:5|ys:8633', 'competition': 'كأس ملك إسبانيا'},
        ]}

    def test_a_hidden_competition_is_dropped_and_named(self):
        dropped = B.drop_out_of_scope_rows(self.doc(), shown={'الدوري المصري'}, fav_ids={'ys:8633'},
                                           hidden={'الدوري الهولندي'}, path=self.record)
        self.assertEqual([d['match_key'] for d in dropped], ['2026-12-01|18:00|ys:1|ys:2'])
        row = dropped[0]
        self.assertEqual(row['reason'], 'out_of_scope_34')
        self.assertEqual(row['competition'], 'الدوري الهولندي')
        self.assertTrue(row.get('at_utc'))

    def test_a_favourite_club_is_never_dropped(self):
        dropped = B.drop_out_of_scope_rows(self.doc(), shown={'الدوري المصري'}, fav_ids={'ys:8633'},
                                           hidden={'الدوري الهولندي', 'كأس ملك إسبانيا'}, path=self.record)
        self.assertEqual([d['match_key'] for d in dropped], ['2026-12-01|18:00|ys:1|ys:2'],
                         'a Real Madrid row was deleted for being outside the 34')

    def test_an_unclassified_competition_is_kept_and_flagged(self):
        dropped = B.drop_out_of_scope_rows(self.doc(), shown={'الدوري المصري'}, fav_ids=set(),
                                           hidden={'الدوري الهولندي'}, path=self.record)
        self.assertEqual([d['match_key'] for d in dropped], ['2026-12-01|18:00|ys:1|ys:2'],
                         'a string the alias table never classified was deleted instead of flagged')


if __name__ == '__main__':
    unittest.main()
