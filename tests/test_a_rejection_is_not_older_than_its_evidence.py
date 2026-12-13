#!/usr/bin/env python3
"""A newer confirming read wins over an older rejection, and a rejection that stands carries its recheck date."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load('guard_rejection', os.path.join(HERE, '..', 'scripts', 'check_a_rejection_is_not_older_than_its_evidence.py'))


class TheSettle(unittest.TestCase):

    def setUp(self):
        import build_match_center as b
        self.b = b

    def _rows(self, name='أيمن الكاشف'):
        return [{'match_key': 'k1', 'commentator_ar': name, 'commentator_state': 'announced'}]

    def _review(self, evidence='2026-12-12T12:07:42Z'):
        return {'k1': {'reason': 'unverified_on_own_source', 'evidence_read_at': evidence,
                       'evidence_url': 'https://www.filgoal.com/matches/1', 'page_state': 'page_read_no_name'}}

    def _fill(self, read='2026-12-13T18:45:39Z', name='أيمن الكاشف', page='https://www.ysscores.com/ar/match/1/x'):
        return {'k1': {'read_at': read, 'name': name, 'page_url': page, 'sources': ['ysscores']}}

    def test_a_newer_confirming_read_puts_the_name_back(self):
        rows = self._rows()
        self.b.settle_commentator_against_its_own_page(rows, self._review(), self._fill())
        self.assertEqual(rows[0]['commentator_ar'], 'أيمن الكاشف')
        self.assertTrue(rows[0]['commentator_recheck']['restored'])

    def test_an_older_read_does_not_put_it_back(self):
        rows = self._rows()
        self.b.settle_commentator_against_its_own_page(rows, self._review(), self._fill(read='2026-12-11T00:00:00Z'))
        self.assertIsNone(rows[0]['commentator_ar'])
        self.assertFalse(rows[0]['commentator_recheck']['restored'])

    def test_a_newer_read_naming_someone_else_does_not_restore(self):
        rows = self._rows()
        self.b.settle_commentator_against_its_own_page(rows, self._review(), self._fill(name='اسم تاني'))
        self.assertIsNone(rows[0]['commentator_ar'])

    def test_a_decision_with_no_date_is_not_applied(self):
        rows = self._rows()
        self.b.settle_commentator_against_its_own_page(rows, {'k1': {'reason': 'unverified_on_own_source'}},
                                                       self._fill())
        self.assertEqual(rows[0]['commentator_ar'], 'أيمن الكاشف')

    def test_a_rejection_that_stands_records_its_recheck(self):
        rows = self._rows()
        self.b.settle_commentator_against_its_own_page(rows, self._review(), self._fill(read='2026-12-11T00:00:00Z'))
        self.assertEqual(rows[0]['commentator_replaced']['rechecked_at'], '2026-12-11T00:00:00Z')


class TheGuard(unittest.TestCase):

    def test_a_restored_row_with_no_name_is_named(self):
        doc = {'matches': [{'match_key': 'k1', 'commentator_ar': None,
                            'commentator_recheck': {'restored': True, 'read_at': '2026-12-13T18:45:39Z'}}]}
        self.assertIn('k1', guard.check(doc))

    def test_an_unrechecked_rejection_is_named(self):
        doc = {'matches': [{'match_key': 'k2',
                            'commentator_replaced': {'reason': 'unverified_on_own_source',
                                                     'evidence_read_at': '2026-12-11T00:00:00Z'}}]}
        self.assertIn('k2', guard.check(doc))

    def test_a_rechecked_rejection_passes(self):
        doc = {'matches': [{'match_key': 'k3',
                            'commentator_replaced': {'reason': 'unverified_on_own_source',
                                                     'evidence_read_at': '2026-12-11T00:00:00Z'},
                            'commentator_recheck': {'restored': False, 'read_at': '2026-12-13T18:45:39Z'}}]}
        self.assertIsNone(guard.check(doc))


if __name__ == '__main__':
    unittest.main()
