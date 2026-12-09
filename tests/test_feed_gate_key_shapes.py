import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V


def blank():
    return {'errors': [], 'warnings': [], 'metrics': []}


class PostponedKeyShapeIsKnown(unittest.TestCase):
    """Owner 2026-12-07 (parent): the documented third shape postponed|ys:HOME|ys:AWAY is a key the gate knows,
    and only on the row that makes it honest - postponed, with the time unknown. Anything else is still an error."""

    def test_the_postponed_shape_is_accepted_on_a_postponed_row(self):
        r = blank()
        row = {'status': 'postponed', 'kickoff_time_unknown': True, 'date': '2026-12-08', 'legacy_keys': []}
        V.check_key_pattern(r, [('postponed|ys:7866|ys:207873', row)])
        self.assertEqual([e['check'] for e in r['errors']], [])

    def test_the_same_shape_on_a_row_that_is_not_postponed_is_still_an_error(self):
        r = blank()
        row = {'status': 'not_started', 'kickoff_time_unknown': True}
        V.check_key_pattern(r, [('postponed|ys:7866|ys:207873', row)])
        self.assertEqual([e['check'] for e in r['errors']], ['match_key_shape'])

    def test_a_postponed_key_without_ys_ids_is_still_an_error(self):
        r = blank()
        row = {'status': 'postponed', 'kickoff_time_unknown': True}
        V.check_key_pattern(r, [('postponed|had607ef5|h7070a0d7', row)])
        self.assertEqual([e['check'] for e in r['errors']], ['match_key_shape'])

    def test_the_na_shape_is_still_accepted_for_a_finished_row(self):
        r = blank()
        row = {'status': 'finished', 'kickoff_time_unknown': True}
        V.check_key_pattern(r, [('2026-12-05|NA|had607ef5|h7070a0d7', row)])
        self.assertEqual([e['check'] for e in r['errors']], [])


class LegacyKeyOnAPostponedRow(unittest.TestCase):
    """A key that names no kickoff cannot be held to one; the row's own date is the fact it is held to."""

    def test_a_legacy_key_on_the_rows_own_date_is_kept(self):
        r = blank()
        row = {'match_key': 'postponed|ys:7866|ys:207873', 'date': '2026-12-08',
               'legacy_keys': ['2026-12-08|NA|had607ef5|h7070a0d7']}
        V.check_legacy_keys(r, [('postponed|ys:7866|ys:207873', row)], {})
        self.assertEqual([e['check'] for e in r['errors']], [])

    def test_a_legacy_key_from_another_day_is_an_error(self):
        r = blank()
        row = {'match_key': 'postponed|ys:7866|ys:207873', 'date': '2026-12-08',
               'legacy_keys': ['2026-12-05|NA|had607ef5|h7070a0d7']}
        V.check_legacy_keys(r, [('postponed|ys:7866|ys:207873', row)], {})
        self.assertEqual([e['check'] for e in r['errors']], ['legacy_key_other_date'])


class ASatelliteKeyIsCheckedAgainstTheCentreNotItsShape(unittest.TestCase):
    """Owner 2026-12-09 (parent): match_satellite_verified.json copies its match_key from the centre.

    The shape was decided where the key was generated, and the satellite row carries none of the kickoff state the
    NA allowance reads, so asking the shape question here refuses an honest row. On 2026-12-09 one fixture with no
    announced kickoff (key 2026-12-10|NA|ys:101752|ys:101745) turned the gate red that way. The question this file
    can answer is whether the centre publishes the key at all - and that one still fails when the answer is no.
    """

    CENTRE = {'2026-12-10|NA|ys:101752|ys:101745', '2026-12-10|18:00|ys:101752|ys:101745'}

    def test_a_copied_na_key_the_centre_publishes_is_not_an_error(self):
        r = blank()
        row = {'match_key': '2026-12-10|NA|ys:101752|ys:101745', 'home': 'ys:101752', 'away': 'ys:101745'}
        V.check_key_pattern(r, [('2026-12-10|NA|ys:101752|ys:101745', row)], centre_keys=self.CENTRE)
        self.assertEqual(r['errors'], [])

    def test_a_key_the_centre_does_not_publish_is_caught_as_a_named_warning(self):
        # Owner 2026-12-09 (parent): caught, and not a blocking error. The missing fixture is the centre's gap and
        # centre_guard owns that count - the same division channel_name_absent_from_centre already uses.
        r = blank()
        row = {'match_key': '2026-12-10|NA|ys:101752|ys:999999'}
        V.check_key_pattern(r, [('2026-12-10|NA|ys:101752|ys:999999', row)], centre_keys=self.CENTRE)
        self.assertEqual(r['errors'], [])
        self.assertEqual([w['check'] for w in r['warnings']], ['match_key_not_in_centre'])
        self.assertEqual(r['warnings'][0]['count'], 1)
        self.assertEqual(r['warnings'][0]['sample'], ['2026-12-10|NA|ys:101752|ys:999999'])
        self.assertIn("centre_guard", r['warnings'][0]['detail'])
        self.assertFalse(V.is_blocking('match_key_not_in_centre'))

    def test_a_key_the_centre_publishes_is_not_asked_about_its_shape_here(self):
        r = blank()
        centre = {'postponed|ys:7866|ys:207873'}
        V.check_key_pattern(r, [('postponed|ys:7866|ys:207873', {'status': 'postponed'})], centre_keys=centre)
        self.assertEqual(r['errors'], [])

    def test_an_unreadable_centre_says_it_compared_nothing(self):
        r = blank()
        V.check_key_pattern(r, [('2026-12-10|18:00|ys:101752|ys:101745', {})], centre_keys=set())
        self.assertEqual(r['errors'], [])
        self.assertEqual([w['check'] for w in r['warnings']], ['match_key_not_compared'])
