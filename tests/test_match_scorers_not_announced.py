"""A fixture the centre publishes as not_announced carries no time here either.

Owner 2026-12-09 (parent): five fixtures carried a kickoff in this file - 17:00, 17:00, 14:00, 14:00, 14:00 - while the
centre published the same two ys ids with no time and a reason, and those times are exactly the claims
data/kickoff_pins.json had refused with a page behind each refusal. A refused time is not a time this file may
publish, and the row takes the centre's key shape so the two files meet on the fixture.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as B  # noqa: E402

KEY = '2027-01-10|14:00|ys:8633|ys:8581'
NA_KEY = '2027-01-10|NA|ys:8633|ys:8581'


def centre_file(matches):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump({'matches': matches}, f, ensure_ascii=False)
    f.close()
    return f.name


def centre_row(key=NA_KEY, state='not_announced', reason='الليغا ما أعلنتش وقت الماتش'):
    return {'match_key': key, 'kickoff_state': state, 'kickoff_utc': None,
            'kickoff_reason_ar': reason, 'kickoff_time_unknown': True, 'status': 'not_started'}


def row(key=KEY):
    return {'match_key': key, 'date': '2027-01-10', 'kickoff_utc': '2027-01-10T14:00:00Z',
            'scorers': [], 'scorers_state': 'not_parsed'}


class AdoptNotAnnounced(unittest.TestCase):

    def test_a_refused_time_is_withheld_and_the_key_takes_the_na_shape(self):
        p = centre_file([centre_row()])
        doc = {'rows': [row()]}
        st = B.adopt_centre_not_announced(doc, centre_path=p)
        r = doc['rows'][0]
        self.assertEqual(st, {'adopted': 1, 'skipped_collision': 0})
        self.assertIsNone(r['kickoff_utc'])
        self.assertEqual(r['match_key'], NA_KEY)
        self.assertEqual(r['match_key_previous'], KEY)
        self.assertIn(KEY, r['legacy_keys'])
        self.assertEqual(r['kickoff_state'], 'not_announced')
        self.assertIn('الليغا', r['kickoff_reason_ar'])
        self.assertTrue(r['kickoff_time_unknown'])
        self.assertIn('not_announced', r['note'])

    def test_a_centre_row_that_announces_a_time_changes_nothing(self):
        p = centre_file([centre_row(key=KEY, state='announced')])
        doc = {'rows': [row()]}
        self.assertEqual(B.adopt_centre_not_announced(doc, centre_path=p)['adopted'], 0)
        self.assertEqual(doc['rows'][0]['kickoff_utc'], '2027-01-10T14:00:00Z')

    def test_two_centre_rows_on_the_same_date_and_pair_are_not_a_proof(self):
        p = centre_file([centre_row(), centre_row(key='2027-01-10|NA|ys:8633|ys:8581')])
        doc = {'rows': [row()]}
        self.assertEqual(B.adopt_centre_not_announced(doc, centre_path=p)['adopted'], 0)
        self.assertEqual(doc['rows'][0]['match_key'], KEY)

    def test_an_na_key_already_in_the_file_is_not_duplicated(self):
        p = centre_file([centre_row()])
        doc = {'rows': [row(), row(key=NA_KEY)]}
        st = B.adopt_centre_not_announced(doc, centre_path=p)
        # the row that already sits on the NA key takes the state; the one behind it may not create a second copy
        self.assertEqual(st, {'adopted': 1, 'skipped_collision': 1})
        self.assertEqual(doc['rows'][0]['match_key'], KEY)
        self.assertEqual(doc['rows'][1]['match_key'], NA_KEY)

    def test_a_row_already_on_the_na_key_just_takes_the_state(self):
        p = centre_file([centre_row()])
        r = row(key=NA_KEY)
        doc = {'rows': [r]}
        self.assertEqual(B.adopt_centre_not_announced(doc, centre_path=p)['adopted'], 1)
        self.assertEqual(r['kickoff_state'], 'not_announced')
        self.assertNotIn('match_key_previous', r)

    def test_the_legs_of_a_two_legged_tie_are_not_confused(self):
        p = centre_file([centre_row(key='2027-01-10|NA|ys:8581|ys:8633')])
        doc = {'rows': [row()]}
        self.assertEqual(B.adopt_centre_not_announced(doc, centre_path=p)['adopted'], 0)


if __name__ == '__main__':
    unittest.main()
