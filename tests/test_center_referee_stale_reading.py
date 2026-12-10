"""The centre keeps the Arabic referee and states how old its reading is.

The app reads `referee_ar` from match_center.json and nothing reads the referee out of the details document yet, so the
age travels to the reader: the name stays exactly as it was, and the row says whether the read behind it is older than
this build and by how many hours. A name whose provenance carries no time gets no age and a reason instead.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as bmc  # noqa: E402

STAMP = '2026-12-10T12:00:00Z'


def row(read_at='2026-12-08T00:00:00Z', name='محمد معروف', prov=True):
    r = {'key': '2026-12-10|17:45|ys:1957|ys:9826', 'referee_ar': name}
    if prov:
        r['referee_ar_provenance'] = {'source': 'live_lane', 'source_label': 'live',
                                      'source_url': 'https://example.invalid/m', 'read_at_utc': read_at}
    return r


class TheCentreStatesTheAgeOfItsRefereeRead(unittest.TestCase):
    def test_the_name_is_kept_and_a_read_before_this_build_is_older(self):
        doc = {'matches': [row(read_at='2026-12-08T00:00:00Z')]}
        fresh, stale, no_read = bmc.settle_referee_reading(doc, STAMP)
        self.assertEqual((fresh, stale, no_read), (0, 1, 0))
        self.assertEqual(doc['matches'][0]['referee_ar'], 'محمد معروف')
        self.assertIs(doc['matches'][0]['referee_ar_stale_reading'], True)
        self.assertEqual(doc['matches'][0]['referee_ar_read_age_hours'], 60.0)

    def test_a_read_for_this_build_is_not_older(self):
        doc = {'matches': [row(read_at=STAMP)]}
        fresh, stale, no_read = bmc.settle_referee_reading(doc, STAMP)
        self.assertEqual((fresh, stale, no_read), (1, 0, 0))
        self.assertIs(doc['matches'][0]['referee_ar_stale_reading'], False)
        self.assertEqual(doc['matches'][0]['referee_ar_read_age_hours'], 0.0)

    def test_a_name_with_no_read_time_gets_no_age_and_a_reason_instead(self):
        """A name with no provenance at all gets no age: an invented number beside a real name is the defect."""
        doc = {'matches': [row(prov=False)]}
        fresh, stale, no_read = bmc.settle_referee_reading(doc, STAMP)
        self.assertEqual((fresh, stale, no_read), (0, 0, 1))
        r = doc['matches'][0]
        self.assertEqual(r['referee_ar'], 'محمد معروف')
        self.assertNotIn('referee_ar_read_age_hours', r)
        self.assertNotIn('referee_ar_stale_reading', r)
        self.assertEqual(r['referee_ar_read_age_absent'], bmc.REF_READ_AGE_ABSENT)

    def test_a_row_with_no_referee_is_left_alone(self):
        doc = {'matches': [{'key': 'k', 'referee_ar': None}, {'key': 'k2'}]}
        self.assertEqual(bmc.settle_referee_reading(doc, STAMP), (0, 0, 0))
        for r in doc['matches']:
            self.assertNotIn('referee_ar_stale_reading', r)
            self.assertNotIn('referee_ar_read_age_absent', r)

    def test_the_absent_reason_goes_when_a_read_time_appears(self):
        doc = {'matches': [row(prov=False)]}
        bmc.settle_referee_reading(doc, STAMP)
        doc['matches'][0]['referee_ar_provenance'] = {'source': 'live_lane', 'read_at_utc': STAMP}
        bmc.settle_referee_reading(doc, STAMP)
        self.assertNotIn('referee_ar_read_age_absent', doc['matches'][0])
        self.assertEqual(doc['matches'][0]['referee_ar_read_age_hours'], 0.0)

    def test_the_stamp_is_written_before_the_file(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                            'build_match_center.py')
        with open(path, encoding='utf-8') as f:
            src = f.read()
        self.assertIn('settle_referee_reading(doc, now_utc())', src)
        self.assertLess(src.index('settle_referee_reading(doc, now_utc())'),
                        src.index('changed, marker = save_feed(CENTER, doc)'))
        # the field this patch is about is not dropped anywhere in the file
        self.assertNotIn('drop_referee_fields', src)


if __name__ == '__main__':
    unittest.main()
