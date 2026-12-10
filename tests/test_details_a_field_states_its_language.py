"""A value is published under the field for the script it is written in.

Pages answer in whatever language they are asked in, so a Latin ground name could sit under `name_ar` and an
Arabic referee under `name_latin`. The screen then draws a Latin string in an Arabic font slot, and the file claims
a language the value is not written in. The script decides the field: the other field is left empty with a reason,
never filled with a copy or with an invented spelling. When both fields already state different names, nothing is
overwritten - two names for one thing is a question for a person.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))
import build_match_details_feed as b  # noqa: E402


class LatinInTheArabicField(unittest.TestCase):
    def test_a_latin_ground_name_moves_to_name_latin(self):
        doc = {'venue': {'name_latin': None, 'name_ar': 'The Falkirk Stadium', 'name_ar_source': 'source',
                         'provenance': {'name_ar': {'source': '365scores game endpoint', 'read_at_utc': 't'}}},
               'absent': {}}
        out = b.a_field_states_the_language_it_is_in(doc)
        self.assertIn('venue.name_ar', out['moved'])
        self.assertEqual(doc['venue']['name_latin'], 'The Falkirk Stadium')
        self.assertNotIn('name_ar', doc['venue'])
        self.assertEqual(doc['venue']['name_ar_absent'], 'wrong_language')
        self.assertIn('venue.name_ar', doc['absent'])
        self.assertIn('name_latin', doc['venue']['provenance'])
        self.assertNotIn('name_ar', doc['venue']['provenance'])

    def test_a_latin_value_does_not_overwrite_a_different_latin_name(self):
        doc = {'venue': {'name_latin': 'Falkirk Stadium', 'name_ar': 'The Falkirk Stadium'}, 'absent': {}}
        out = b.a_field_states_the_language_it_is_in(doc)
        self.assertEqual(out['moved'], [])
        self.assertIn('venue.name_ar', out['conflicts'])
        self.assertEqual(doc['venue']['name_latin'], 'Falkirk Stadium')
        self.assertEqual(doc['venue']['name_ar'], 'The Falkirk Stadium')
        self.assertIn('venue.name_ar', doc['name_language_conflicts'])

    def test_a_latin_copy_of_the_same_name_is_removed_not_duplicated(self):
        doc = {'venue': {'name_latin': 'Falkirk', 'name_ar': 'Falkirk'}, 'absent': {}}
        out = b.a_field_states_the_language_it_is_in(doc)
        self.assertIn('venue.name_ar', out['removed'])
        self.assertNotIn('name_ar', doc['venue'])
        self.assertEqual(doc['venue']['name_latin'], 'Falkirk')


class ArabicInTheLatinField(unittest.TestCase):
    def test_an_arabic_referee_keeps_name_ar_and_leaves_name_latin_empty(self):
        doc = {'referee': {'name_ar': 'آندي مادلي', 'name_latin': 'آندي مادلي',
                           'name_latin_script': 'ar',
                           'provenance': {'name_ar': {'source': 's', 'read_at_utc': 't'},
                                          'name_latin': {'source': 's', 'read_at_utc': 't'}}},
               'absent': {}}
        out = b.a_field_states_the_language_it_is_in(doc)
        self.assertIn('referee.name_latin', out['removed'])
        self.assertIsNone(doc['referee']['name_latin'])
        self.assertEqual(doc['referee']['name_ar'], 'آندي مادلي')
        self.assertNotIn('name_latin_script', doc['referee'])
        self.assertNotIn('name_latin', doc['referee']['provenance'])
        self.assertIn('referee.name_latin', doc['absent'])

    def test_an_arabic_value_with_no_arabic_field_moves(self):
        doc = {'referee': {'name_ar': None, 'name_latin': 'دارين انجلاند'}, 'absent': {}}
        out = b.a_field_states_the_language_it_is_in(doc)
        self.assertIn('referee.name_latin', out['moved'])
        self.assertEqual(doc['referee']['name_ar'], 'دارين انجلاند')
        self.assertIsNone(doc['referee']['name_latin'])
        self.assertIn('referee.name_latin', doc['absent'])

    def test_two_different_names_are_left_alone(self):
        doc = {'referee': {'name_ar': 'أحمد', 'name_latin': 'محمود'}, 'absent': {}}
        out = b.a_field_states_the_language_it_is_in(doc)
        self.assertIn('referee.name_latin', out['conflicts'])
        self.assertEqual(doc['referee']['name_latin'], 'محمود')


class CoachesAndPlayers(unittest.TestCase):
    def test_a_latin_coach_name_moves_and_an_arabic_one_stays(self):
        doc = {'coaches': {'home': {'name_ar': 'Pep Guardiola', 'name_latin': None},
                           'away': {'name_ar': 'كارلو أنشيلوتي', 'name_latin': None}},
               'absent': {}}
        out = b.a_field_states_the_language_it_is_in(doc)
        self.assertIn('coaches.home.name_ar', out['moved'])
        self.assertEqual(doc['coaches']['home']['name_latin'], 'Pep Guardiola')
        self.assertEqual(doc['coaches']['away']['name_ar'], 'كارلو أنشيلوتي')
        self.assertIsNone(doc['coaches']['away'].get('name_latin'))

    def test_a_mixed_script_value_is_left_untouched(self):
        doc = {'venue': {'name_ar': 'ملعب Stade 5 Juillet', 'name_latin': None}, 'absent': {}}
        b.a_field_states_the_language_it_is_in(doc)
        self.assertEqual(doc['venue']['name_ar'], 'ملعب Stade 5 Juillet')



class TheKeysThisBuildWritesAboutItsOwnWork(unittest.TestCase):
    def test_the_two_keys_are_metadata_for_both_readers(self):
        # A key this build writes for its own bookkeeping is not a value a page states. When a document's conflicts
        # are all resolved, `name_language_conflicts` goes away; if the stop rule does not know the key is this
        # build's own, it reads the disappearance as a lost field and freezes the row on the cycle that cleaned it.
        for key in ('name_language_fixes', 'name_language_conflicts'):
            self.assertIn(key, b.BUILD_METADATA)
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts', 'feed_gate'))
        import validate_feeds as v
        for key in ('name_language_fixes', 'name_language_conflicts'):
            self.assertIn(key, v.BUILD_METADATA_FIELDS)


if __name__ == '__main__':
    unittest.main()
