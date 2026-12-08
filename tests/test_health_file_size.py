"""Every file the gate reports carries the byte size it actually read.

Owner 2026-12-08 (parent): a verdict of `ok` on a 17-byte placeholder and a verdict of `ok` on a 1.6 MB centre read
identically in the reasons list, and a reader of the commit message took the number in `first=<file>|<check>|<count>`
for a size. The size is now on the file, measured from the file, so it cannot be inferred wrongly.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_feed_gate_blocking_split import centre, centre_row, gate  # noqa: E402


class TheSize(unittest.TestCase):
    def test_a_reported_file_carries_the_size_that_was_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row()])
            _, health = gate(tmp, only='match_center.json')
            path = os.path.join(tmp, 'match_center.json')
            self.assertEqual(health['files']['match_center.json']['bytes'], os.path.getsize(path))

    def test_the_number_matches_the_bytes_on_disk_not_the_row_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row()])
            _, health = gate(tmp, only='match_center.json')
            size = health['files']['match_center.json']['bytes']
            with open(os.path.join(tmp, 'match_center.json'), 'rb') as fh:
                self.assertEqual(size, len(fh.read()))
            self.assertGreater(size, 100, 'a one-row centre is not 100 bytes of nothing')

    def test_a_file_that_is_not_there_reports_no_size_rather_than_zero(self):
        # A missing file fails the gate on file_missing; its size is unknown, and 0 would read as "an empty file
        # that was there". Unknown is None.
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row()])
            _, health = gate(tmp, only='expected_lineups.json')
            entry = health['files']['expected_lineups.json']
            self.assertNotEqual(entry['status'], 'ok')
            self.assertIsNone(entry.get('bytes'))


if __name__ == '__main__':
    unittest.main()
