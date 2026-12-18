"""One status vocabulary: the words a lane writes and the words a comparison asks for are the same list.

Owner 2026-12-13 (parent): `apply_live` protected a verified result from being demoted by a schedule word, and it
asked for the words ('scheduled', 'not_started', 'delayed'). The live lane writes 'NS' (scripts/live_job.py:360
TICK_STATUS = {'not_started': 'NS'}). Measured on this tree: a row carrying a verified 2-1 whose tick says 'NS' came
out of the centre as status 'NS' - a word the app has no state for - while the same row with the tick saying
'not_started' came out 'finished'. The guard fired for three words nobody writes and missed the one that is written.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402
import status_vocab  # noqa: E402


class OneVocabulary(unittest.TestCase):
    def test_the_word_the_lane_writes_and_the_word_the_comparison_asks_for_are_the_same_state(self):
        self.assertEqual(status_vocab.canonical('NS'), 'not_started')
        self.assertEqual(status_vocab.canonical('not_started'), 'not_started')
        self.assertEqual(status_vocab.canonical('FT'), 'finished')
        self.assertEqual(status_vocab.canonical('finished'), 'finished')
        self.assertEqual(status_vocab.canonical('HT'), 'live')
        self.assertEqual(status_vocab.canonical('POSTPONED'), 'postponed')

    def test_an_unknown_word_is_unknown_and_never_a_silent_finished(self):
        self.assertEqual(status_vocab.canonical(''), 'unknown')
        self.assertEqual(status_vocab.canonical(None), 'unknown')
        self.assertEqual(status_vocab.canonical('something_new'), 'unknown')

    def test_a_verified_result_is_not_demoted_by_the_word_the_lane_writes(self):
        rec = {'match_key': 'k', 'status': 'not_started', 'score_home': 2, 'score_away': 1,
               'score': {'home': 2, 'away': 1, 'verified_url': 'https://example.test/page'}}
        b.apply_live(rec, {'status': 'NS', 'status_source': 'schedule'}, {})
        self.assertEqual(rec['status'], 'finished')

    def test_a_schedule_word_still_demotes_a_row_with_no_verified_result(self):
        # the guard is about a proved result, not about keeping every row finished
        rec = {'match_key': 'k', 'status': 'live', 'score_home': None, 'score_away': None}
        b.apply_live(rec, {'status': 'NS', 'status_source': 'schedule'}, {})
        self.assertEqual(rec['status'], 'not_started')

    def test_the_word_the_lane_writes_never_reaches_the_card(self):
        # the lane's word for a fixture that has not been played is 'NS'; the app has no state for it
        rec = {'match_key': 'k', 'status': 'not_started', 'score_home': None, 'score_away': None}
        b.apply_live(rec, {'status': 'NS', 'status_source': 'live'}, {})
        self.assertEqual(rec['status'], 'not_started')
        rec2 = {'match_key': 'k', 'status': 'live', 'score_home': 1, 'score_away': 0}
        b.apply_live(rec2, {'status': 'FT', 'status_source': 'live'}, {})
        self.assertEqual(rec2['status'], 'finished')

    def test_a_word_nobody_has_seen_is_kept_and_marked_not_read_as_a_result(self):
        rec = {'match_key': 'k', 'status': 'not_started', 'score_home': None, 'score_away': None}
        b.apply_live(rec, {'status': 'WALKOVER', 'status_source': 'live'}, {})
        self.assertEqual(rec['status'], 'WALKOVER')
        self.assertEqual(rec['status_unknown_word'], 'WALKOVER')

    def test_a_result_the_source_read_is_not_demoted_either(self):
        # status_source is the schedule's own word, so the tick is not a live read and cannot move the row
        rec = {'match_key': 'k', 'status': 'not_started', 'score_home': 0, 'score_away': 0,
               'score': {'home': 0, 'away': 0, 'verified_url': 'https://example.test/page'}}
        b.apply_live(rec, {'status': 'NS', 'status_source': 'schedule'}, {})
        self.assertEqual(rec['status'], 'finished')


class NoRowIsPublishedWithoutAState(unittest.TestCase):
    """The rule changed on the owner's word, so this test changed with it - it measures the new contract, not a pass.

    2026-12-14 (parent): this pass used to answer a passed kickoff with `status: "unknown"`. `unknown` is not one of
    the four words the app knows, and it reads any other value as not_started, so two fixtures from 2026-12-10 were
    drawn as matches still to come and the gate refused the file (status_not_in_app_vocabulary - 2). The kickoff that
    has not passed is still not_started, which is true; the one that passed keeps its null and its reason, and
    drop_rows_the_app_cannot_place removes it once it is more than three hours old.
    """

    def test_a_row_with_no_status_says_which_state_it_is_in(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 13, 18, 0, tzinfo=dt.timezone.utc)
        rows = [{'match_key': 'ahead', 'kickoff_utc': '2026-12-13T20:00:00Z'},
                {'match_key': 'passed', 'kickoff_utc': '2026-12-13T17:00:00Z'},
                {'match_key': 'stated', 'kickoff_utc': '2026-12-10T18:00:00Z', 'status': 'finished'}]
        counts = b.no_row_is_published_without_a_state(rows, now=now)
        self.assertEqual(rows[0]['status'], 'not_started')
        # Owner 2026-12-18 (parent 02:41 Cairo): "ممنوع توسيع القاموس بـunknown وممنوع postponed كتخمين. قيمة واحدة
        # مشتركة، والغياب يبقى في السكور مش في الحالة." A kickoff that has passed is a fixture that is over, so the
        # word is `finished` - one of the four the app knows - and the row says in words that the score is the part
        # that is missing. Measured before this: 2 rows from 2026-12-10 carried `unknown` and the app drew them as
        # matches still to come.
        self.assertEqual(rows[1]['status'], 'finished')
        self.assertEqual(rows[2]['status'], 'finished')
        self.assertEqual(counts, {'not_started': 1, 'finished': 1})
        self.assertEqual(rows[1]['status_absent']['state'], 'finished')
        self.assertIn('score is the part that is missing', rows[1]['status_absent']['reason'])
        self.assertIn('score_absent_reason', rows[1], 'the absence moves to the score, not to the state')
        self.assertNotIn('status_absent', rows[2])

    def test_the_two_passes_together_leave_no_word_outside_the_app_vocabulary(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 13, 18, 0, tzinfo=dt.timezone.utc)
        rows = [{'match_key': 'ahead', 'kickoff_utc': '2026-12-13T20:00:00Z'},
                {'match_key': 'passed', 'kickoff_utc': '2026-12-10T18:00:00Z'}]
        b.no_row_is_published_without_a_state(rows, now=now)
        b.drop_rows_the_app_cannot_place(rows, now=now)
        # every row that survives either carries a word the app knows or says on itself why it has none; nothing is
        # dropped for a word the build wrote and explained (run 3023: 185 rows, publish stopped by the ceiling)
        self.assertEqual(len(rows), 2)
        for rec in rows:
            self.assertTrue(rec.get('status') in b.APP_STATUSES or rec.get('status_absent')
                            or str(rec.get('status_unresolved') or '').strip())


if __name__ == '__main__':
    unittest.main()
