"""A baseline records the stamp of the file it was taken from.

Owner 2026-12-08 (parent): expected_lineups.json sat frozen for sixteen hours, the baseline was taken from that
frozen copy, and the first build after it unfroze reported `records 99 -> 70` and `complete 100% -> 51.4%` as
regressions against a state that no longer existed. A baseline is only a reference if the reader can tell whether
the file behind it was fresh.

So every file's entry in the baseline now carries `baseline_from_ts`, taken from the file's own stamp, and every
file's result in health.json carries `source_stamp` - the same value, so the two can be compared without opening
the file again.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, HERE)
from feed_gate import validate_feeds as V  # noqa: E402
from test_feed_gate_blocking_split import centre, centre_row, gate  # noqa: E402


class TheStampComesFromTheFile(unittest.TestCase):
    def test_updated_at_is_used(self):
        self.assertEqual(V.source_stamp_of({'updated_at': '2026-12-08T10:45:40Z'}), '2026-12-08T10:45:40Z')

    def test_it_falls_back_through_the_other_names(self):
        for key in ('generated_at', 'cycle_at', 'written_at'):
            self.assertEqual(V.source_stamp_of({key: '2026-12-08T01:02:03Z'}), '2026-12-08T01:02:03Z')

    def test_a_value_that_is_not_a_string_is_not_a_stamp(self):
        self.assertEqual(V.source_stamp_of({'updated': {'at': '2026-12-08T00:00:00Z'}}), '')

    def test_a_file_that_says_nothing_says_nothing(self):
        self.assertEqual(V.source_stamp_of({}), '')
        self.assertEqual(V.source_stamp_of(None), '')


class TheBaselineCarriesIt(unittest.TestCase):
    def test_the_written_baseline_has_the_stamp_beside_the_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status='FT', kickoff_utc='2026-12-07T18:00:00Z')])
            gate(tmp, only='match_center.json', extra=['--update-baseline', '--force-baseline'])
            path = os.path.join(tmp, 'health', 'baseline.json')
            self.assertTrue(os.path.exists(path), 'the run should have written a baseline')
            with open(path, encoding='utf-8') as f:
                base = json.load(f)
            entry = base['files']['match_center.json']
            self.assertIn('baseline_from_ts', entry)
            self.assertTrue(entry['baseline_from_ts'], 'the fixture file carries an updated_at, so the stamp is not empty')

    def test_the_health_file_carries_the_same_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status='FT', kickoff_utc='2026-12-07T18:00:00Z')])
            rc, health = gate(tmp, only='match_center.json')
            self.assertIn('source_stamp', health['files']['match_center.json'])


if __name__ == '__main__':
    unittest.main()
