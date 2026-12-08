"""match_channels must not publish a kickoff the centre says is not announced.

Owner 2026-12-08 (parent): five channel rows carried kickoff_utc 2027-01-08T17:00:00Z while their centre row said
not_announced with kickoff_time_unknown - not blank, confident and wrong. These tests hold the two rules that fix
it: the centre's contract is copied by team ids, and a withheld time leaves a written reason on the row.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import apply_kickoff_contract as K  # noqa: E402


def centre_row(key, ids, unknown=False, **extra):
    row = {'match_key': key, 'canon': 'NA|ys:%s|ys:%s' % ids, 'kickoff_utc': None if unknown else key[:10] + 'T17:00:00Z',
           'home_team_id': int(ids[0]), 'away_team_id': int(ids[1])}
    if unknown:
        row.update({'kickoff_time_unknown': True, 'kickoff_state': 'not_announced',
                    'kickoff_reason_ar': 'كاف نزّل نافذة من غير يوم ولا وقت',
                    'kickoff_date_window': ['2027-01-08', '2027-01-10'],
                    'kickoff_source_time': '2027-01-08T17:00:00Z'})
    row.update(extra)
    return row


def channels_row(key, ids, utc='2027-01-08T17:00:00Z'):
    return {'match_key': key, 'canon': (utc or '') + '|ys:%s|ys:%s' % ids, 'kickoff_utc': utc,
            'kickoff_gmt': utc[11:16] if utc else '', 'home': 'الرجاء', 'away': 'الأهلي'}


class KickoffContract(unittest.TestCase):
    def test_a_time_the_centre_withholds_is_withheld_here_and_says_why(self):
        doc = {'matches': [channels_row('2027-01-08|NA|ys:102049|ys:101745', ('102049', '101745'))]}
        centre = {'matches': [centre_row('2027-01-08|NA|ys:102049|ys:101745', ('102049', '101745'), unknown=True)]}
        withheld, carried, matched, unmatched = K.apply_contract(doc, centre)
        row = doc['matches'][0]
        self.assertEqual((withheld, matched, unmatched), (1, 1, []))
        self.assertIsNone(row['kickoff_utc'])
        self.assertNotIn('kickoff_gmt', row)
        reasons = ' '.join(row['kickoff_refused'])
        self.assertIn('2027-01-08T17:00:00Z', reasons)
        self.assertIn('withheld', reasons)
        self.assertEqual(row['kickoff_state'], 'not_announced')
        self.assertTrue(row['kickoff_time_unknown'])
        self.assertEqual(row['kickoff_date_window'], ['2027-01-08', '2027-01-10'])
        self.assertEqual(row['kickoff_source_time'], '2027-01-08T17:00:00Z')
        self.assertGreater(carried, 0)

    def test_a_row_whose_centre_states_a_time_is_not_touched(self):
        doc = {'matches': [channels_row('2026-12-08|20:00|ys:9823|ys:7787', ('9823', '7787'))]}
        centre = {'matches': [centre_row('2026-12-08|20:00|ys:9823|ys:7787', ('9823', '7787'))]}
        before = dict(doc['matches'][0])
        withheld, carried, matched, unmatched = K.apply_contract(doc, centre)
        self.assertEqual((withheld, carried, matched), (0, 0, 1))
        self.assertEqual(doc['matches'][0], before)

    def test_a_row_with_one_id_per_side_is_found_by_its_key(self):
        # canon carries n:<name> on a side with no ysscores id, so the id pair is not two ys: ids. The key still
        # identifies the row, and it is the key both files carry.
        doc = {'matches': [{'match_key': '2026-11-30|15:30|h3aa82c0e|h94b11d17',
                            'canon': '2026-11-30T15:30:00Z|h3aa82c0e|h94b11d17',
                            'kickoff_utc': '2026-11-30T15:30:00Z', 'kickoff_gmt': '15:30',
                            'home': 'تشيلي', 'away': 'المغرب'}]}
        centre = {'matches': [{'match_key': '2026-11-30|15:30|h3aa82c0e|h94b11d17',
                               'canon': '2026-11-30T15:30:00Z|n:تشيلي|ys:482938',
                               'kickoff_utc': None, 'kickoff_time_unknown': True,
                               'kickoff_state': 'not_announced', 'kickoff_reason_ar': 'لم يعلن'}]}
        withheld, carried, matched, unmatched = K.apply_contract(doc, centre)
        self.assertEqual((withheld, matched, unmatched), (1, 1, []))
        self.assertIsNone(doc['matches'][0]['kickoff_utc'])
        self.assertEqual(doc['matches'][0]['kickoff_state'], 'not_announced')

    def test_rows_match_on_ids_and_never_on_names(self):
        # same two names, two different fixtures: only the id pair the centre knows may change
        doc = {'matches': [channels_row('2027-01-08|NA|ys:102049|ys:101745', ('102049', '101745')),
                           channels_row('2027-02-01|NA|ys:900001|ys:900002', ('900001', '900002'))]}
        centre = {'matches': [centre_row('2027-01-08|NA|ys:102049|ys:101745', ('102049', '101745'), unknown=True)]}
        withheld, carried, matched, unmatched = K.apply_contract(doc, centre)
        self.assertEqual(withheld, 1)
        self.assertEqual(matched, 1)
        self.assertEqual(unmatched, ['2027-02-01|NA|ys:900001|ys:900002'])
        self.assertEqual(doc['matches'][1]['kickoff_utc'], '2027-01-08T17:00:00Z')
        self.assertEqual(doc['matches'][1]['kickoff_gmt'], '17:00')


if __name__ == '__main__':
    unittest.main()
