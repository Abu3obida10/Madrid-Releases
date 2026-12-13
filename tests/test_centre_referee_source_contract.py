import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_match_center as B


class RefereeSourceContract(unittest.TestCase):
    # Owner 2026-12-13 (parent): the shipped policy has no banned host. The mechanism is tested here with a host
    # armed for the length of the test, so the scrub and the assert stay exercised and the day a host has to be
    # refused again is not the day this code is first run.
    def setUp(self):
        import publish_guard as _pg
        self._shipped_hosts = _pg.BANNED_HOSTS
        _pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        import publish_guard as _pg
        _pg.BANNED_HOSTS = self._shipped_hosts

    def test_named_page_and_legacy_unknown_are_counted_new_unknown_is_not_published(self):
        old = {'match_key': 'old', 'referee_ar': 'أحمد', 'referee_ar_provenance': {'source': 'old label'}}
        fresh = {'match_key': 'fresh', 'referee_ar': 'محمد', 'referee_ar_provenance': {
            'source': 'ysscores_ref', 'source_url': 'https://www.ysscores.com/ar/match/1/x',
            'read_at_utc': '2026-12-12T17:13:34Z'}}
        new = {'match_key': 'new', 'referee_ar': 'سامي', 'referee_latin': 'Sami',
               'referee_ar_provenance': {'source': 'label', 'read_at_utc': '2026-12-12T17:13:34Z'}}
        rows = [copy.deepcopy(old), fresh, new]
        doc = {'matches': rows}
        # 2026-12-13 (parent 04:21): this read `doc['referee_with_source']` and `doc['referee_total']`, and both were
        # REMOVED ON PURPOSE by the same commit that wrote this line's subject: `referee_with_source` counted a row
        # that carries a provenance *object*, and a provenance naming `live_lane` is a lane, not a source, so 312 was
        # never the number of names with a source; `referee_total` counted names while the side file counted all 806
        # rows under the same word. Two names for two numbers is a wrong number reaching the card. The function
        # returns the pair now, and the writer publishes four counters that each say what they measure
        # (`referee_name_without_source`, `referee_name_no_provenance`, `referee_name_conflicts_with_source`,
        # `referee_name_latin_only`). This test reads the return value, and asserts the removed keys stay gone so the
        # old shape cannot creep back.
        self.assertEqual(B.settle_referee_source_contract(doc, [old]), (1, 2))
        self.assertNotIn('referee_with_source', doc)
        self.assertNotIn('referee_total', doc)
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
