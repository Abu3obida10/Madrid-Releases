"""A row with no kickoff time says it has no time; it does not say the time came from one source.

Measured 2026-12-11 on 25ae13828: nine La Liga rows on 2027-01-10 carried status `single-source` and
`الموعد من مصدر واحد` while kickoff_utc was null. The round printed one minute for nine fixtures, the slot was
refused as a placeholder, and every other field on those rows already said `not_announced`. A card that prints
status_ar next to a fixture with no time told the user the opposite of the row it came from.

The rule is mechanical: the label follows the value. A row with kickoff_utc null cannot claim a source for a
time, and a row with a time cannot say the time was never announced.
"""
import json
import os
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
CHANNELS = os.path.join(ROOT, 'match_channels.json')

CLAIMS_A_TIME = ('single-source', 'confirmed', 'two-source')


def rows():
    with open(CHANNELS, encoding='utf-8') as f:
        return json.load(f)['matches']


def untimed(row):
    return row.get('kickoff_utc') is None


def has_na_key(row):
    return '|NA|' in str(row.get('match_key'))


class ALabelFollowsItsValue(unittest.TestCase):
    def test_an_na_key_carries_no_time(self):
        for row in rows():
            if has_na_key(row):
                self.assertIsNone(row.get('kickoff_utc'), row.get('match_key'))

    def test_a_row_with_no_time_does_not_claim_a_source(self):
        offenders = [row.get('match_key') for row in rows()
                     if untimed(row) and row.get('status') in CLAIMS_A_TIME]
        self.assertEqual([], offenders)

    def test_a_row_with_no_time_says_it_is_not_announced(self):
        for row in rows():
            if has_na_key(row):
                self.assertEqual('no-source', row.get('status'), row.get('match_key'))
                self.assertNotIn('مصدر واحد', str(row.get('status_ar')), row.get('match_key'))

    def test_the_rule_on_a_row_that_carries_a_time(self):
        # `no-source` on a timed row is a state this file already uses (the time was kept, no page announced
        # it), so the rule runs one way only: no time means no claim of a source, not the reverse.
        timed = {'match_key': '2027-01-10|14:00|ys:1|ys:2', 'kickoff_utc': '2027-01-10T14:00:00Z',
                 'status': 'no-source'}
        self.assertFalse(untimed(timed))
        untimed_row = {'match_key': '2027-01-10|NA|ys:1|ys:2', 'kickoff_utc': None, 'status': 'single-source'}
        self.assertTrue(untimed(untimed_row))
        self.assertIn(untimed_row['status'], CLAIMS_A_TIME)

    def test_the_label_it_replaced_is_kept_beside_it(self):
        # scoped to the rows this rule moved: other rows also carry status_previous single-source for their own
        # reasons (0099 moves two to confirmed), and the count here is about the rows that lost their time
        relabelled = [row for row in rows() if row.get('status_previous') == 'single-source'
                      and row.get('status') == 'no-source']
        self.assertEqual(9, len(relabelled))
        for row in relabelled:
            self.assertTrue(str(row.get('status_note_ar') or '').strip(), row.get('match_key'))

    def test_not_announced_and_no_source_are_one_state(self):
        for row in rows():
            if row.get('kickoff_state') == 'not_announced':
                self.assertEqual('no-source', row.get('status'), row.get('match_key'))


if __name__ == '__main__':
    unittest.main()
