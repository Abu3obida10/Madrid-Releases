"""A row held because "two ids disagree" is re-checked when one of them was never an id.

"صف محجوز بسبب «اتنين id مختلفين» يتفحص تاني بعد فلتر الـteam id — لو فضل واحد ياخد
الـid، ولو فضل اتنين حقيقيين يفضل محجوز". And every row whose hold is lifted writes down why, so nobody has to trust
that a warning went away for a good reason.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as S  # noqa: E402

KEY = '2026-12-08|11:00|ys:101646|ys:1034621'
HELD = ('held for review at 2026-12-08T17:31:04Z: the repo carries two different match ids for this fixture - '
        'match_live.json says 101646, match_live.json says 18883390 - and this job does not choose between them')


def doc_with(note=HELD, state='needs_review', key=KEY):
    return {'rows': [{'match_key': key, 'scorers_state': state, 'note': note, 'scorers': [],
                      'home_slug': 'ys:101646', 'away_slug': 'ys:1034621'}]}


class AFalseConflictIsNotAConflict(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, name, payload):
        with open(os.path.join(self.root, name), 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)

    def test_one_real_id_left_reopens_the_row_and_writes_down_why(self):
        self.write('match_live.json', {'block': [{'match_key': KEY, 'ys_match_id': '101646'}]})
        self.write('match_center.json', {'matches': [{'match_key': KEY, 'ys_match_id': '18883390'}]})
        out, counts = S.reopen_false_id_conflicts(doc_with(), root=self.root, pages={})
        row = out['rows'][0]
        self.assertEqual(counts['reopened'], 1)
        self.assertEqual(row['scorers_state'], 'not_parsed')
        self.assertEqual(row['ys_match_id'], '18883390')
        rec = row['id_conflict_resolved']
        self.assertEqual(rec['kept'], '18883390')
        self.assertEqual(rec['dropped'], ['101646', '1034621'])
        self.assertIn('team id', rec['reason'])
        self.assertIn('reopened', row['note'])

    def test_two_real_ids_keep_the_row_held(self):
        self.write('match_live.json', {'block': [{'match_key': KEY, 'ys_match_id': '11111111'}]})
        self.write('match_center.json', {'matches': [{'match_key': KEY, 'ys_match_id': '22222222'}]})
        out, counts = S.reopen_false_id_conflicts(doc_with(), root=self.root, pages={})
        row = out['rows'][0]
        self.assertEqual(counts['still_conflicting'], 1)
        self.assertEqual(row['scorers_state'], 'needs_review')
        self.assertNotIn('id_conflict_resolved', row)
        self.assertEqual(row['note'], HELD)

    def test_a_hold_for_any_other_reason_is_never_touched(self):
        other = 'held for review at 2026-12-09T21:33:38Z: the page lists 0 home and 2 away goals against a 2-2 score'
        out, counts = S.reopen_false_id_conflicts(doc_with(note=other), root=self.root, pages={})
        self.assertEqual(counts, {'reopened': 0, 'still_conflicting': 0, 'no_id_left': 0})
        self.assertEqual(out['rows'][0]['note'], other)
        self.assertEqual(out['rows'][0]['scorers_state'], 'needs_review')

    def test_no_candidate_left_keeps_the_row_held(self):
        out, counts = S.reopen_false_id_conflicts(doc_with(), root=self.root, pages={})
        self.assertEqual(counts['no_id_left'], 1)
        self.assertEqual(out['rows'][0]['scorers_state'], 'needs_review')


if __name__ == '__main__':
    unittest.main()
