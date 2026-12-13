"""The owner's nine contracts for putting a documented referee onto a centre row.

Parent 2026-12-13 (from the data auditor, who wrote them against the v6 patch): the contracts are the specification,
not the patch. Each one is a separate test and each is named for the case it pins, because the two that people confuse
are the ones that break the record:

  * a DIFFERENT page-stated name replaces ours and writes `referee_ar_previous`;
  * the SAME name is not a replacement - the witness is promoted and `referee_ar_previous` must not appear.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402

PAGE = 'https://www.ysscores.com/ar/match/6050016/x'
READ_AT = '2026-12-13T01:00:00Z'


def present(name, url=PAGE, read_at=READ_AT, source='ysscores'):
    return {'match_key': 'k1', 'state': 'present', 'referee': name, 'referee_source': source,
            'source_url': url, 'read_at_utc': read_at}


def row(**kw):
    r = {'match_key': 'k1'}
    r.update(kw)
    return r


class TheNineContracts(unittest.TestCase):
    def fill(self, rec, src):
        # the one implementation is the centre's `apply_referee_source`: it is where the name is published, and a
        # second copy in the writer would be two rules for one field.
        return B.apply_referee_source(rec, src)

    # 1
    def test_a_present_row_with_page_and_read_time_is_published(self):
        rec = row()
        self.assertEqual(self.fill(rec, present('طارق مجدي')), 1)
        self.assertEqual(rec['referee_ar'], 'طارق مجدي')
        prov = rec['referee_ar_provenance']
        self.assertEqual(prov['source'], 'ysscores')
        self.assertEqual(prov['source_label'], 'data/referee_source.json')
        self.assertEqual(prov['source_url'], PAGE)
        self.assertEqual(prov['read_at_utc'], READ_AT)

    # 2
    def test_a_page_that_names_no_referee_says_so_and_fills_nothing(self):
        rec = row()
        self.assertEqual(self.fill(rec, {'match_key': 'k1', 'state': 'absent', 'why': 'page_has_no_referee'}), 0)
        self.assertIsNone(rec.get('referee_ar'))
        self.assertEqual(rec['referee_source_absent'], 'page_has_no_referee')

    # 3
    def test_a_present_row_without_a_page_or_a_read_time_is_not_evidence(self):
        rec = row()
        self.assertEqual(self.fill(rec, present('طارق مجدي', url='', read_at='')), 0)
        self.assertIsNone(rec.get('referee_ar'))

    # 4
    def test_a_present_row_from_another_source_is_not_this_lanes_read(self):
        rec = row()
        self.assertEqual(self.fill(rec, present('طارق مجدي', source='fotmob')), 0)
        self.assertIsNone(rec.get('referee_ar'))

    # 5
    def test_a_page_name_replaces_an_inferred_one_and_the_old_one_is_kept(self):
        rec = row(referee_ar='اسم من لينة', referee_ar_provenance={'source': 'live_lane'})
        self.assertEqual(self.fill(rec, present('طارق مجدي')), 1)
        self.assertEqual(rec['referee_ar'], 'طارق مجدي')
        self.assertEqual(rec['referee_ar_previous'], 'اسم من لينة')
        self.assertEqual(rec['referee_ar_provenance']['source'], 'ysscores')
        self.assertNotIn('referee_conflicts', rec)

    # 6
    def test_two_documented_reads_conflict_and_neither_wins(self):
        rec = row(referee_ar='اسم قديم',
                  referee_ar_provenance={'source': 'live_lane', 'source_url': 'https://example.org/a',
                                         'read_at_utc': '2026-12-12T10:00:00Z'})
        self.assertEqual(self.fill(rec, present('طارق مجدي')), 0)
        self.assertEqual(rec['referee_ar'], 'اسم قديم')
        conflict = rec['referee_conflicts'][0]
        self.assertEqual(conflict['kept']['referee'], 'اسم قديم')
        self.assertEqual(conflict['kept']['read_at_utc'], '2026-12-12T10:00:00Z')
        self.assertEqual(conflict['ysscores']['referee'], 'طارق مجدي')
        self.assertEqual(conflict['ysscores']['read_at_utc'], READ_AT)

    # 7 - the one that brings the seven back
    def test_the_same_name_gets_its_witness_promoted_and_is_not_a_replacement(self):
        rec = row(referee_ar='محمد علي موسى',
                  referee_ar_provenance={'source': 'match_channels', 'source_label': 'match_channels.json',
                                         'witness': 'none'})
        self.assertEqual(self.fill(rec, present('محمد علي موسى')), 1)
        self.assertEqual(rec['referee_ar'], 'محمد علي موسى')
        self.assertNotIn('referee_ar_previous', rec)
        prov = rec['referee_ar_provenance']
        self.assertEqual(prov['source'], 'ysscores')
        self.assertTrue(prov['source_url'] and prov['read_at_utc'])
        self.assertTrue(B.referee_witnessed(rec))

    # 8
    def test_a_latin_name_goes_in_its_own_field_and_never_in_the_arabic_one(self):
        # the writer states this as its own state (`named_latin_only`) rather than a `present` row with a Latin name,
        # so the writer is the only thing that can produce it and the centre only has to place it correctly
        rec = row()
        src = {'match_key': 'k1', 'state': 'named_latin_only', 'referee': None, 'name_latin': 'Andrew Madley',
               'referee_source': 'ysscores', 'source_url': PAGE, 'read_at_utc': READ_AT}
        self.assertEqual(self.fill(rec, src), 1)
        self.assertIsNone(rec.get('referee_ar'))
        self.assertEqual(rec['referee_latin'], 'Andrew Madley')
        self.assertTrue(rec['referee_latin_provenance']['read_at_utc'])

    # 9
    def test_a_missing_source_file_is_an_empty_document_not_an_exception(self):
        self.assertEqual(B.load_referee_source('/nonexistent/referee_source.json'), {})


if __name__ == '__main__':
    unittest.main()
