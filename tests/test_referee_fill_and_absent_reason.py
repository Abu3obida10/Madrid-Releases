"""The two lanes that make a blank readable: a referee with the page it came from, and a reason for no commentator.

The limits under test are the ones the owner set: a referee is never replaced once it is there, a Latin string
never lands in an Arabic field, and a reason is never written beside a name.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

REF = {
    'match_key': '2026-12-08|19:45|ys:9841|ys:8451',
    'referee_ar': 'لويس سميث',
    'referee_provenance': {'source': 'ysscores_match_page',
                           'source_label': 'ysscores match-info-referees block',
                           'referee_id_ys': '1609665',
                           'source_url': 'https://www.ysscores.com/ar/match/5836989/Wrexham-AFC-vs-Charlton-Athletic',
                           'read_at_utc': '2026-12-08T06:05:09Z'},
}
ABSENT = {
    'match_key': '2026-12-08|19:45|ys:9841|ys:8451',
    'reason': 'page_has_no_broadcast_block',
    'provenance': {'source': 'ysscores_match_page',
                   'source_url': 'https://www.ysscores.com/ar/match/5836989/Wrexham-AFC-vs-Charlton-Athletic',
                   'read_at_utc': '2026-12-08T06:05:09Z'},
}


class RefereeFillTest(unittest.TestCase):
    def test_fills_an_empty_referee_with_its_page_and_id(self):
        rec = {'match_key': REF['match_key'], 'referee_ar': None}
        self.assertEqual(B.apply_referee_fill(rec, REF), 1)
        self.assertEqual(rec['referee_ar'], 'لويس سميث')
        prov = rec['referee_ar_provenance']
        self.assertEqual(prov['source'], 'ysscores_match_page')
        self.assertEqual(prov['referee_id_ys'], '1609665')
        self.assertEqual(prov['source_url'], REF['referee_provenance']['source_url'])
        self.assertEqual(prov['read_at_utc'], '2026-12-08T06:05:09Z')

    def test_never_replaces_a_referee_that_is_already_there(self):
        rec = {'match_key': REF['match_key'], 'referee_ar': 'حكم تاني'}
        self.assertEqual(B.apply_referee_fill(rec, REF), 0)
        self.assertEqual(rec['referee_ar'], 'حكم تاني')
        self.assertNotIn('referee_ar_provenance', rec)

    def test_refuses_a_latin_name(self):
        rec = {'match_key': REF['match_key'], 'referee_ar': None}
        bad = dict(REF, referee_ar='Lewis Smith')
        self.assertEqual(B.apply_referee_fill(rec, bad), 0)
        self.assertIsNone(rec['referee_ar'])
        self.assertNotIn('referee_ar_provenance', rec)

    def test_no_row_means_no_write(self):
        rec = {'match_key': 'other', 'referee_ar': None}
        self.assertEqual(B.apply_referee_fill(rec, None), 0)
        self.assertIsNone(rec['referee_ar'])


class AbsentReasonTest(unittest.TestCase):
    def test_writes_the_reason_when_there_is_no_commentator(self):
        rec = {'match_key': ABSENT['match_key'], 'commentator_ar': None}
        self.assertEqual(B.apply_commentator_absent(rec, ABSENT), 1)
        self.assertEqual(rec['commentator_absent_reason'], 'page_has_no_broadcast_block')
        self.assertEqual(rec['commentator_absent_provenance']['source_url'],
                         ABSENT['provenance']['source_url'])

    def test_never_writes_a_reason_beside_a_name(self):
        rec = {'match_key': ABSENT['match_key'], 'commentator_ar': 'حسن العيدروس'}
        self.assertEqual(B.apply_commentator_absent(rec, ABSENT), 0)
        self.assertNotIn('commentator_absent_reason', rec)

    def test_empty_reason_is_not_written(self):
        rec = {'match_key': ABSENT['match_key'], 'commentator_ar': None}
        self.assertEqual(B.apply_commentator_absent(rec, dict(ABSENT, reason='  ')), 0)
        self.assertNotIn('commentator_absent_reason', rec)


class LoaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._ref, self._abs = B.REFEREE_FILL, B.COMMENTATOR_ABSENT

    def tearDown(self):
        B.REFEREE_FILL, B.COMMENTATOR_ABSENT = self._ref, self._abs

    def test_absent_files_are_empty_not_fatal(self):
        B.REFEREE_FILL = os.path.join(self.tmp, 'nope.json')
        B.COMMENTATOR_ABSENT = os.path.join(self.tmp, 'nope2.json')
        self.assertEqual(B.load_referee_fill(), {})
        self.assertEqual(B.load_commentator_absent(), {})

    def test_files_load_by_match_key(self):
        p = os.path.join(self.tmp, 'rf.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump({'rows': [REF]}, f, ensure_ascii=False)
        q = os.path.join(self.tmp, 'ca.json')
        with open(q, 'w', encoding='utf-8') as f:
            json.dump({'rows': [ABSENT]}, f, ensure_ascii=False)
        B.REFEREE_FILL, B.COMMENTATOR_ABSENT = p, q
        self.assertEqual(list(B.load_referee_fill()), [REF['match_key']])
        self.assertEqual(list(B.load_commentator_absent()), [ABSENT['match_key']])


class ShippedFileTest(unittest.TestCase):
    def test_every_shipped_referee_row_carries_its_page_and_id(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline', 'referee_fill.json')
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        rows = doc.get('rows') or []
        self.assertTrue(rows)
        for r in rows:
            prov = r.get('referee_provenance') or {}
            self.assertEqual(prov.get('source'), 'ysscores_match_page', r['match_key'])
            self.assertTrue(prov.get('referee_id_ys'), r['match_key'])
            self.assertTrue(prov.get('source_url', '').startswith('https://www.ysscores.com/ar/match/'), r['match_key'])
            self.assertTrue(prov.get('read_at_utc'), r['match_key'])
            self.assertTrue(B.ARABIC_RE.search(r['referee_ar']), r['match_key'])

    def test_every_shipped_absent_row_uses_a_known_reason(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline', 'commentator_absent.json')
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        allowed = set(doc['reasons'])
        for r in doc['rows']:
            self.assertIn(r['reason'], allowed, r['match_key'])


if __name__ == '__main__':
    unittest.main()
