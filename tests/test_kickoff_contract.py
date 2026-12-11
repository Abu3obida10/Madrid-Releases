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
        withheld, carried, matched, unmatched, retimed = K.apply_contract(doc, centre)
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
        # The fixture was written with the centre on 17:00 and the row on 20:00 under the key `20:00` - the exact
        # defect the re-key rule repairs, so it is no longer a "left alone" case. The centre now agrees
        # with the row, which is what this test is about: a stated centre time withholds nothing.
        doc = {'matches': [channels_row('2026-12-08|20:00|ys:9823|ys:7787', ('9823', '7787'),
                                        utc='2026-12-08T20:00:00Z')]}
        centre = {'matches': [centre_row('2026-12-08|20:00|ys:9823|ys:7787', ('9823', '7787'),
                                         kickoff_utc='2026-12-08T20:00:00Z', date='2026-12-08')]}
        before = dict(doc['matches'][0])
        withheld, carried, matched, unmatched, retimed = K.apply_contract(doc, centre)
        self.assertEqual((withheld, carried, matched, retimed), (0, 0, 1, 0))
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
        withheld, carried, matched, unmatched, retimed = K.apply_contract(doc, centre)
        self.assertEqual((withheld, matched, unmatched), (1, 1, []))
        self.assertIsNone(doc['matches'][0]['kickoff_utc'])
        self.assertEqual(doc['matches'][0]['kickoff_state'], 'not_announced')

    def test_rows_match_on_ids_and_never_on_names(self):
        # same two names, two different fixtures: only the id pair the centre knows may change
        doc = {'matches': [channels_row('2027-01-08|NA|ys:102049|ys:101745', ('102049', '101745')),
                           channels_row('2027-02-01|NA|ys:900001|ys:900002', ('900001', '900002'))]}
        centre = {'matches': [centre_row('2027-01-08|NA|ys:102049|ys:101745', ('102049', '101745'), unknown=True)]}
        withheld, carried, matched, unmatched, retimed = K.apply_contract(doc, centre)
        self.assertEqual(withheld, 1)
        self.assertEqual(matched, 1)
        self.assertEqual(unmatched, ['2027-02-01|NA|ys:900001|ys:900002'])
        self.assertEqual(doc['matches'][1]['kickoff_utc'], '2027-01-08T17:00:00Z')
        self.assertEqual(doc['matches'][1]['kickoff_gmt'], '17:00')


