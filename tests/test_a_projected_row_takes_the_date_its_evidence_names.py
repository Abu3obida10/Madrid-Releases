"""A row seeded onto a date nothing read is moved to the date its channels row's evidence names.

Owner 2026-12-15 02:00 Cairo: the centre published `2026-12-20|16:00|ys:102049|ys:101745` (Raja x Al Ahly) beside
`2026-12-20|16:00|ys:101745|ys:102049` (Al Ahly x Raja). The second row is the second leg: its channels row carries
`kickoff_evidence` naming round 4 on 8 January (maspero), and its own ysscores page 63334573 reads
`Fri, 08 Jan 2027 17:00:00 GMT`. It had been re-keyed onto the first leg's date, so the fixture its evidence names
was published nowhere and the pair appeared twice on 20 December.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402

MASPERO = 'https://www.maspero.eg/sport/2026/10/29/1001674/'


def centre_row(key='2026-12-20|16:00|ys:102049|ys:101745', **extra):
    r = {'match_key': key, 'date': key.split('|')[0], 'kickoff_utc': '2026-12-20T16:00:00Z',
         'source': 'match_channels_projection', 'status': 'not_started',
         'kickoff_evidence': {'state': 'unrecorded'}, 'score': None}
    r.update(extra)
    return r


def channel_row(key='2026-12-20|16:00|ys:102049|ys:101745', time='2027-01-08T17:00:00Z', status='no-source'):
    return {'match_key': key, 'date': key.split('|')[0], 'kickoff_utc': '2026-12-20T16:00:00Z',
            'status': status, 'kickoff_source_time': time,
            'kickoff_evidence': {'source_url': MASPERO}}


class AProjectedRowTakesTheDateItsEvidenceNames(unittest.TestCase):
    def test_the_second_leg_moves_off_the_first_legs_date(self):
        doc = {'matches': [centre_row(), centre_row('2026-12-20|16:00|ys:101745|ys:102049')]}
        chans = [channel_row(), channel_row('2026-12-20|16:00|ys:101745|ys:102049',
                                            time='2026-12-20T16:00:00Z', status='confirmed')]
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, chans), 1)
        moved = doc['matches'][0]
        self.assertEqual(moved['match_key'], '2027-01-08|17:00|ys:102049|ys:101745')
        self.assertEqual(moved['date'], '2027-01-08')
        self.assertEqual(moved['kickoff_utc'], '2027-01-08T17:00:00Z')
        self.assertEqual(moved['date_was'], '2026-12-20')
        self.assertEqual(moved['kickoff_was'], '2026-12-20T16:00:00Z')
        self.assertEqual(moved['kickoff_source'], MASPERO)
        self.assertIn('2026-12-20|16:00|ys:102049|ys:101745', moved['legacy_keys'])
        # the first leg is untouched: its channels row names the date it already carries
        self.assertEqual(doc['matches'][1]['match_key'], '2026-12-20|16:00|ys:101745|ys:102049')

    def test_a_date_with_a_read_behind_it_is_not_moved(self):
        doc = {'matches': [centre_row(kickoff_evidence={'state': 'sourced', 'source_url': MASPERO})]}
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, [channel_row()]), 0)
        self.assertEqual(doc['matches'][0]['match_key'], '2026-12-20|16:00|ys:102049|ys:101745')

    def test_a_settled_match_is_never_sent_into_the_future(self):
        doc = {'matches': [centre_row(score={'home': 1, 'away': 2})]}
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, [channel_row()]), 0)
        doc = {'matches': [centre_row(status='finished')]}
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, [channel_row()]), 0)

    def test_a_row_the_channels_lane_does_not_carry_is_left_alone(self):
        doc = {'matches': [centre_row()]}
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, []), 0)
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, [channel_row(
            key='2026-12-20|16:00|ys:999|ys:888')]), 0)

    def test_a_channel_row_whose_evidence_names_the_same_day_changes_nothing(self):
        doc = {'matches': [centre_row()]}
        chans = [channel_row(time='2026-12-20T16:00:00Z')]
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, chans), 0)

    def test_it_is_idempotent(self):
        doc = {'matches': [centre_row()]}
        chans = [channel_row()]
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, chans), 1)
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(doc, chans), 0)
        self.assertEqual(doc['matches'][0]['match_key'], '2027-01-08|17:00|ys:102049|ys:101745')

    def test_a_channel_row_that_is_itself_settled_does_not_move_anything(self):
        doc = {'matches': [centre_row()]}
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(
            doc, [channel_row(status='finished')]), 0)

    def test_a_channel_row_with_no_evidence_time_does_not_move_anything(self):
        doc = {'matches': [centre_row()]}
        self.assertEqual(b.settle_a_projected_date_against_its_channel_evidence(
            doc, [channel_row(time=None)]), 0)


if __name__ == '__main__':
    unittest.main()
