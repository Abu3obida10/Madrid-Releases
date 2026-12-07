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
