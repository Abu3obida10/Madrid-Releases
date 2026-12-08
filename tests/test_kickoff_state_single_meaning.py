"""kickoff_state says one thing: whether a time exists.

Owner 2026-12-08 (parent, 07:38): the field carried source agreement on rows with a time and time certainty on
rows without one, so seven postponed rows published `kickoff_state: single_source` with no time at all - a value
that reads as a claim about a kickoff nobody had announced. The agreement vocabulary lives in
kickoff_source_agreement now, and kickoff_state is left with the certainty word (not_announced) and nothing else.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as bmc  # noqa: E402
import kickoff_policy as kp  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 5, 0)


class AgreementNeverLandsInKickoffState(unittest.TestCase):
    def test_a_single_source_row_keeps_its_agreement_out_of_kickoff_state(self):
        row = {'match_key': '2026-12-07|17:00|ys:1|ys:2', 'status': 'single-source',
               'kickoff_utc': '2026-12-07T17:00:00Z', 'score': {'home': 1, 'away': 0}}
        bmc.normalise_statuses([row], NOW)
        self.assertEqual(row['kickoff_source_agreement'], 'single_source')
        self.assertNotIn('kickoff_state', row)

    def test_a_corroborated_row_keeps_its_agreement_out_of_kickoff_state(self):
        row = {'match_key': '2026-12-07|17:00|ys:1|ys:2', 'status': 'two-source',
               'kickoff_utc': '2026-12-07T17:00:00Z', 'score': {'home': 1, 'away': 0}}
        bmc.normalise_statuses([row], NOW)
        self.assertEqual(row['kickoff_source_agreement'], 'corroborated')
        self.assertNotIn('kickoff_state', row)

    def test_not_announced_survives_a_clean_pass(self):
        row = {'match_key': '2027-01-15|NA|ys:1|ys:2', 'kickoff_utc': None,
               'kickoff_state': 'not_announced', 'status': 'not_started'}
        bmc.normalise_statuses([row], NOW)
        self.assertEqual(row['kickoff_state'], 'not_announced')
        self.assertIsNone(row.get('kickoff_source_agreement'))

    def test_an_agreement_label_never_overwrites_the_certainty_word(self):
        # the seven postponed rows: no time, and the channels lane still calls them single-source
        row = {'match_key': '2026-12-23|18:00|ys:1|ys:2', 'kickoff_utc': None,
               'kickoff_state': 'not_announced', 'status': 'single-source'}
        bmc.normalise_statuses([row], NOW)
        self.assertEqual(row['kickoff_state'], 'not_announced')
        self.assertEqual(row['kickoff_source_agreement'], 'single_source')

    def test_a_stale_agreement_value_is_moved_out_not_copied(self):
        row = {'match_key': '2026-12-07|17:00|ys:1|ys:2', 'status': 'finished',
               'kickoff_utc': '2026-12-07T17:00:00Z', 'score': {'home': 1, 'away': 0},
               'kickoff_state': 'single_source'}
        bmc.normalise_statuses([row], NOW)
        self.assertEqual(row['kickoff_source_agreement'], 'single_source')
        self.assertNotIn('kickoff_state', row)


class PolicyWritesTheAgreementField(unittest.TestCase):
    def test_a_corrected_pin_writes_the_agreement_and_clears_the_state(self):
        row = {'match_key': '2026-12-15|17:00|ys:189689|ys:8633', 'date': '2026-12-15',
               'kickoff_utc': '2026-12-15T17:00:00Z', 'home_team_id': 189689, 'away_team_id': 8633,
               'status': 'not_started', 'kickoff_state': 'single_source'}
        pins = {'corrections': [{'home_team_id': 189689, 'away_team_id': 8633, 'date': '2026-12-15',
                                 'kickoff_utc': '2026-12-17T20:00:00Z',
                                 'evidence': {'source_url': 'https://www.realavilacf.com/x'}}]}
        counts = kp.apply([row], {}, pins)
        self.assertEqual(counts['corrected'], 1)
        self.assertEqual(row['kickoff_source_agreement'], 'corrected')
        self.assertNotIn('kickoff_state', row)

    def test_the_patch_carries_the_agreement_field_to_the_applier(self):
        row = {'match_key': '2026-12-15|17:00|ys:189689|ys:8633', 'date': '2026-12-15',
               'kickoff_utc': '2026-12-15T17:00:00Z', 'home_team_id': 189689, 'away_team_id': 8633,
               'status': 'not_started'}
        before = [dict(row)]
        pins = {'corrections': [{'home_team_id': 189689, 'away_team_id': 8633, 'date': '2026-12-15',
                                 'kickoff_utc': '2026-12-17T20:00:00Z',
                                 'evidence': {'source_url': 'https://www.realavilacf.com/x'}}]}
        kp.apply([row], {}, pins)
        ops = kp.patch_ops(before, [row])
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]['row']['kickoff_source_agreement'], 'corrected')


if __name__ == '__main__':
    unittest.main()
