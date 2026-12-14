"""`score_was` is a claim that the score moved. When it did not move, the row must not say it did.

Owner 2026-12-15 01:31 Cairo: "`score_was` اللي بيساوي النتيجة المنشورة علامة كدابة: التطبيق بيقراها كأن النتيجة
اتغيّرت، فالصف يهتز ويبان إنه اتحدّث وهو ماحصلش حاجة." Measured on the served centre at 2026-12-14T23:22:21Z with
jq over the key: 61 rows carried `score_was` and 59 of them held the same numbers as `score`.

The rule the tests below hold to: `score_was` survives only when it differs from `score`; `score` itself is never
rewritten; `score_note_ar` is a different mark and is not touched.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


def row(was, now, **extra):
    r = {'match_key': 'k',
         'score': {'home': now[0], 'away': now[1], 'source': 'live-lane/365scores'},
         'score_was': {'home': was[0], 'away': was[1], 'source': 'live-lane/365scores'}}
    r.update(extra)
    return r


class ScoreWasSaysTheScoreMoved(unittest.TestCase):
    def test_a_score_that_did_not_move_loses_its_score_was(self):
        rows = [row((0, 1), (0, 1))]
        cleared, kept = b.clear_a_score_that_did_not_change(rows)
        self.assertEqual((cleared, kept), (1, 0))
        self.assertIsNone(rows[0]['score_was'])

    def test_a_score_that_really_moved_keeps_its_score_was(self):
        rows = [row((0, 0), (4, 2))]
        cleared, kept = b.clear_a_score_that_did_not_change(rows)
        self.assertEqual((cleared, kept), (0, 1))
        self.assertEqual(rows[0]['score_was'], {'home': 0, 'away': 0, 'source': 'live-lane/365scores'})

    def test_the_published_score_is_never_rewritten(self):
        rows = [row((0, 1), (0, 1)), row((1, 1), (1, 3))]
        before = [dict(r['score']) for r in rows]
        b.clear_a_score_that_did_not_change(rows)
        self.assertEqual([r['score'] for r in rows], before)

    def test_the_score_note_is_a_different_mark_and_is_left_alone(self):
        rows = [row((0, 1), (0, 1), score_note_ar='النتيجة مش مؤكدة', score_verified=False)]
        b.clear_a_score_that_did_not_change(rows)
        self.assertIsNone(rows[0]['score_was'])
        self.assertEqual(rows[0]['score_note_ar'], 'النتيجة مش مؤكدة')
        self.assertIs(rows[0]['score_verified'], False)

    def test_a_row_with_no_score_was_is_not_counted(self):
        rows = [{'match_key': 'k', 'score': {'home': 1, 'away': 0}}]
        self.assertEqual(b.clear_a_score_that_did_not_change(rows), (0, 0))

    def test_a_row_with_no_published_score_keeps_its_record_instead_of_calling_it_a_non_move(self):
        rows = [{'match_key': 'k', 'score': {'home': None, 'away': None},
                 'score_was': {'home': 1, 'away': 0}}]
        cleared, kept = b.clear_a_score_that_did_not_change(rows)
        self.assertEqual((cleared, kept), (0, 1))
        self.assertEqual(rows[0]['score_was'], {'home': 1, 'away': 0})

    def test_a_cleared_row_is_not_treated_as_a_move_on_the_next_build(self):
        rows = [row((0, 1), (0, 1))]
        b.clear_a_score_that_did_not_change(rows)
        # second build, same numbers: nothing left to clear, and nothing put back
        self.assertEqual(b.clear_a_score_that_did_not_change(rows), (0, 0))
        self.assertIsNone(rows[0]['score_was'])

    def test_zero_zero_that_did_not_move_is_cleared_too(self):
        # a 0-0 is a score like any other; `is not None` must not be read as `truthy`
        rows = [row((0, 0), (0, 0))]
        self.assertEqual(b.clear_a_score_that_did_not_change(rows), (1, 0))
        self.assertIsNone(rows[0]['score_was'])


if __name__ == '__main__':
    unittest.main()
