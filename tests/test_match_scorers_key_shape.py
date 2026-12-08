"""A row keyed by team names is moved onto the date|time|ys:<home>|ys:<away> key the rest of the file uses.

Owner 2026-12-09 (parent): 6 of 415 rows in match_scorers.json carried a slug key such as
`2027-01-08|17:00|raja-club-athletic|al-ahly-egypt` while ys_match_id sat in another field, so the row never met the
centre's row for the same fixture. The ids are proved from match_channels.json, never guessed: the record carries the
two ys team ids for the fixture, and the row keeps its own date and time.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_scorers as M  # noqa: E402


CHANNELS = {'matches': [
    {'match_key': '2027-01-08|NA|ys:102049|ys:101745',
     'legacy_keys': ['2027-01-08|17:00|raja-club-athletic|al-ahly-egypt',
                     '2027-01-08|17:00|ys:102049|ys:101605',
                     '2027-01-08|17:00|ys:102049|ys:101745']},
    {'match_key': '2026-11-30|15:30|h3aa82c0e|h94b11d17',
     'legacy_keys': ['2026-11-30|15:30|chile-u17|morocco-u17']},
]}


class KeyShape(unittest.TestCase):

    def test_a_slug_key_is_moved_onto_the_ys_shape(self):
        doc = {'rows': [{'match_key': '2027-01-08|17:00|raja-club-athletic|al-ahly-egypt', 'ys_match_id': '63334573'}]}
        doc, stats = M.rekey_non_id_keys(doc, channels=CHANNELS)
        row = doc['rows'][0]
        self.assertEqual(row['match_key'], '2027-01-08|17:00|ys:102049|ys:101745')
        self.assertEqual(row['match_key_rekeyed_from'], '2027-01-08|17:00|raja-club-athletic|al-ahly-egypt')
        self.assertIn('2027-01-08|17:00|raja-club-athletic|al-ahly-egypt', row['legacy_keys'])
        self.assertEqual(stats['rekeyed'], 1)

    def test_the_row_keeps_its_own_date_and_time(self):
        # the record's own key is a rescheduled NA-time fixture; the row's date and time are what the centre joins on
        doc = {'rows': [{'match_key': '2027-01-08|17:00|raja-club-athletic|al-ahly-egypt'}]}
        doc, _ = M.rekey_non_id_keys(doc, channels=CHANNELS)
        self.assertTrue(doc['rows'][0]['match_key'].startswith('2027-01-08|17:00|'))

    def test_a_key_with_no_ys_pair_is_left_alone_and_counted(self):
        doc = {'rows': [{'match_key': '2026-11-30|15:30|h3aa82c0e|h94b11d17'}]}
        doc, stats = M.rekey_non_id_keys(doc, channels=CHANNELS)
        self.assertEqual(doc['rows'][0]['match_key'], '2026-11-30|15:30|h3aa82c0e|h94b11d17')
        self.assertEqual(stats['unresolved'], 1)
        self.assertNotIn('match_key_rekeyed_from', doc['rows'][0])
        # a row that cannot be proved is recorded as a known limit, not left looking like every other row
        self.assertEqual(doc['rows'][0]['match_key_unresolved']['key'], '2026-11-30|15:30|h3aa82c0e|h94b11d17')
        self.assertIn('without a pair of ys team ids', doc['rows'][0]['match_key_unresolved']['why'])

    def test_a_key_that_is_already_ys_is_untouched(self):
        doc = {'rows': [{'match_key': '2026-12-01|10:00|ys:8699|ys:614354'}]}
        doc, stats = M.rekey_non_id_keys(doc, channels=CHANNELS)
        self.assertEqual(doc['rows'][0]['match_key'], '2026-12-01|10:00|ys:8699|ys:614354')
        self.assertEqual(stats, {'rekeyed': 0, 'unresolved': 0, 'collision': 0})

    def test_a_proved_key_already_used_by_another_row_is_not_doubled(self):
        doc = {'rows': [{'match_key': '2027-01-08|17:00|ys:102049|ys:101745'},
                        {'match_key': '2027-01-08|17:00|raja-club-athletic|al-ahly-egypt'}]}
        doc, stats = M.rekey_non_id_keys(doc, channels=CHANNELS)
        keys = [r['match_key'] for r in doc['rows']]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(stats['collision'], 1)


if __name__ == '__main__':
    unittest.main()
