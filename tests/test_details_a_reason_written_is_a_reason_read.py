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


class AComputedBlockIsAValue(unittest.TestCase):
    """`form` was a retired block and is not one any more.

    It was retired because its only source was a FotMob team page and that source is excluded. It is computed from
    the centre's own finished results now (owner 2026-12-11, parent), so the sweep has nothing to say about it, a
    path under it is a value that can be lost, and a row that publishes fewer results excuses the loss with a state
    from the build's own vocabulary (`insufficient_history`) instead of with a sentence about a page.
    """

    def test_the_sweep_leaves_a_computed_block_alone(self):
        doc = {'form': {'home': {'last5': [{'result': 'W'}]}},
               'has': {'form': True, 'venue': True}}
        B.retire_a_block_with_no_permitted_source(doc)
        self.assertIn('form', doc)
        self.assertTrue(doc['has']['form'])
        self.assertIsNone((doc.get('absent') or {}).get('form'))

    def test_a_path_under_it_is_a_value_that_can_be_lost(self):
        self.assertTrue(B.is_loss('form'))
        self.assertTrue(B.is_loss('form.home.last5[0].result'))
        self.assertTrue(B.is_loss('venue.name_ar'))

    def test_insufficient_history_excuses_the_loss(self):
        doc = {'absent': {'form': 'insufficient_history: the centre holds no finished match before this one '
                                   'for the home team (0)'}}
        self.assertTrue(B.absent_says_why(doc, 'form'))
        self.assertTrue(B.absent_says_why(doc, 'form.home.last5[0].result'))
        doc = {'absent': {'form': 'team_not_in_centre: the centre names this team nowhere'}}
        self.assertTrue(B.absent_says_why(doc, 'form'))


if __name__ == '__main__':
    unittest.main()
