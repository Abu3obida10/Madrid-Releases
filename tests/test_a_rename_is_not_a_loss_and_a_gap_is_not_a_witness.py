"""A rename is not a loss, a gap is not a witness, and neither is a zero.

Owner 2026-12-19 (parent 17:25 Cairo), two asks in one place:
  * «`score_365_folded` اتغيّر اسمه لـ`score_365_folded_not_the_match_score` ... الحارس بيقيس اسم مش موجود. اقبل الاسمين
    ... وسجّل أي اسم حقل مش لاقيه كـ`field_absent` صريح، مش صفر.»
  * «`none` معناها «محدش شهد» ودي حقيقة؛ الغياب مش حقيقة. لو الحقل مش موجود، مايتكتبش `none` — يتكتب `unset`.»

Measured on the served tree at 15:23Z: `score_365_folded` present 0 of 91 rows against 39 in the baseline while
`score_365_folded_not_the_match_score` carried 89 - and 46 of match_center's 440 `none` rows had no `state` at all.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import published_state as P  # noqa: E402
import validate_feeds as V  # noqa: E402


def _res(fields, content_fields=None, rows=('a', 'b')):
    return {'file': 'live_ticks.json', 'status': 'ok', 'records': 91, 'complete': 89, 'partial': 2, 'empty': 0,
            'fields': fields, 'content_fields': content_fields or {},
            'sets': {'rows': list(rows)}, 'errors': [], 'warnings': [], 'metrics': {},
            'content_records': 91, 'coverage_records': 91, 'complete_ratio': 0.97}


def _base(fields, content_fields=None, rows=('a', 'b')):
    return {'records': 39, 'fields': fields, 'content_fields': content_fields or {},
            'sets': {'rows': list(rows)}, 'content_records': 39, 'complete_ratio': 1.0}


class ARenameIsNotALoss(unittest.TestCase):
    def test_the_old_and_the_new_name_are_both_declared(self):
        spec = V.SPECS['live_ticks.json']
        self.assertIn('score_365_folded', spec['key_fields'])
        self.assertIn('score_365_folded_not_the_match_score', spec['key_fields'])

    def test_the_count_is_taken_from_the_name_the_file_carries(self):
        res = _res({'score_365_folded': {'present': 0, 'ratio': 0.0},
                    'score_365_folded_not_the_match_score': {'present': 89, 'ratio': 0.978}},
                   {'score_365_folded': 0, 'score_365_folded_not_the_match_score': 89})
        verdict = V.check_regression(res, _base({'score_365_folded': {'present': 39, 'ratio': 1.0}},
                                                {'score_365_folded': 39}), 0.0, 0, 1)
        self.assertEqual([r['check'] for r in verdict['regressions']], [])
        self.assertIn('field_renamed', [r['check'] for r in verdict['reports']])

    def test_a_name_under_neither_spelling_is_absent_not_zero(self):
        res = _res({'events': {'present': 78, 'ratio': 0.857}})
        verdict = V.check_regression(res, _base({'score_365_folded': {'present': 39, 'ratio': 1.0}}), 0.0, 0, 1)
        self.assertIn('field_absent', [r['check'] for r in verdict['reports']])
        absent = [r for r in verdict['reports'] if r['check'] == 'field_absent'][0]
        self.assertIn('39', absent['detail'])
        self.assertEqual([r['check'] for r in verdict['regressions']], [])


class AGapIsNotAWitness(unittest.TestCase):
    def test_a_fixture_that_has_not_started_has_no_witness_and_that_is_a_fact(self):
        row = P.shape_row({'match_key': 'k', 'state': 'not_started'})
        self.assertEqual(row['provenance_state'], 'none')

    def test_a_state_word_nobody_registered_is_unset_not_none(self):
        for state in ('feed_only', 'unknown', '', None):
            row = P.shape_row({'match_key': 'k', 'state': state} if state is not None else {'match_key': 'k'})
            self.assertEqual(row['provenance_state'], 'unset', state)

    def test_the_stats_row_follows_the_same_rule(self):
        self.assertEqual(P.shape_stats_row({'match_key': 'k', 'state': 'not_read'})['provenance_state'], 'none')
        self.assertEqual(P.shape_stats_row({'match_key': 'k', 'state': 'live'})['provenance_state'], 'unset')

    def test_unset_is_in_the_vocabulary_so_the_shape_check_accepts_it(self):
        self.assertIn('unset', P.PROVENANCE)

    def test_the_gate_counts_the_two_apart(self):
        res = {'errors': [], 'warnings': [], 'metrics': []}
        rows = [('a', {'provenance_state': 'none'}), ('b', {'provenance_state': 'unset'}),
                ('c', {'provenance_state': 'unset'})]
        V.check_text_hygiene(res, rows, V.SPECS['match_center.json'])
        got = {w['check']: w['count'] for w in res['warnings'] if w['check'].startswith('provenance')}
        self.assertEqual(got, {'provenance_none_n': 1, 'provenance_unset_n': 2})
        self.assertEqual([e for e in res['errors'] if e['check'] == 'placeholder'], [])


if __name__ == '__main__':
    unittest.main()
