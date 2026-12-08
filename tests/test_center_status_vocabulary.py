"""status in match_center.json is one of the four words the app knows, or null with its reason named.

Owner 2026-12-07 (parent): the app lowercases status and knows exactly live, finished, not_started and postponed.
Anything else it treats as not_started, so a stray word does not fail loudly - it hides the fixture from an
upcoming list. The channels lane had been writing its kickoff-corroboration label into status, which is how
'single-source' and 'two-source' reached the served file and how today's fixtures dropped out of the list.

So this pins three things:
  * every served row's status is one of the four, or null with status_unresolved explaining why it cannot be told;
  * a corroboration label is not a state: it moves to kickoff_state, and status is derived from the match itself;
  * a match that has a result and is past its play window is finished, not not_started, whatever label it carried.
"""
import datetime as dt
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTER = os.path.join(ROOT, 'match_center.json')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as bmc  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 12, 0, 0)


def rec(**kw):
    base = {'match_key': '2026-12-07|18:00|ys:1|ys:2', 'kickoff_utc': '2026-12-07T18:00:00Z',
            'status': None, 'score': {}, 'home_ar': 'أ', 'away_ar': 'ب'}
    base.update(kw)
    return base


class ResolveStatus(unittest.TestCase):
    def test_a_kickoff_ahead_is_not_started_whatever_label_it_carried(self):
        for label, kept in (('single-source', 'single_source'), ('two-source', 'corroborated'), ('scheduled', None)):
            status, kickoff_state, why = bmc.resolve_status(rec(status=label, kickoff_utc='2026-12-07T18:00:00Z'), NOW)
            self.assertEqual(status, 'not_started', label)
            self.assertIsNone(why, label)
            if kept:
                self.assertEqual(kickoff_state, kept, label)

    def test_a_result_past_the_play_window_is_finished_not_the_label(self):
        status, kickoff_state, why = bmc.resolve_status(
            rec(status='scheduled', kickoff_utc='2026-12-06T13:30:00Z', score={'home': 2, 'away': 1}), NOW)
        self.assertEqual(status, 'finished')
        self.assertIsNone(why)

    def test_a_result_inside_the_play_window_is_live(self):
        status, _, _ = bmc.resolve_status(
            rec(status='single-source', kickoff_utc='2026-12-07T11:30:00Z', score={'home': 1, 'away': 0}), NOW)
        self.assertEqual(status, 'live')

    def test_a_past_kickoff_with_no_result_is_null_and_says_so(self):
        status, _, why = bmc.resolve_status(rec(status='scheduled', kickoff_utc='2026-12-06T13:30:00Z'), NOW)
        self.assertIsNone(status)
        self.assertIn('no result was read', why)

    def test_a_stored_not_started_on_a_kickoff_that_passed_is_not_believed(self):
        # Owner 2026-12-08 (parent 12:59Z): a preseeded row says not_started because the match had not started when
        # the row was written. Once the kickoff is behind us the time decides, not the stored word.
        status, _, why = bmc.resolve_status(rec(status='not_started', kickoff_utc='2026-12-07T11:30:00Z'), NOW)
        self.assertIsNone(status)
        self.assertIn('no result was read', why)

    def test_a_stored_not_started_with_a_result_inside_the_window_is_live(self):
        status, _, why = bmc.resolve_status(
            rec(status='not_started', kickoff_utc='2026-12-07T11:30:00Z', score={'home': 1, 'away': 0}), NOW)
        self.assertEqual(status, 'live')
        self.assertIsNone(why)

    def test_the_four_words_pass_through(self):
        for word in bmc.APP_STATUSES:
            status, _, why = bmc.resolve_status(rec(status=word), NOW)
            self.assertEqual(status, word)
            self.assertIsNone(why)

    def test_a_cancelled_match_is_not_drawn_as_postponed(self):
        status, _, why = bmc.resolve_status(rec(status='cancelled', kickoff_utc='2026-12-06T13:30:00Z'), NOW)
        self.assertIsNone(status)
        self.assertIn('cancelled', why)

    def test_a_row_with_no_kickoff_time_is_null_and_says_so(self):
        status, _, why = bmc.resolve_status(rec(status='single-source', kickoff_utc=None), NOW)
        self.assertIsNone(status)
        self.assertIn('no kickoff time', why)


