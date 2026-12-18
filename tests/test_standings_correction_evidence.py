import copy
import unittest

from tests.test_a_shorter_form_is_held_not_refused import B
from standings_corrections import verified_corrections

SOURCE = B.STANDINGS % '559'


def make(corrected):
    at = '2026-12-18T08:30:00Z' if corrected else '2026-12-17T10:47:08Z'
    a = {'name_ar': 'المجموعة أ', 'rows': [dict(source_competitor_id='123', goals_for=106, goals_against=106)]}
    team = dict(source_competitor_id='8317', goals_for=109 if corrected else 97,
                goals_against=109 if corrected else 107, won=2, drawn=1, points=7 if corrected else 8)
    b = {'name_ar': 'المجموعة ب', 'rows': [team]}
    if not corrected:
        b['goals_unbalanced'] = dict(goals_for=97, goals_against=107, difference=-10,
            all_tables_goals_for=203, all_tables_goals_against=213, balances_across_tables=False, why='old diagnosis')
        team.update(points_unexplained=True, points_unexplained_gap=-1, points_unexplained_note='old diagnosis')
    return {'competitions': {'الدوري الليبي': {'competition_id': '559', 'source_url': SOURCE, 'fetched_at': at,
        'published_table': {'published_from': 'source_response', 'source_url': SOURCE, 'read_at': at},
        'tables': [a, b]}}}


class StandingsCorrectionEvidence(unittest.TestCase):
    def test_only_exact_diagnostics_are_corrected_with_measurement(self):
        recs = verified_corrections(make(False), make(True))
        self.assertEqual(10, len(recs))
        for record in recs:
            self.assertEqual('corrected', record['kind'])
            self.assertIsNotNone(record['old_value'])
            self.assertIsNone(record['new_value'])
            self.assertEqual(SOURCE, record['source'])
            self.assertEqual('2026-12-18T08:30:00Z', record['read_at'])
            self.assertTrue(record['replacement_measurement'])

    def test_correction_refused_if_the_source_or_fresh_measurement_cannot_prove_it(self):
        for key, value in [('source_url', 'https://other.test/'), ('fetched_at', '2026-12-17T10:47:08Z')]:
            with self.subTest(key=key):
                new = make(True)
                new['competitions']['الدوري الليبي'][key] = value
                self.assertEqual([], verified_corrections(make(False), new))
        new = make(True)
        row = new['competitions']['الدوري الليبي']['tables'][1]['rows'][0]
        for key, value in [('points', 6), ('source_competitor_id', 'wrong'), ('goals_for', 110)]:
            with self.subTest(key=key):
                wrong = copy.deepcopy(new)
                wrong['competitions']['الدوري الليبي']['tables'][1]['rows'][0][key] = value
                self.assertEqual([], verified_corrections(make(False), wrong))