class CorrectedKickoffReKeysTheRow(unittest.TestCase):
    """The key is generated from the corrected kickoff, not from the time the first source printed.

    Owner 2026-12-08 (parent): two rows proved it. زد × السويس بتروجيت published 18:00Z under the key `15:00`, and
    كاظمة × النصر الكويتي published 2026-12-13 under the key `2026-12-14`. Both rows were right about the ids and
    wrong about the time, so a reader joining on the key got one minute and a screen reading the row got another.
    """

    CENTRE_IDS = ('585662', '103017')

    def corrected(self, utc, date, agreement='corrected', source='https://www.fotmob.com/match/5996784'):
        key = '2026-12-14|%s|ys:%s|ys:%s' % (utc[11:16], self.CENTRE_IDS[0], self.CENTRE_IDS[1])
        return {'match_key': key, 'canon': '%s|ys:%s|ys:%s' % (utc, self.CENTRE_IDS[0], self.CENTRE_IDS[1]),
                'kickoff_utc': utc, 'date': date, 'home_team_id': int(self.CENTRE_IDS[0]),
                'away_team_id': int(self.CENTRE_IDS[1]), 'kickoff_source': source,
                'kickoff_source_agreement': agreement}

    def test_a_corrected_time_moves_the_key_the_date_and_the_canon(self):
        row = {'match_key': '2026-12-14|18:00|ys:585662|ys:103017', 'date': '2026-12-14',
               'kickoff_utc': '2026-12-14T18:00:00Z', 'kickoff_gmt': '18:00',
               'canon': '2026-12-14T18:00:00Z|ys:585662|ys:103017', 'home': 'زد', 'away': 'السويس بتروجيت'}
        withheld, carried, matched, unmatched, retimed = K.apply_contract(
            {'matches': [row]}, {'matches': [self.corrected('2026-12-14T15:00:00Z', '2026-12-14')]})
        self.assertEqual((withheld, matched, unmatched, retimed), (0, 1, [], 1))
        self.assertEqual(row['match_key'], '2026-12-14|15:00|ys:585662|ys:103017')
        self.assertEqual(row['previous_match_key'], '2026-12-14|18:00|ys:585662|ys:103017')
        self.assertIn('2026-12-14|18:00|ys:585662|ys:103017', row['legacy_keys'])
        self.assertEqual(row['kickoff_utc'], '2026-12-14T15:00:00Z')
        self.assertEqual(row['date'], '2026-12-14')
        self.assertEqual(row['canon'], '2026-12-14T15:00:00Z|ys:585662|ys:103017')
        self.assertEqual(row['kickoff_gmt'], '15:00')
        self.assertEqual(row['kickoff_corrected_from'], '2026-12-14T18:00:00Z')
        self.assertEqual(row['kickoff_corrected_source'], 'https://www.fotmob.com/match/5996784')
        self.assertEqual(row['home'], 'زد')

    def test_a_corrected_day_moves_the_date_and_the_canon_and_leaves_the_key_alone(self):
        # كاظمة × النصر الكويتي: the centre moved the fixture from 13 December to 14 December. The key already said
        # 14, so nothing is re-keyed - the day the row printed beside it is what moved.
        row = {'match_key': '2026-12-14|16:35|ys:101718|ys:101710', 'date': '2026-12-13',
               'kickoff_utc': '2026-12-13T16:35:00Z', 'kickoff_gmt': '16:35',
               'canon': '2026-12-13T16:35:00Z|ys:101718|ys:101710', 'home': 'كاظمة', 'away': 'النصر الكويتي'}
        centre = {'match_key': '2026-12-14|16:35|ys:101718|ys:101710', 'date': '2026-12-14',
                  'canon': '2026-12-14T16:35:00Z|ys:101718|ys:101710',
                  'kickoff_utc': '2026-12-14T16:35:00Z', 'home_team_id': 101718, 'away_team_id': 101710,
                  'kickoff_source': 'https://www.fotmob.com/match/6018599',
                  'kickoff_source_agreement': 'corrected'}
        withheld, carried, matched, unmatched, retimed = K.apply_contract({'matches': [row]}, {'matches': [centre]})
        self.assertEqual((withheld, matched, unmatched, retimed), (0, 1, [], 1))
        self.assertEqual(row['match_key'], '2026-12-14|16:35|ys:101718|ys:101710')
        self.assertNotIn('previous_match_key', row)
        self.assertEqual(row['date'], '2026-12-14')
        self.assertEqual(row['kickoff_utc'], '2026-12-14T16:35:00Z')
        self.assertEqual(row['canon'], '2026-12-14T16:35:00Z|ys:101718|ys:101710')
        self.assertEqual(row['kickoff_gmt'], '16:35')

    def test_a_row_that_already_carries_the_centre_time_is_not_touched(self):
        row = {'match_key': '2026-12-14|15:00|ys:585662|ys:103017', 'date': '2026-12-14',
               'kickoff_utc': '2026-12-14T15:00:00Z', 'kickoff_gmt': '15:00',
               'canon': '2026-12-14T15:00:00Z|ys:585662|ys:103017'}
        before = dict(row)
        withheld, carried, matched, unmatched, retimed = K.apply_contract(
            {'matches': [row]}, {'matches': [self.corrected('2026-12-14T15:00:00Z', '2026-12-14')]})
        self.assertEqual((withheld, matched, unmatched, retimed), (0, 1, [], 0))
        self.assertEqual(row, before)

    def test_the_new_key_is_built_from_the_ids_in_the_key_not_from_a_name(self):
        # same two names, different ids: the row keeps its own ids and only its time moves.
        row = {'match_key': '2026-12-14|18:00|ys:900001|ys:900002', 'date': '2026-12-14',
               'kickoff_utc': '2026-12-14T18:00:00Z', 'kickoff_gmt': '18:00',
               'canon': '2026-12-14T18:00:00Z|ys:900001|ys:900002',
               'home': 'زد', 'away': 'السويس بتروجيت'}
        centre = {'matches': [self.corrected('2026-12-14T15:00:00Z', '2026-12-14')]}
        withheld, carried, matched, unmatched, retimed = K.apply_contract({'matches': [row]}, centre)
        self.assertEqual(matched, 0)          # a different id pair is a different fixture
        self.assertEqual(unmatched, ['2026-12-14|18:00|ys:900001|ys:900002'])
        self.assertEqual(row['kickoff_utc'], '2026-12-14T18:00:00Z')




