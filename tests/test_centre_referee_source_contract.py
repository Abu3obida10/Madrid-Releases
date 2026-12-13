import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_match_center as B


class RefereeSourceContract(unittest.TestCase):
    def test_named_page_and_legacy_unknown_are_counted_new_unknown_is_not_published(self):
        old = {'match_key': 'old', 'referee_ar': 'أحمد', 'referee_ar_provenance': {'source': 'old label'}}
        fresh = {'match_key': 'fresh', 'referee_ar': 'محمد', 'referee_ar_provenance': {
            'source': 'ysscores_ref', 'source_url': 'https://www.ysscores.com/ar/match/1/x',
            'read_at_utc': '2026-12-12T17:13:34Z'}}
        new = {'match_key': 'new', 'referee_ar': 'سامي', 'referee_latin': 'Sami',
               'referee_ar_provenance': {'source': 'label', 'read_at_utc': '2026-12-12T17:13:34Z'}}
        rows = [copy.deepcopy(old), fresh, new]
        doc = {'matches': rows}
        self.assertEqual(B.settle_referee_source_contract(doc, [old]), (1, 2))
        self.assertEqual((doc['referee_with_source'], doc['referee_total']), (1, 2))
        self.assertEqual(rows[0]['referee_ar'], old['referee_ar'])
        self.assertIsNone(rows[0]['referee_ar_provenance']['source'])
        self.assertNotIn('read_at_utc', rows[0]['referee_ar_provenance'])
        self.assertIsNone(new['referee_ar'])
        self.assertEqual(new['referee_dropped']['value'], 'سامي')
        self.assertEqual(new['referee_latin'], 'Sami')

    def test_same_legacy_can_survive_the_early_guard_but_generated_cannot(self):
        old = {'match_key': 'x', 'referee_ar': 'أحمد'}
        row = {'match_key': 'x', 'referee_ar': None, 'referee_ar_absent': B.REFEREE_ABSENT_REMOVED,
               'referee_dropped': {'value': 'أحمد', 'reason': B.REFEREE_ABSENT_REMOVED}}
        doc = {'matches': [row]}
        self.assertEqual(B.settle_referee_source_contract(doc, [old]), (0, 1))
        self.assertNotIn('referee_ar_absent', row)
        self.assertEqual(row['referee_ar_witness'], 'unknown')
        self.assertEqual(B.settle_referee_source_contract(doc, [dict(old, referee_generated_kept=True)]), (0, 0))

    def test_a_banned_link_or_review_is_not_a_source_page_read(self):
        p = {'source': 'source', 'source_url': 'https://www.ysscores.com/ar/match/1/x',
             'read_at_utc': '2026-12-12T17:13:34Z'}
        self.assertTrue(B.referee_has_page_source(p))
        for bad in (dict(p, source_url='https://www.fotmob.com/match/1'),
                    dict(p, read_at_utc='2026-12-12'), dict(p, source=None),
                    dict(p, name_ar_source='reviewed_transliteration')):
            self.assertFalse(B.referee_has_page_source(bad), bad)
