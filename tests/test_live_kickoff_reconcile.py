"""A live row's kickoff has to agree with the key it carries, because the key is what the app joins on.

Owner 2026-12-08 (parent, 17:00): rekey_rows moves a row onto the centre's key and changes nothing else, and the
centre's key carries the centre's own HH:MM. Four rows on the published wire held a key that said one time and a
kickoff that said another. These tests use the two shapes that actually happened: a swapped pair under the right
keys, and a not_started row read days ago that the centre has since moved.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import live_from_lane as L  # noqa: E402


def live_row(key, kickoff, status='finished', canon=None, rekeyed_from=None, pair=None):
    row = {'match_key': key, 'kickoff_utc': kickoff, 'date': kickoff[:10], 'status': status,
           'canon': canon or '%s|n:a|n:b' % kickoff}
    if rekeyed_from:
        row['rekeyed_from'] = rekeyed_from
    if pair:
        row['home_id'], row['away_id'] = 'ys:' + pair[0], 'ys:' + pair[1]
    return row


def centre_row(key, kickoff, pair=None):
    row = {'match_key': key, 'kickoff_utc': kickoff}
    if pair:
        row['home_team_id'], row['away_team_id'] = pair[0], pair[1]
    return row


class SwappedPair(unittest.TestCase):
    """80064834 and 19378686: the centre has al-oruba at 12:20 and al-jeel at 12:00, live held the opposite."""

    ORUBA = '2026-12-06|12:20|ys:463259|ys:101917'
    JEEL = '2026-12-06|12:00|ys:67810243|ys:1896040'

    def setUp(self):
        self.rows = [live_row(self.ORUBA, '2026-12-06T12:00:00Z', rekeyed_from='2026-12-06|12:00|al-oruba|al-tai'),
                     live_row(self.JEEL, '2026-12-06T12:20:00Z', rekeyed_from='2026-12-06|12:20|al-jeel|al-anwar')]
        self.centre = [centre_row(self.ORUBA, '2026-12-06T12:20:00Z'),
                       centre_row(self.JEEL, '2026-12-06T12:00:00Z')]

    def test_both_rows_take_the_centre_time_so_key_and_kickoff_agree(self):
        fixed, _unjoined, _amb, _unann = L.reconcile_kickoffs(self.rows, self.centre, at_utc='2026-12-08T17:00:00Z')
        self.assertEqual(fixed, 2)
        for row in self.rows:
            self.assertEqual(row['match_key'][:16].split('|')[-1], row['kickoff_utc'][11:16])

    def test_the_time_the_lane_read_is_kept_on_the_row(self):
        L.reconcile_kickoffs(self.rows, self.centre, at_utc='2026-12-08T17:00:00Z')
        chain = self.rows[0]['kickoff_corrections']
        self.assertIsInstance(chain, list)
        self.assertEqual(chain[-1]['from_utc'], '2026-12-06T12:00:00Z')
        self.assertEqual(chain[-1]['to_utc'], '2026-12-06T12:20:00Z')
        self.assertIn('the centre dates this fixture at', chain[-1]['reason'])
        self.assertEqual(chain[-1]['at_utc'], '2026-12-08T17:00:00Z')

    def test_the_canon_follows_the_corrected_kickoff(self):
        L.reconcile_kickoffs(self.rows, self.centre, at_utc='2026-12-08T17:00:00Z')
        self.assertTrue(self.rows[0]['canon'].startswith('2026-12-06T12:20:00Z'))


class StaleRow(unittest.TestCase):
    """6844006: read on 2026-12-05 under 12-15T17:00Z, and the centre has since moved it to 12-17T20:00Z.

    The key join cannot see this one - the row is filed under a key the centre no longer carries - so the two ys
    team ids are what finds it.
    """

    OLD = '2026-12-15|17:00|ys:189689|ys:8633'
    NEW = '2026-12-17|20:00|ys:189689|ys:8633'

    def test_a_row_the_centre_moved_takes_the_new_key_and_time(self):
        rows = [live_row(self.OLD, '2026-12-15T17:00:00Z', status='not_started', pair=('189689', '8633'))]
        centre = [centre_row(self.NEW, '2026-12-17T20:00:00Z', pair=('189689', '8633'))]
        fixed, unjoined, amb, _unann = L.reconcile_kickoffs(rows, centre, at_utc='2026-12-08T17:00:00Z')
        self.assertEqual((fixed, unjoined, amb), (1, 0, 0))
        self.assertEqual(rows[0]['match_key'], self.NEW)
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-17T20:00:00Z')
        self.assertEqual(rows[0]['rekeyed_from'], self.OLD)
        self.assertEqual(rows[0]['kickoff_corrections'][-1]['from_key'], self.OLD)

    def test_a_pair_the_centre_carries_twice_is_left_alone(self):
        rows = [live_row(self.OLD, '2026-12-15T17:00:00Z', status='not_started', pair=('189689', '8633'))]
        centre = [centre_row(self.NEW, '2026-12-17T20:00:00Z', pair=('189689', '8633')),
                  centre_row('2026-12-20|17:00|ys:189689|ys:8633', '2026-12-20T17:00:00Z',
                             pair=('189689', '8633'))]
        fixed, unjoined, amb, _unann = L.reconcile_kickoffs(rows, centre, at_utc='2026-12-08T17:00:00Z')
        self.assertEqual((fixed, unjoined, amb), (0, 0, 1))
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-15T17:00:00Z')


class KickoffHistory(unittest.TestCase):
    """The chain, not the last value: a month later the question is when the time changed and on whose word."""

    KEY = '2026-12-06|12:20|ys:463259|ys:101917'

    def _row(self):
        return live_row(self.KEY, '2026-12-06T12:00:00Z')

    def test_the_lane_reading_survives_a_second_move_by_the_centre(self):
        row = self._row()
        L.reconcile_kickoffs([row], [centre_row(self.KEY, '2026-12-06T12:20:00Z')], at_utc='2026-12-08T17:00:00Z')
        L.reconcile_kickoffs([row], [centre_row(self.KEY, '2026-12-06T12:35:00Z')], at_utc='2026-12-09T09:00:00Z')
        chain = row['kickoff_corrections']
        self.assertEqual(len(chain), 2)
        self.assertEqual(chain[0]['from_utc'], '2026-12-06T12:00:00Z')
        self.assertEqual(chain[0]['to_utc'], '2026-12-06T12:20:00Z')
        self.assertEqual(chain[0]['at_utc'], '2026-12-08T17:00:00Z')
        self.assertEqual(chain[1]['from_utc'], '2026-12-06T12:20:00Z')
        self.assertEqual(chain[1]['to_utc'], '2026-12-06T12:35:00Z')
        self.assertEqual(chain[1]['at_utc'], '2026-12-09T09:00:00Z')
        self.assertEqual(row['kickoff_utc'], '2026-12-06T12:35:00Z')

    def test_a_run_that_changes_nothing_appends_nothing(self):
        row = self._row()
        centre = [centre_row(self.KEY, '2026-12-06T12:20:00Z')]
        L.reconcile_kickoffs([row], centre, at_utc='2026-12-08T17:00:00Z')
        # the lane reads 12:00 again on the next tick and the centre still says 12:20: the same change, not a new one
        row['kickoff_utc'] = '2026-12-06T12:00:00Z'
        L.reconcile_kickoffs([row], centre, at_utc='2026-12-08T17:30:00Z')
        self.assertEqual(len(row['kickoff_corrections']), 1)
        self.assertEqual(row['kickoff_utc'], '2026-12-06T12:20:00Z')

    def test_a_row_written_before_the_chain_keeps_its_one_correction(self):
        row = self._row()
        row['kickoff_corrected_from'] = {'kickoff_utc': '2026-12-06T12:00:00Z', 'match_key': None,
                                         'reason': 'the centre dates this fixture at 12:20', 'at_utc': '2026-12-08T17:00:00Z'}
        L.reconcile_kickoffs([row], [centre_row(self.KEY, '2026-12-06T12:35:00Z')], at_utc='2026-12-09T09:00:00Z')
        chain = row['kickoff_corrections']
        self.assertEqual(len(chain), 2)
        self.assertEqual(chain[0]['from_utc'], '2026-12-06T12:00:00Z')
        self.assertEqual(chain[0]['at_utc'], '2026-12-08T17:00:00Z')
        self.assertEqual(chain[1]['to_utc'], '2026-12-06T12:35:00Z')
        self.assertNotIn('kickoff_corrected_from', row)


class Untouched(unittest.TestCase):
    def test_a_row_that_already_agrees_is_left_alone(self):
        rows = [live_row('2026-12-06|12:20|ys:1|ys:2', '2026-12-06T12:20:00Z')]
        fixed, unjoined, amb, _unann = L.reconcile_kickoffs(rows, [centre_row(rows[0]['match_key'], '2026-12-06T12:20:00Z')])
        self.assertEqual((fixed, unjoined, amb), (0, 0, 0))
        self.assertNotIn('kickoff_corrections', rows[0])

    def test_a_row_with_no_centre_row_is_counted_not_guessed(self):
        rows = [live_row('2026-12-06|12:20|ys:9|ys:8', '2026-12-06T12:20:00Z')]
        fixed, unjoined, amb, _unann = L.reconcile_kickoffs(rows, [])
        self.assertEqual((fixed, unjoined, amb), (0, 1, 0))
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-06T12:20:00Z')


if __name__ == '__main__':
    unittest.main()


class UnannouncedFixture(unittest.TestCase):
    """Owner 2026-12-09 (parent 15:42): the centre publishes 13 fixtures keyed `date|NA|ys:H|ys:A` - the organiser
    has not announced a kickoff - and the loop built the pair map only for rows that had a time, so none of the 13
    joined a lane row and a read for one of them had no correction path.

    The pair is the identity and is built for every centre row with a key; the time is what `kickoff_utc` gates. A
    lane read may not supply a kickoff nobody announced, and the centre's NA key may not overwrite a row that carries
    a time of its own: the first is inventing a time, the second is deleting one.
    """

    NA_KEY = '2027-01-10|NA|ys:8633|ys:8581'
    LANE_KEY = '2027-01-10|NA|ys:8633|ys:8581'

    def test_a_row_with_no_time_joins_the_fixture_and_keeps_its_time_empty(self):
        rows = [live_row(self.LANE_KEY, '', status='not_started', pair=('8633', '8581'))]
        centre = [centre_row(self.NA_KEY, '', pair=(8633, 8581))]
        fixed, unjoined, amb, unann = L.reconcile_kickoffs(rows, centre, at_utc='2026-12-09T15:42:00Z')
        self.assertEqual((fixed, unjoined, amb, unann), (0, 0, 0, 0))
        self.assertEqual(rows[0]['kickoff_utc'], '')
        self.assertEqual(rows[0]['match_key'], self.LANE_KEY)

    def test_a_row_whose_own_time_differs_is_left_alone_and_counted(self):
        # the lane read a time the centre says was never announced. Neither value may overwrite the other.
        rows = [live_row('2027-01-10|18:00|ys:8633|ys:8581', '2027-01-10T18:00:00Z', status='not_started',
                         pair=('8633', '8581'))]
        centre = [centre_row(self.NA_KEY, '', pair=(8633, 8581))]
        fixed, unjoined, amb, unann = L.reconcile_kickoffs(rows, centre, at_utc='2026-12-09T15:42:00Z')
        self.assertEqual((fixed, unjoined, amb, unann), (0, 0, 0, 1))
        self.assertEqual(rows[0]['kickoff_utc'], '2027-01-10T18:00:00Z')
        self.assertEqual(rows[0]['match_key'], '2027-01-10|18:00|ys:8633|ys:8581')
        self.assertNotIn('kickoff_corrections', rows[0])

    def test_the_pair_is_built_without_a_time_and_the_key_still_joins(self):
        # a lane row filed on an older key for the same pair is moved onto the centre's key, and takes no time with it
        rows = [live_row('2027-01-10|17:00|ys:8633|ys:8581', '', status='not_started', pair=('8633', '8581'))]
        centre = [centre_row(self.NA_KEY, '', pair=(8633, 8581))]
        fixed, unjoined, amb, unann = L.reconcile_kickoffs(rows, centre, at_utc='2026-12-09T15:42:00Z')
        self.assertEqual((fixed, unjoined, amb, unann), (1, 0, 0, 0))
        self.assertEqual(rows[0]['match_key'], self.NA_KEY)
        self.assertEqual(rows[0]['kickoff_utc'], '')
        self.assertEqual(rows[0]['rekeyed_from'], '2027-01-10|17:00|ys:8633|ys:8581')
