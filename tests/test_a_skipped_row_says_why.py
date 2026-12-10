#!/usr/bin/env python3
"""A skipped row says why it was skipped, and the reasons are counted apart.

2026-12-10: `counts.skipped` was one number over four different facts - a fixture that already carries a score is
finished, one whose kickoff is still in the future is not due, one with no kickoff cannot be read at all, and one
that is postponed is void. 699 on the served centre read as "699 fixtures were looked at and skipped", which is a
number about the tool, not about the work. And the free-text reasons a run gathered lived in the console and
nowhere in the file, so a reader of `data/score_backfill.json` could not tell which fixture was skipped for what.

The contract these tests hold:
  * every skipped row carries the sentence it was skipped for and a code that can be counted;
  * the codes sum to the total - a split that does not add up is a second lie;
  * a row that stays open carries its own reasons and codes, so "tried and could not" is never counted with
    "nothing to do";
  * the report prints the reason, not `None`.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('backfill_scores', os.path.join(ROOT, 'scripts',
                                                                                'backfill_scores.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

NOW = B.parse_iso('2026-12-10T00:00:00Z')


def row(**kw):
    r = {'match_key': '2026-12-09|19:00|ys:1|ys:2', 'kickoff_utc': '2026-12-09T17:00:00Z', 'status': 'finished',
         'score': None, 'home_ar': 'أ', 'away_ar': 'ب', 'competition_ar': 'دوري'}
    r.update(kw)
    return r


class ASkippedRowSaysWhy(unittest.TestCase):
    def test_a_row_that_already_has_a_score_is_counted_as_finished(self):
        r = row(score={'home': 1, 'away': 0})
        cands, skipped = B.select([r], NOW)
        self.assertEqual(cands, [])
        self.assertEqual(skipped[0]['reason'], 'already has a score')
        self.assertEqual(skipped[0]['reason_code'], 'already_has_a_score')

    def test_a_future_kickoff_is_not_due_not_finished(self):
        cands, skipped = B.select([row(kickoff_utc='2026-12-11T17:00:00Z')], NOW)
        self.assertEqual(skipped[0]['reason_code'], 'not_yet_played')

    def test_a_row_with_no_kickoff_cannot_be_read(self):
        cands, skipped = B.select([row(kickoff_utc=None)], NOW)
        self.assertEqual(skipped[0]['reason_code'], 'no_kickoff')

    def test_a_void_fixture_is_its_own_code(self):
        cands, skipped = B.select([row(status='postponed')], NOW)
        self.assertEqual(skipped[0]['reason_code'], 'void')
        self.assertIn('postponed', skipped[0]['reason'])

    def test_every_code_is_in_the_vocabulary(self):
        for kw in ({'score': {'home': 0, 'away': 0}}, {'kickoff_utc': '2026-12-11T17:00:00Z'},
                   {'kickoff_utc': None}, {'status': 'cancelled'}):
            _, skipped = B.select([row(**kw)], NOW)
            self.assertIn(skipped[0]['reason_code'], B.SKIP_CODES,
                          'a code nobody defined cannot be explained in the report')


class TheSplitAddsUp(unittest.TestCase):
    def test_the_codes_sum_to_the_total(self):
        rows = [row(), row(score={'home': 2, 'away': 2}), row(kickoff_utc='2026-12-11T17:00:00Z'),
                row(kickoff_utc=None), row(status='abandoned')]
        cands, skipped = B.select(rows, NOW)
        self.assertEqual(len(cands), 1)
        self.assertEqual(sum(B._tally(skipped, 'reason_code').values()), len(skipped),
                         'a split that does not add up to the total is a second lie')

    def test_a_tally_counts_a_list_of_codes_once_per_code(self):
        entries = [{'reason_codes': ['a', 'b']}, {'reason_codes': ['a']}, {'reason_codes': []}, {}]
        self.assertEqual(B._tally(entries, 'reason_codes'), {'a': 2, 'b': 1})


class AnOpenRowIsNotASkippedRow(unittest.TestCase):
    def test_the_two_lists_are_told_apart(self):
        src = open(os.path.join(ROOT, 'scripts', 'backfill_scores.py'), encoding='utf-8').read()
        self.assertIn("'skipped_by_reason'", src)
        self.assertIn("'open_by_reason'", src)
        # an open row keeps its sentences and its codes: 'tried and could not' must never be counted with
        # 'nothing to do'
        self.assertIn("'reason_codes': [x['code'] for x in seen]", src)


class TheReportPrintsTheReason(unittest.TestCase):
    def out(self, **kw):
        o = {'centre_source': 'x', 'centre_updated_at': '2026-12-10T00:00:00Z',
             'generated_at': '2026-12-10T01:00:00Z', 'rows': {}, 'competitions': [],
             'counts': {'skipped': 2, 'skipped_by_reason': {'not_yet_played': 1, 'already_has_a_score': 1},
                        'open_by_reason': {'sources_disagree': 1}},
             'open': [{'match_key': 'k1', 'reason': 'sources disagree: filgoal 1-0; ysscores 0-0',
                       'reason_codes': ['sources_disagree'], 'competition_ar': 'دوري'}]}
        o.update(kw)
        return o

    def test_the_skipped_split_and_the_open_reason_are_both_printed(self):
        md = B.report_md(self.out(), [], NOW)
        self.assertIn('`not_yet_played` - 1', md)
        self.assertIn('`already_has_a_score` - 1', md)
        self.assertIn('`sources_disagree` - 1', md)
        self.assertIn('sources disagree: filgoal 1-0; ysscores 0-0', md)
        self.assertNotIn('None', md, 'the old report printed None where the reason should be')


if __name__ == '__main__':
    unittest.main()
