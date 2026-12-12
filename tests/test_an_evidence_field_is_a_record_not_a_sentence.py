"""§2.4 / §5.2: `access_evidence` is a record, not a sentence.

Measured 2026-12-11 on the served tree: `match_satellite_verified.json` carried 805 access-evidence values in 14
distinct sentences ("channels_frequencies.json: satellite line with recorded sources" alone was 521 rows). A sentence
cannot be counted, compared between cycles, or asserted by a guard, so the sentence moved into `detail` and the
record carries the reader, the file it read, the key it looked up and the state from the dictionary.
"""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import published_state as P
import derive_match_satellite as D
import state_contract_guard as G


READ = ('channels_frequencies', 'channels_frequencies.json', '2026-12-11T15:00:00Z')


class TheRecord(unittest.TestCase):
    def test_a_tuned_row_carries_the_read_that_produced_it(self):
        rec = P.access_evidence(*READ, key='beinsports', matched_by='channel_id', state='tuned', witnesses=2)
        self.assertEqual(P.check_access_evidence(rec), [])
        self.assertEqual(rec['reader'], 'channels_frequencies')
        self.assertEqual(rec['looked_up'], {'key': 'beinsports', 'matched_by': 'channel_id'})
        self.assertEqual(rec['witnesses'], 2)
        self.assertNotIn('reason', rec)

    def test_a_sentence_is_not_a_record(self):
        problems = P.check_access_evidence('channels_frequencies.json: satellite line with recorded sources')
        self.assertTrue(any('a sentence cannot be counted' in p for p in problems), problems)

    def test_an_absence_needs_a_reason_from_the_dictionary(self):
        rec = P.access_evidence(*READ, key='mbc', matched_by='channel_id', state='absent',
                                reason='no_publishable_line')
        self.assertEqual(P.check_access_evidence(rec), [])
        broken = dict(rec, reason='because it is not there')
        self.assertTrue(P.check_access_evidence(broken))

    def test_a_reason_from_another_state_is_refused(self):
        rec = P.access_evidence(*READ, key='mbc', matched_by='channel_id', state='absent',
                                reason='no_publishable_line')
        self.assertTrue(P.check_access_evidence(dict(rec, state='no_source_id')))

    def test_a_record_with_no_read_time_is_refused(self):
        with self.assertRaises(P.ContractError):
            P.access_evidence('channels_frequencies', 'channels_frequencies.json', None,
                              key='mbc', matched_by='channel_id', state='tuned')

    def test_a_record_that_does_not_say_what_it_looked_up_is_refused(self):
        with self.assertRaises(P.ContractError):
            P.access_evidence(*READ, key='', matched_by='channel_id', state='tuned')


class TheLane(unittest.TestCase):
    """The satellite lane builds records, and a record it cannot build is counted, not written as prose."""

    def setUp(self):
        D.EVIDENCE.update({'records': 0, 'unconverted': 0, 'unmapped': 0, 'why': []})

    def test_a_feed_channel_that_is_app_only_says_so(self):
        rec = D.feed_evidence({'channel_id': 'dazn1', 'channel': 'DAZN 1'}, 'DAZN 1', 'app_only',
                              '2026-12-11T15:00:00Z')
        self.assertEqual((rec['state'], rec['reason']), ('absent', 'app_only_channel'))
        self.assertEqual(rec['looked_up']['matched_by'], 'channel_id')

    def test_a_feed_word_this_lane_cannot_map_is_counted_and_named(self):
        rec = D.feed_evidence({'channel': 'X'}, 'X', 'something_new', '2026-12-11T15:00:00Z')
        self.assertEqual((rec['state'], rec['reason']), ('not_read', 'unparseable'))
        self.assertIn('something_new', rec['detail'])
        self.assertEqual(D.EVIDENCE['unmapped'], 1)

    def test_a_record_that_cannot_be_built_is_still_a_record_and_is_counted(self):
        rec = D.evidence('channels_frequencies', 'channels_frequencies.json', None,
                         key='mbc', matched_by='channel_id', state='tuned')
        # 2026-12-12 (parent): the fallback said `read_failed`, and that says the read failed. It did not - the
        # record could not be built, and the two send a reader to different places: one to re-run a read that already
        # worked, the other to the reason code that is missing. This test asserted the old word, so it moves with the
        # behaviour: the record is still a record, the state is still not_read, and the reason is now the honest one.
        self.assertEqual((rec['state'], rec['reason']), ('not_read', 'unclassified'))
        self.assertIn('asked for state', rec['detail'])
        self.assertEqual(D.EVIDENCE['unconverted'], 1)
        self.assertTrue(D.EVIDENCE['why'])

    def test_read_failed_is_kept_for_a_read_that_failed(self):
        # the word is not banned, it is reserved: nothing in this module may emit it for a record that could not be
        # built, so it stays available for the exception, the timeout and the 404 it names.
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                'scripts', 'derive_match_satellite.py'), encoding='utf-8').read()
        self.assertNotIn('"reason": "read_failed"', src)


class TheGuard(unittest.TestCase):
    def test_prose_in_the_evidence_field_breaks_the_clause(self):
        doc = {'matches': [{'key': 'a', 'broadcasts': [
            {'channel': 'beIN 1', 'access_evidence': 'channels_frequencies.json: satellite line'}]}]}
        counts = G.measure('x.json', doc)
        self.assertEqual(counts['evidence_held_as_prose'], 1)
        self.assertTrue(any('§2.4' in b for b in G.judge('x.json', counts)))

    def test_a_record_passes_and_a_broken_record_is_refused(self):
        good = P.access_evidence(*READ, key='beIN 1', matched_by='name', state='absent',
                                 reason='terrestrial_channel')
        doc = {'matches': [{'key': 'a', 'broadcasts': [{'channel': 'beIN 1', 'access_evidence': good}]}]}
        counts = G.measure('x.json', doc)
        self.assertEqual(counts['evidence_held_as_prose'], 0)
        self.assertEqual(counts['evidence_records_failing_the_dictionary'], 0)
        self.assertEqual(G.judge('x.json', counts), [])
        broken = dict(good, state='almost_tuned')
        doc = {'matches': [{'key': 'a', 'broadcasts': [{'channel': 'beIN 1', 'access_evidence': broken}]}]}
        counts = G.measure('x.json', doc)
        self.assertEqual(counts['evidence_records_failing_the_dictionary'], 1)
        self.assertTrue(any('§5.2' in b for b in G.judge('x.json', counts)))


if __name__ == '__main__':
    unittest.main()
