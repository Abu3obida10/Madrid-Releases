"""The gate judges the row, never the file: an unsupported reason comes off the row and the file publishes.

Owner 2026-12-09 (parent): the gate held match_center.json back for 1h23m and 14 runs, and every field in it
froze with the 35 rows it was protecting. These cases pin the fourth pass: the reason goes, the row stays,
the count prints, the publish is never stopped, and a scope statement that carries no read by design is left
alone because it is a true sentence rather than a verdict.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import check_read_windows as G  # noqa: E402

KO = '2026-12-08T19:45:00Z'


def centre_row(**kw):
    r = {'match_key': 'K', 'kickoff_utc': KO}
    r.update(kw)
    return r


class DropMode(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.absent = os.path.join(self.dir, 'absent.json')
        self.centre = os.path.join(self.dir, 'centre.json')
        self.reads = os.path.join(self.dir, 'reads.json')
        self.health = os.path.join(self.dir, 'health.json')

    def write(self, absent_rows, centre_rows):
        json.dump({'rows': absent_rows}, open(self.absent, 'w'))
        json.dump({'matches': centre_rows}, open(self.centre, 'w'))

    def run_gate(self, *extra):
        return G.main(['--absent', self.absent, '--centre', self.centre, '--reads-record', self.reads,
                       '--health', self.health, '--now', '2026-12-08T19:50:00Z'] + list(extra))

    def test_unsupported_reason_comes_off_the_row_and_the_file_publishes(self):
        self.write([{'match_key': 'K', 'reason': 'page_has_no_broadcast_block'}],
                   [centre_row(commentator_read_at_utc='2026-12-08T06:05:00Z',
                               commentator_absent_reason='page_has_no_broadcast_block')])
        self.assertEqual(self.run_gate('--drop-unsupported'), 0)
        row = json.load(open(self.centre))['matches'][0]
        self.assertNotIn('commentator_absent_reason', row)
        self.assertNotIn('commentator_absent_provenance', row)
        # the row itself is kept, with everything else on it
        self.assertEqual(row['match_key'], 'K')
        self.assertEqual(row['kickoff_utc'], KO)
        # the read that failed stays as evidence, so the count keeps printing until a real one lands
        self.assertEqual(row['commentator_read_at_utc'], '2026-12-08T06:05:00Z')

    def test_a_row_left_with_nothing_says_nothing(self):
        self.write([{'match_key': 'K', 'reason': 'page_has_no_broadcast_block'}],
                   [centre_row(commentator_read_at_utc='2026-12-08T06:05:00Z',
                               commentator_absent_reason='page_has_no_broadcast_block')])
        self.run_gate('--drop-unsupported')
        row = json.load(open(self.centre))['matches'][0]
        self.assertFalse((row.get('commentator_absent_reason') or '').strip())
        self.assertIsNone(row.get('commentator_ar'))

    def test_a_scope_statement_is_not_a_verdict_and_is_left_alone(self):
        self.write([{'match_key': 'K', 'reason': 'not_read_in_window'}],
                   [centre_row(commentator_absent_reason='not_read_in_window')])
        self.assertEqual(self.run_gate('--drop-unsupported'), 0)
        row = json.load(open(self.centre))['matches'][0]
        self.assertEqual(row['commentator_absent_reason'], 'not_read_in_window')

    def test_the_count_is_written_down(self):
        self.write([{'match_key': 'K', 'reason': 'page_has_no_broadcast_block'}],
                   [centre_row(commentator_read_at_utc='2026-12-08T06:05:00Z',
                               commentator_absent_reason='page_has_no_broadcast_block')])
        self.run_gate('--drop-unsupported')
        doc = json.load(open(self.reads))
        self.assertEqual(doc['last_drop']['absent_reasons_dropped'], 1)
        self.assertEqual(doc['last_drop']['reads_out_of_window'], 1)
        centre = json.load(open(self.centre))
        self.assertEqual(centre['commentator_absent_dropped']['count'], 1)

    def test_without_the_flag_the_gate_still_fails(self):
        self.write([{'match_key': 'K', 'reason': 'page_has_no_broadcast_block'}],
                   [centre_row(commentator_read_at_utc='2026-12-08T06:05:00Z',
                               commentator_absent_reason='page_has_no_broadcast_block')])
        self.assertEqual(self.run_gate(), 1)
        row = json.load(open(self.centre))['matches'][0]
        self.assertEqual(row['commentator_absent_reason'], 'page_has_no_broadcast_block')

    def test_warn_over_is_a_red_light_that_never_stops_a_publish(self):
        self.write([{'match_key': 'K', 'reason': 'page_has_no_broadcast_block'}],
                   [centre_row(commentator_read_at_utc='2026-12-08T06:05:00Z',
                               commentator_absent_reason='page_has_no_broadcast_block')])
        self.assertEqual(self.run_gate('--warn-over', '0'), 0)
        row = json.load(open(self.centre))['matches'][0]
        self.assertEqual(row['commentator_absent_reason'], 'page_has_no_broadcast_block')


if __name__ == '__main__':
    unittest.main()