class ANullCorrectionIsNotARecord(unittest.TestCase):
    """A record field present with no value reads as a recorded correction, and nine rows carried one for a day.

    The contract lane stopped writing `kickoff_corrected_from: null` on 2026-12-10 and nothing ever removed one that
    was already there. These rows already agree with the centre, so they hit the early return - which is why the
    removal lives before it, and why removing a field has to be reported as a change the lane commits.
    """

    def a_row(self, **over):
        rec = {'match_key': '2026-12-20|17:00|ys:1|ys:2', 'canon': '2026-12-20T17:00:00Z|ys:1|ys:2',
               'kickoff_utc': '2026-12-20T17:00:00Z', 'kickoff_gmt': '17:00'}
        rec.update(over)
        return rec

    def a_centre(self):
        return {'match_key': '2026-12-20|17:00|ys:1|ys:2', 'canon': '2026-12-20T17:00:00Z|ys:1|ys:2',
                'kickoff_utc': '2026-12-20T17:00:00Z', 'home_team_id': 1, 'away_team_id': 2}

    def test_the_null_quartet_is_removed_and_counted_as_a_change(self):
        rec = self.a_row(kickoff_corrected_from=None, kickoff_corrected_source='https://example.test/page',
                         kickoff_corrected_agreement='corrected', kickoff_corrected_note='a note with no value')
        changed, rekeyed = K.adopt_centre_time(rec, self.a_centre())
        self.assertTrue(changed, 'removing a field is a change the lane has to commit')
        self.assertFalse(rekeyed)
        for field in ('kickoff_corrected_from', 'kickoff_corrected_source', 'kickoff_corrected_agreement',
                      'kickoff_corrected_note'):
            self.assertNotIn(field, rec)

    def test_a_recorded_correction_stays(self):
        rec = self.a_row(kickoff_corrected_from='2026-12-19T17:00:00Z',
                         kickoff_corrected_note='the time the first source printed')
        K.adopt_centre_time(rec, self.a_centre())
        self.assertEqual(rec['kickoff_corrected_from'], '2026-12-19T17:00:00Z')
        self.assertEqual(rec['kickoff_corrected_note'], 'the time the first source printed')

    def test_a_row_with_no_correction_field_is_left_alone(self):
        rec = self.a_row()
        self.assertEqual(K.adopt_centre_time(rec, self.a_centre()), (False, False))


class TheStatsLaneDoesNotReadPresence(unittest.TestCase):
    def test_setdefault_is_gone(self):
        src = open(os.path.join(os.path.dirname(HERE), 'scripts', 'build_match_stats.py'), encoding='utf-8').read()
        self.assertNotIn("setdefault('kickoff_corrected_from'", src,
                         'setdefault kept a null and lost the correction it was about to record')
        self.assertIn("if not str(m.get('kickoff_corrected_from') or '').strip():", src)

if __name__ == '__main__':
    unittest.main()
