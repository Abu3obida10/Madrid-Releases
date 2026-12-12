"""A coaches block that carries a photograph and no name is not a coach.

`coaches` is built from a team page that also hands back the coach's photograph, so a page that gives the photo and
no name leaves the block non-empty. `bool(doc.get('coaches'))` read that photograph as a coach: on the served index
at 2026-12-10T02:09:48Z `coverage_counts.coaches.present` was 729 while 725 rows named a coach on either side, and
the four extra rows carried `photo` and nothing else. The same question one level down applies to a venue: a block
with a city and no ground name is not a ground.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as B

PHOTO = 'https://images.fotmob.com/image_resources/playerimages/1689174.png'


class ABlockIsNotAValue(unittest.TestCase):
    def test_a_photograph_is_not_a_coach(self):
        block = {'home': {'photo': PHOTO}, 'away': {'photo': PHOTO}}
        self.assertFalse(B.block_has_value('coaches', block))

    def test_one_named_side_is_a_coach(self):
        block = {'home': {'photo': PHOTO}, 'away': {'name_latin': 'Filipe Nzanza'}}
        self.assertTrue(B.block_has_value('coaches', block))

    def test_an_arabic_name_alone_is_a_coach(self):
        self.assertTrue(B.block_has_value('coaches', {'home': {'name_ar': 'سامي إلسوداني'}}))

    def test_an_empty_side_is_not_a_coach(self):
        self.assertFalse(B.block_has_value('coaches', {'home': {}, 'away': {}}))

    def test_a_city_is_not_a_ground(self):
        self.assertFalse(B.block_has_value('venue', {'city': 'Doha', 'capacity': 1500}))

    def test_a_named_ground_is_a_ground(self):
        self.assertTrue(B.block_has_value('venue', {'name_latin': 'ASPIRE Academy Pitch 2'}))
        self.assertTrue(B.block_has_value('venue', {'name_ar': 'استاد السويس'}))

    def test_booleans_pass_through_so_the_index_has_map_can_be_read(self):
        self.assertTrue(B.block_has_value('coaches', True))
        self.assertFalse(B.block_has_value('coaches', False))

    def test_a_referee_counts_when_its_name_may_be_published(self):
        # 2026-12-12: `referee` got a rule of its own (`_referee_name_is_publishable`) and this test kept the plain
        # one, so it has been red on main since: a Latin name with no recorded permitted source is not a referee a
        # reader may use, and counting it as one published 8 fixtures inside 72 hours with `coverage.referee:
        # present` and no usable name. Measured on the served index at 12:26:50Z: of the 527 rows counted absent on
        # the referee, 0 hold a Latin name at all - all 527 carry no referee block - so the rule changes no number
        # today and the expectation was the stale half, not the rule.
        self.assertTrue(B.block_has_value('referee', {'name_ar': 'محمد عادل'}))
        self.assertTrue(B.block_has_value('referee', {
            'name_latin': 'Abdou Abdel Mefire',
            'provenance': {'name_latin': {'source_url': 'https://www.365scores.com/game/1'}}}))
        self.assertFalse(B.block_has_value('referee', {'name_latin': 'Abdou Abdel Mefire'}),
                         'a Latin name with no recorded source is not a permitted source')
        self.assertFalse(B.block_has_value('referee', {
            'name_latin': 'Abdou Abdel Mefire',
            'provenance': {'name_latin': {'source_url': 'not_permitted_source'}}}))
        self.assertFalse(B.block_has_value('referee', None))


class TheRowSaysWhyItIsNotACoach(unittest.TestCase):
    def test_a_photo_only_block_gets_the_state_and_the_sentence(self):
        doc = {'coaches': {'home': {'photo': PHOTO}, 'away': {'photo': PHOTO}}}
        self.assertEqual(1, B.state_coach_photo_only(doc))
        self.assertEqual('photo_without_a_name', doc['absent']['coaches'])
        self.assertIn('photograph', doc['absent_reason']['coaches'])

    def test_a_named_block_is_left_alone(self):
        doc = {'coaches': {'home': {'name_latin': 'Samy Elsoudany'}}}
        self.assertEqual(0, B.state_coach_photo_only(doc))
        self.assertNotIn('absent', doc)

    def test_a_block_that_already_states_why_keeps_its_reason(self):
        doc = {'coaches': {'home': {'photo': PHOTO}}, 'absent': {'coaches': 'no_source'}}
        B.state_coach_photo_only(doc)
        self.assertEqual('no_source', doc['absent']['coaches'])

    def test_no_coaches_block_is_not_touched(self):
        doc = {'venue': {'name_ar': 'استاد السويس'}}
        self.assertEqual(0, B.state_coach_photo_only(doc))
        self.assertNotIn('absent', doc)

    def test_the_state_counts_as_checked_absent_not_as_a_defect(self):
        self.assertIn('photo_without_a_name', B.SOURCE_ANSWER_TOKENS)
        self.assertEqual('checked_absent', B.field_state(False, 'photo_without_a_name'))

    def test_coverage_reads_the_value_and_not_the_block(self):
        has = {'coaches': {'home': {'photo': PHOTO}}}
        cov = B.coverage_from_has(has, {'coaches': 'photo_without_a_name'})
        self.assertEqual('checked_absent', cov['coaches']['state'])

    def test_coverage_from_the_index_has_map_still_reads_a_boolean(self):
        cov = B.coverage_from_has({'coaches': False}, {'coaches': 'photo_without_a_name'})
        self.assertEqual('checked_absent', cov['coaches']['state'])
        self.assertEqual('present', B.coverage_from_has({'coaches': True}, {})['coaches']['state'])

    def test_a_stopped_row_explains_the_state_in_words(self):
        why = B.stop_reason('coaches', {'coaches': 'photo_without_a_name'}, [])
        self.assertIn('photograph', why)


class ARowAsItIsServed(unittest.TestCase):
    def test_a_carried_row_stops_counting_a_photograph_as_a_coach(self):
        doc = {'coaches': {'home': {'photo': PHOTO}, 'away': {'photo': PHOTO}}}
        rows = {'k': {'has': {'coaches': True}, 'absent': {}, 'coverage': {'coaches': 'present'}}}
        self.assertEqual(1, B.coach_photo_only_rows(rows, {'k': doc}))
        self.assertFalse(rows['k']['has']['coaches'])
        self.assertEqual('checked_absent', rows['k']['coverage']['coaches'])
        self.assertEqual('photo_without_a_name', rows['k']['absent']['coaches'])

    def test_a_row_that_names_a_coach_is_not_touched(self):
        doc = {'coaches': {'home': {'name_latin': 'Samy Elsoudany'}}}
        rows = {'k': {'has': {'coaches': True}, 'absent': {}, 'coverage': {'coaches': 'present'}}}
        self.assertEqual(0, B.coach_photo_only_rows(rows, {'k': doc}))
        self.assertTrue(rows['k']['has']['coaches'])
        self.assertEqual('present', rows['k']['coverage']['coaches'])

    def test_a_row_that_serves_no_coaches_block_is_left_alone(self):
        rows = {'k': {'has': {'coaches': False}, 'absent': {'coaches': 'no_source'}}}
        self.assertEqual(0, B.coach_photo_only_rows(rows, {}))
        self.assertEqual('no_source', rows['k']['absent']['coaches'])


if __name__ == '__main__':
    unittest.main()
