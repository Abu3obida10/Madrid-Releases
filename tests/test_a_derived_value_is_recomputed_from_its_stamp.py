"""The last pass before the derived guard recomputes a value from the stamp beside it.

Owner 2026-12-14 (parent): four values outlived their stamp after the commentators fix - `said_by` on two rows where
the lane's pair named a source and the row named none, and `channel_state` on two rows saying `announced` with no
channel line on the row. The fix is the order, not a recorded value and not a mark.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


class TheValueIsRecomputedFromItsStamp(unittest.TestCase):
    def test_a_row_with_no_channel_line_takes_the_lanes_own_pair(self):
        rows = [{'match_key': 'k', 'channel_state': 'announced'}]
        channels = [{'match_key': 'k', 'pairs': [{'channel': 'تطبيق ثمانية', 'commentator': None}]}]
        counts = b.settle_derived_fields_from_their_stamps(rows, channels)
        self.assertEqual(counts['channel_line_restored'], 1)
        self.assertEqual(rows[0]['channel_ar'], 'تطبيق ثمانية')
        self.assertEqual(rows[0]['channel_ar_from'], 'match_channels.pairs')

    def test_a_credit_the_row_does_not_name_is_taken_from_the_pair(self):
        rows = [{'match_key': 'k', 'channel_ar': 'ستارزبلاي',
                 'commentator_provenance': {'source': 'live_lane_commentator', 'said_by_absent': 'no_pair'}}]
        channels = [{'match_key': 'k', 'pairs': [{'channel': 'ستارزبلاي', 'commentator': 'عيسى الحربي',
                                                  'commentator_source': 'ysscores'}]}]
        counts = b.settle_derived_fields_from_their_stamps(rows, channels)
        self.assertEqual(counts['credit_restored'], 1)
        self.assertEqual(rows[0]['commentator_provenance']['said_by'], 'ysscores')
        self.assertEqual(rows[0]['commentator_provenance']['said_by_from'], 'match_channels.pairs')

    def test_a_channel_line_the_row_already_has_is_never_replaced(self):
        rows = [{'match_key': 'k', 'channel_ar': 'بي إن سبورت HD', 'channel_state': 'announced'}]
        channels = [{'match_key': 'k', 'pairs': [{'channel': 'قناة تانية'}]}]
        counts = b.settle_derived_fields_from_their_stamps(rows, channels)
        self.assertEqual(counts['channel_line_restored'], 0)
        self.assertEqual(rows[0]['channel_ar'], 'بي إن سبورت HD')

    def test_a_state_with_no_channel_anywhere_is_counted_and_no_word_is_invented(self):
        # Owner 2026-12-16 20:32 (publisher): the counter this test read, `no_pair_to_ask`, was removed on purpose
        # in ee7aaa170 (2026-12-15, parent 16:07): "it counted a contradiction and let it publish". The row is
        # refused by refuse_an_announced_channel_with_no_name before save_feed now, so there is nothing left to
        # count here. What the pass still owes is that it invents no word: no channel_ar, state unchanged.
        rows = [{'match_key': 'k', 'channel_state': 'announced'}]
        channels = [{'match_key': 'k', 'pairs': []}]
        counts = b.settle_derived_fields_from_their_stamps(rows, channels)
        self.assertNotIn('no_pair_to_ask', counts)
        self.assertNotIn('channel_ar', rows[0])
        self.assertEqual(rows[0]['channel_state'], 'announced')

    def test_a_row_the_lane_does_not_carry_is_left_alone(self):
        rows = [{'match_key': 'other', 'channel_state': 'announced'}]
        counts = b.settle_derived_fields_from_their_stamps(rows, [{'match_key': 'k', 'pairs': []}])
        # `no_pair_to_ask` is gone (ee7aaa170); a row the lane does not carry restores nothing.
        self.assertEqual(counts, {'channel_line_restored': 0, 'credit_restored': 0})


    def test_a_kind_left_over_a_replaced_url_is_recomputed_from_the_url(self):
        rows = [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://www.ysscores.com/ar/match/5970221/x',
            'source_kind': 'list_page'}}]
        counts = b.settle_derived_fields_from_their_stamps(rows, [])
        self.assertEqual(counts['kind_recomputed'], 1)
        self.assertEqual(rows[0]['commentator_provenance']['source_kind'], 'match_page')

    def test_a_url_that_is_a_page_of_many_says_list_page(self):
        rows = [{'match_key': 'k', 'commentator_provenance': {
            'source_url': 'https://www.ysscores.com/ar/channels', 'source_kind': 'match_page'}}]
        b.settle_derived_fields_from_their_stamps(rows, [])
        self.assertEqual(rows[0]['commentator_provenance']['source_kind'], 'list_page')

    def test_a_row_with_no_url_keeps_no_kind(self):
        rows = [{'match_key': 'k', 'commentator_provenance': {'source_url': '', 'source_kind': 'match_page'}}]
        b.settle_derived_fields_from_their_stamps(rows, [])
        self.assertNotIn('source_kind', rows[0]['commentator_provenance'])


    def test_a_state_that_still_says_none_beside_a_named_channel_is_recomputed(self):
        rows = [{'match_key': 'k', 'channel_ar': 'بي إن سبورت HD', 'channel_state': 'not_announced_yet'}]
        counts = b.settle_derived_fields_from_their_stamps(rows, [])
        self.assertEqual(counts['state_recomputed'], 1)
        self.assertEqual(rows[0]['channel_state'], 'announced')
        self.assertEqual(rows[0]['channel_state_from'], 'channel_ar')

    def test_a_state_that_already_says_announced_is_left_alone(self):
        rows = [{'match_key': 'k', 'channel_ar': 'بي إن سبورت HD', 'channel_state': 'announced'}]
        counts = b.settle_derived_fields_from_their_stamps(rows, [])
        self.assertNotIn('state_recomputed', counts)


if __name__ == '__main__':
    unittest.main()
