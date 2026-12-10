"""A referee name read in an earlier cycle publishes how old its reading is.

The centre stopped carrying the Arabic referee, so this document is the only place a screen can read the name. These
tests pin the boundary: a name read in an earlier build arrives with `stale_reading: true` and the hours since the read,
a name read for this build arrives fresh, and a name with no read time gets no age at all.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as bf  # noqa: E402

STAMP = '2026-12-10T12:00:00Z'


def doc_with(read_at='2026-12-08T00:00:00Z', name='محمد معروف', sources=None):
    blk = {'name_ar': name, 'name_ar_source': 'source', 'name_latin': None}
    if read_at:
        blk['provenance'] = {'name_ar': {'source': 'live_lane', 'source_url': 'https://example.invalid/m',
                                         'read_at_utc': read_at}}
    if sources:
        blk['sources'] = sources
    return {'referee': blk, 'absent': {}}


class TheAgeOfTheReadIsStated(unittest.TestCase):
    def test_a_name_read_before_this_build_is_stale_and_says_how_old(self):
        doc = doc_with(read_at='2026-12-08T00:00:00Z')
        state = bf.settle_referee_reading(doc, STAMP)
        self.assertEqual(state, 'stale_reading')
        self.assertIs(doc['referee']['stale_reading'], True)
        self.assertEqual(doc['referee']['read_age_hours'], 60.0)

    def test_a_name_read_for_this_build_is_not_stale(self):
        doc = doc_with(read_at=STAMP)
        state = bf.settle_referee_reading(doc, STAMP)
        self.assertEqual(state, 'fresh')
        self.assertIs(doc['referee']['stale_reading'], False)
        self.assertEqual(doc['referee']['read_age_hours'], 0.0)

    def test_a_name_with_no_read_time_gets_no_age_and_a_reason_instead(self):
        doc = doc_with(read_at=None)
        state = bf.settle_referee_reading(doc, STAMP)
        self.assertEqual(state, 'no_read_time')
        self.assertNotIn('read_age_hours', doc['referee'])
        self.assertNotIn('stale_reading', doc['referee'])
        self.assertIn('referee.read_age_hours', doc['absent'])

    def test_the_block_time_is_the_fallback_when_the_field_entry_has_none(self):
        doc = doc_with(read_at=None, sources=[{'source': 'live_lane', 'read_at_utc': '2026-12-09T12:00:00Z'}])
        state = bf.settle_referee_reading(doc, STAMP)
        self.assertEqual(state, 'stale_reading')
        self.assertEqual(doc['referee']['read_age_hours'], 24.0)

    def test_a_document_with_no_referee_name_is_left_alone(self):
        doc = {'referee': {'name_ar': None, 'name_latin': 'Mohamed Maarouf'}, 'absent': {}}
        self.assertEqual(bf.settle_referee_reading(doc, STAMP), 'no_name')
        self.assertNotIn('stale_reading', doc['referee'])
        self.assertEqual(doc['absent'], {})

    def test_the_stamp_is_applied_before_the_document_is_written(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                            'build_match_details_feed.py')
        with open(path, encoding='utf-8') as f:
            src = f.read()
        self.assertIn('settle_referee_reading(doc, _stamp)', src)
        self.assertLess(src.index('settle_referee_reading(doc, _stamp)'),
                        src.index("doc['written_at'] = _stamp"))


if __name__ == '__main__':
    unittest.main()
