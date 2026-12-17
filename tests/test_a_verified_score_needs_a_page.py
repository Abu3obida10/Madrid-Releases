#!/usr/bin/env python3
"""`score_verified: true` on a row with no page behind it is a claim nobody can check.

Owner 2026-12-17 (parent 20:30 Cairo): "الصف اللي score_verified: true و score_read_url: None بيدّعي تحقق مش موجود - يا
يتكتب عليه إنه غير متحقق، يا يتقارن." Measured the same evening: USA x Jamaica (2026-12-13|20:30|ys:6713|ys:5806)
carried `score_verified: true`, `score 0-0` from `live-lane/unstated` and no page at all, while US Soccer's own recap
says 4-0.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B


def row(**kw):
    r = {'match_key': '2026-12-13|20:30|ys:6713|ys:5806', 'score_home': 0, 'score_away': 0,
         'score': {'home': 0, 'away': 0, 'source': 'live-lane/unstated'},
         'score_source_state': 'sourced'}
    r.update(kw)
    return r


class AClaimedVerificationNeedsAPage(unittest.TestCase):
    def test_sourced_with_no_page_is_published_unproven(self):
        r = row()
        B.mark_an_unverified_score_in_the_centre([r])
        self.assertFalse(r['score_verified'])
        self.assertEqual(r['score_unproven']['state'], 'sourced_without_a_page')
        self.assertEqual(r['score_note_ar'], 'النتيجة مش مؤكدة')

    def test_a_score_read_url_is_the_page(self):
        r = row(score_read_url='https://example.invalid/page')
        B.mark_an_unverified_score_in_the_centre([r])
        self.assertTrue(r['score_verified'])
        self.assertNotIn('score_unproven', r)

    def test_the_corrections_page_counts_too(self):
        r = row(source_url='https://www.ussoccer.com/stories/x')
        B.mark_an_unverified_score_in_the_centre([r])
        self.assertTrue(r['score_verified'])

    def test_the_score_blocks_own_page_counts_too(self):
        r = row(score={'home': 4, 'away': 0, 'source': 'ussoccer.com', 'verified_url': 'https://www.ussoccer.com/x'})
        B.mark_an_unverified_score_in_the_centre([r])
        self.assertTrue(r['score_verified'])


class TheCheckHasSomewhereToPutAFinding(unittest.TestCase):
    def setUp(self):
        import score_check_became_corrections as C
        self.C = C

    def test_an_uncovered_differ_is_queued_and_a_covered_one_is_not(self):
        check = {'date': '2026-12-17', 'checked_utc': '2026-12-17T00:01:19Z', 'unmatched': 113,
                 'differ': [{'match_key': 'A', 'product': [0, 1], 'source': [2.0, 0.0], 'game_id': 4828859,
                             'minutes_off': 0},
                            {'match_key': 'B', 'product': [5, 2], 'source': [4.0, 2.0], 'game_id': 4755317,
                             'minutes_off': 0}]}
        queued = self.C.rows_to_queue(check, {'A'})
        self.assertEqual([q['match_key'] for q in queued], ['B'])
        self.assertEqual(queued[0]['source'], [4.0, 2.0])
        self.assertIn('a page that states the source score', queued[0]['needs'])

    def test_the_queue_is_written_where_the_next_reader_looks(self):
        import json
        import tempfile
        check = {'date': '2026-12-17', 'checked_utc': 'x', 'unmatched': 0,
                 'differ': [{'match_key': 'A', 'product': [0, 1], 'source': [2.0, 0.0], 'game_id': 1}]}
        with tempfile.TemporaryDirectory() as td:
            cp = os.path.join(td, 'check-2026-12-17.json')
            out = os.path.join(td, 'pending.json')
            with open(cp, 'w', encoding='utf-8') as fh:
                json.dump(check, fh)
            self.C.main(['--check', cp, '--out', out, '--json'])
            with open(out, encoding='utf-8') as fh:
                doc = json.load(fh)
            self.assertEqual(doc['schema'], 'score-corrections-pending/1')
            self.assertEqual(doc['counts']['queued'], 1)
            self.assertEqual(doc['rows'][0]['game_id'], 1)


if __name__ == '__main__':
    unittest.main()
