"""A reason the build writes is a reason the stop rule reads, for every field.

`absent_says_why()` answered for `h2h` and nothing else. The build wrote `absent.form = no_team_page` on 21 rows and
the stop rule froze every one of them anyway, because the sentence it had just written was never read. Measured on
the served set at 2026-12-10T22:59:56Z: 49 of the 153 rows that stay frozen after the two open patches are held by
one field alone, and 21 of those 49 are `form`.

Two things are tested here, and they pull in opposite directions on purpose: a state from the build's own
vocabulary excuses the loss, and text that is not one of those states does not. `probed_empty` is the third case -
the page was read and did not carry the value, which is a real loss and still stops the row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402


class AWrittenStateExcusesTheLoss(unittest.TestCase):
    def test_the_build_vocabulary_is_honoured_at_the_fields_own_path(self):
        doc = {'absent': {'form': 'no_team_page'}}
        self.assertTrue(B.absent_says_why(doc, 'form'))
        doc = {'absent': {'round': 'removed_unwitnessed: the centre withdrew it'}}
        self.assertTrue(B.absent_says_why(doc, 'round'))

    def test_the_state_on_the_block_answers_for_the_path_below_it(self):
        doc = {'absent': {'teams': 'no_team_page'}}
        self.assertTrue(B.absent_says_why(doc, 'teams.home.squad'))

    def test_text_that_is_not_a_state_is_not_a_reason(self):
        doc = {'absent': {'venue': 'we could not get it this time, sorry'}}
        self.assertFalse(B.absent_says_why(doc, 'venue'))

    def test_the_one_state_that_is_a_real_loss_still_stops(self):
        # the page that states the field was read this cycle and did not carry it
        doc = {'absent': {'venue': 'probed_empty'}}
        self.assertFalse(B.absent_says_why(doc, 'venue'))

    def test_the_head_to_head_behaviour_is_unchanged(self):
        self.assertTrue(B.absent_says_why({'absent': {'h2h': 'any sentence at all'}}, 'h2h'))
        self.assertFalse(B.absent_says_why({'absent': {}}, 'h2h'))


class ARetiredBlockIsNotALoss(unittest.TestCase):
    def test_the_retired_block_leaves_the_document_and_says_why(self):
        doc = {'form': {'home': {'last5': [{'result': 'W'}]}}, 'form_identity': {'home': {}},
               'has': {'form': True, 'venue': True}}
        B.retire_a_block_with_no_permitted_source(doc)
        self.assertNotIn('form', doc)
        self.assertNotIn('form_identity', doc)
        self.assertIn('source_not_permitted', doc['absent']['form'])
        self.assertFalse(doc['has']['form'])
        self.assertTrue(doc['has']['venue'])

    def test_no_path_under_it_is_a_loss(self):
        self.assertFalse(B.is_loss('form'))
        self.assertFalse(B.is_loss('form.home.last5[0].result'))
        # and a field that is not retired is still judged
        self.assertTrue(B.is_loss('venue.name_ar'))


if __name__ == '__main__':
    unittest.main()