class ServedFile(unittest.TestCase):
    def setUp(self):
        with open(CENTER, encoding='utf-8') as f:
            self.doc = json.load(f)

    def test_every_row_speaks_the_app_vocabulary(self):
        bad = [r.get('match_key') for r in self.doc['matches']
               if r.get('status') not in bmc.APP_STATUSES and not r.get('status_unresolved')]
        self.assertEqual(bad, [], 'a status the app does not know hides the fixture: %r' % bad[:5])

    def test_no_corroboration_label_survives_in_status(self):
        bad = [r.get('match_key') for r in self.doc['matches']
               if str(r.get('status') or '').lower() in ('single-source', 'two-source', 'scheduled', 'confirmed',
                                                         'no-source', 'conflict')]
        self.assertEqual(bad, [], bad[:5])

    def test_an_unresolved_row_carries_no_state_and_names_its_reason(self):
        for r in self.doc['matches']:
            if r.get('status') is None:
                self.assertTrue(str(r.get('status_unresolved') or '').strip(), r.get('match_key'))


class QuarantineGate(unittest.TestCase):
    """The publish gate repairs a row it can name instead of stopping the whole file.

    Owner 2026-12-08 (parent 04:15Z): on 2026-12-07 the vocabulary test refused one row and the centre published
    nothing for 24 minutes (21:06:55Z to 21:33:10Z, seven dispatched runs dead in 12-13s each). The gate's rule is
    that a row the app cannot read is published with no status and a reason, and a failure it cannot localise to a
    row still stops the run.
    """

    @staticmethod
    def _row(key, status, reason=None):
        r = {'match_key': key, 'status': status}
        if reason is not None:
            r['status_unresolved'] = reason
        return r

    def test_a_row_whose_status_the_app_cannot_read_is_repaired(self):
        import quarantine_centre_rows as q
        doc = {'matches': [self._row('a|1', 'two-source'), self._row('b|2', 'live')]}
        doc, quarantined = q.repair_rows(doc, {'a|1'}, '2026-12-08T04:00:00Z')
        self.assertEqual(quarantined, ['a|1'])
        self.assertIsNone(doc['matches'][0]['status'])
        self.assertIn('two-source', doc['matches'][0]['status_unresolved'])
        self.assertEqual(doc['matches'][1]['status'], 'live')

    def test_a_row_with_no_status_and_no_reason_is_repaired(self):
        import quarantine_centre_rows as q
        doc = {'matches': [self._row('c|3', None, '')]}
        doc, quarantined = q.repair_rows(doc, {'c|3'}, '2026-12-08T04:00:00Z')
        self.assertEqual(quarantined, ['c|3'])
        self.assertTrue(doc['matches'][0]['status_unresolved'].strip())
        self.assertIsNone(doc['matches'][0]['status'])

    def test_a_row_the_app_already_reads_is_left_alone(self):
        import quarantine_centre_rows as q
        doc = {'matches': [self._row('d|4', 'finished')]}
        doc, quarantined = q.repair_rows(doc, {'d|4'}, '2026-12-08T04:00:00Z')
        self.assertEqual(quarantined, [])
        self.assertEqual(doc['matches'][0]['status'], 'finished')
        self.assertNotIn('status_unresolved', doc['matches'][0])

    def test_the_keys_are_read_out_of_the_test_output(self):
        import quarantine_centre_rows as q
        out = "AssertionError: Lists differ: ['postponed|ys:7866|ys:207873'] != []"
        self.assertIn('postponed|ys:7866|ys:207873', q.offending_keys(out))

    def test_a_failure_that_names_no_row_still_stops_the_run(self):
        import quarantine_centre_rows as q
        original = q.run_vocab_test
        q.run_vocab_test = lambda: (1, 'AssertionError: 3 != 4 in resolve_status')
        try:
            self.assertNotEqual(q.main(), 0, 'a failure the gate cannot localise to a row must still fail')
        finally:
            q.run_vocab_test = original


if __name__ == '__main__':
    unittest.main()
