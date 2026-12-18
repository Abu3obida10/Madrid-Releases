"""A score with no page behind it keeps its number and says so, on the centre.

Owner 2026-12-13 (parent): "انشر الرقم ومعاه score_verified: false". The rule this replaces removed the number, and
measured on the served centre at 18:39Z that left 52 of 388 finished rows with no result at all while the score sat
on the same row's live mirror. A card that says "finished" and shows nothing is a claim too.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


class UnprovenScore(unittest.TestCase):
    def test_an_unverified_score_keeps_the_number_and_says_it_is_unproven(self):
        rows = [{'match_key': 'k', 'score_source_state': 'unverified', 'score_home': 0, 'score_away': 1,
                 'score': {'home': 0, 'away': 1, 'source': 'live-lane/365scores'}}]
        self.assertEqual(b.mark_an_unverified_score_in_the_centre(rows), 1)
        r = rows[0]
        self.assertEqual(r['score_home'], 0)
        self.assertEqual(r['score_away'], 1)
        self.assertEqual(r['score']['home'], 0)
        self.assertIs(r['score_verified'], False)
        self.assertEqual(r['score_unproven']['state'], 'unverified')
        self.assertIn('names no page', r['score_unproven']['reason'])

    def test_a_sourced_score_says_it_is_verified(self):
        rows = [{'match_key': 'k', 'score_source_state': 'sourced', 'score_home': 2, 'score_away': 0,
                 'score': {'home': 2, 'away': 0, 'source': 'filgoal'}}]
        self.assertEqual(b.mark_an_unverified_score_in_the_centre(rows), 0)
        self.assertEqual(rows[0]['score_home'], 2)
        self.assertIs(rows[0]['score_verified'], True)

    def test_a_row_with_no_score_gains_no_marker(self):
        rows = [{'match_key': 'k', 'score_home': None, 'score_away': None}]
        self.assertEqual(b.mark_an_unverified_score_in_the_centre(rows), 0)
        self.assertNotIn('score_verified', rows[0])

    def test_an_empty_score_container_is_not_a_published_number(self):
        # 42 upcoming rows carry score: {} - a container that could hold a number, with none in it. Marking those
        # put score_verified: false on a card that shows no result at all.
        rows = [{'match_key': 'k', 'score': {}}]
        self.assertEqual(b.mark_an_unverified_score_in_the_centre(rows), 0)
        self.assertNotIn('score_verified', rows[0])

    def test_a_row_with_no_annotation_at_all_is_published_as_unproven(self):
        # the shape that actually reached the screen: 52 finished rows carried a score and no score_source_state,
        # because the annotation is computed at build time and never written to the row. A guard keyed on the word
        # 'unverified' alone would have missed every one of them.
        rows = [{'match_key': 'k', 'score_source_state': None, 'score_home': 1, 'score_away': 1,
                 'score': {'home': 1, 'away': 1}}]
        self.assertEqual(b.mark_an_unverified_score_in_the_centre(rows), 1)
        self.assertIs(rows[0]['score_verified'], False)
        self.assertEqual(rows[0]['score_unproven']['state'], 'unannotated')
        self.assertEqual(rows[0]['score']['home'], 1)

    def test_a_page_that_states_the_same_score_is_the_proof_the_row_was_missing(self):
        rec = {'match_key': 'k', 'score_home': 1, 'score_away': 2}
        page = {'source_url': 'https://webws.365scores.com/web/game/?gameId=4804775', 'read_at_utc': '2026-12-13T16:00:00Z',
                'page_id': '4804775', 'score_home': 1, 'score_away': 2}
        self.assertTrue(b.name_the_page_a_lane_score_was_read_from(rec, page))
        self.assertEqual(rec['score_read_url'], page['source_url'])
        self.assertEqual(rec['score_read_at_utc'], '2026-12-13T16:00:00Z')

    def test_a_page_that_states_a_different_score_proves_nothing(self):
        # measured 2026-12-13: of 52 numbers with no page, 32 pages carried exactly that score and 20 did not
        rec = {'match_key': 'k', 'score_home': 0, 'score_away': 2}
        page = {'source_url': 'https://webws.365scores.com/web/game/?gameId=4804770', 'read_at_utc': 'x',
                'page_id': '4804770', 'score_home': None, 'score_away': 2}
        self.assertFalse(b.name_the_page_a_lane_score_was_read_from(rec, page))
        self.assertNotIn('score_read_url', rec)

    def test_a_named_page_makes_the_score_sourced_and_a_missing_one_does_not(self):
        rows = [{'match_key': 'a', 'score_home': 1, 'score_away': 2,
                 'score_read_url': 'https://webws.365scores.com/web/game/?gameId=1'},
                {'match_key': 'b', 'score_home': 1, 'score_away': 2}]
        b.annotate_score_source_state(rows)
        self.assertEqual(rows[0]['score_source_state'], 'sourced')
        self.assertEqual(rows[1]['score_source_state'], 'unverified')

    def test_the_old_name_is_gone_so_nothing_can_call_the_dropping_behaviour(self):
        # a second name for one rule is how the two drift apart; the old one is removed, not aliased
        self.assertFalse(hasattr(b, 'drop_an_unverified_score_from_the_centre'))

    def test_the_stamp_names_the_reader(self):
        """2026-12-18 (parent 11:30 EET): `score_read_at_utc` said when a row was read and never who read it, so the
        only question worth asking about the sweeper could not be answered from the file. Measured on the centre:
        128 of 451 stamped rows traced to one record, 37 to the other, and 286 to neither, because both records are
        overwritten every run. The row names its reader in the same write that stamps the clock."""
        rec = {'match_key': 'k', 'score_home': 1, 'score_away': 2}
        page = {'source_url': 'https://webws.365scores.com/web/game/?gameId=1', 'read_at_utc': '2026-12-18T09:00:00Z',
                'page_id': '1', 'score_home': 1, 'score_away': 2}
        self.assertTrue(b.name_the_page_a_lane_score_was_read_from(rec, page, 'sweep'))
        self.assertEqual(rec['score_read_from'], 'sweep')
        self.assertEqual(rec['score_read_at_utc'], '2026-12-18T09:00:00Z')

    def test_a_reader_that_is_not_named_leaves_no_field(self):
        # the caller that does not say who read it does not get an invented name
        rec = {'match_key': 'k', 'score_home': 1, 'score_away': 2}
        page = {'source_url': 'https://x', 'read_at_utc': '2026-12-18T09:00:00Z', 'page_id': '1',
                'score_home': 1, 'score_away': 2}
        self.assertTrue(b.name_the_page_a_lane_score_was_read_from(rec, page))
        self.assertNotIn('score_read_from', rec)


if __name__ == '__main__':
    unittest.main()
