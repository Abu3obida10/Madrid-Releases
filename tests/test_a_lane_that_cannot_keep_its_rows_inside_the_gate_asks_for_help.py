"""A lane that answers and still owes a read asks for the second reader.

Owner 2026-12-13 (parent): the fallback ran only when the worker lane was unreadable. Measured that evening the lane
was readable and four in-play rows sat 6 to 27 minutes old while the document said `live` - "it answered" was being
read as "it is keeping up". The decision lives in scripts/lane_gap.py and is under test here; the workflow calls it.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import lane_gap  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 17, 40, tzinfo=dt.timezone.utc)


def doc(**rows):
    return {'matches': {k: v for k, v in rows.items()}}


class TheGapIsDecidedByTheAppsGate(unittest.TestCase):
    def test_a_row_past_the_gate_owes_a_read(self):
        owed, why = lane_gap.needs_fallback(doc(a={'status': 'LIVE', 'score_read_age_s': 1620},
                                                b={'status': 'LIVE', 'score_read_age_s': 20}), NOW)
        self.assertTrue(owed)
        self.assertIn('1 of 2 in-play row(s) past the 120 s gate', why)

    def test_every_in_play_row_inside_the_gate_owes_nothing(self):
        owed, why = lane_gap.needs_fallback(doc(a={'status': 'LIVE', 'score_read_age_s': 20},
                                                b={'status': 'HT', 'score_read_age_s': 90}), NOW)
        self.assertFalse(owed)
        self.assertIn('all inside the 120 s gate', why)

    def test_finished_rows_never_owe_a_read(self):
        owed, _ = lane_gap.needs_fallback(doc(a={'status': 'FT', 'score_read_age_s': 900000}), NOW)
        self.assertFalse(owed)

    def test_a_row_with_no_read_clock_owes_a_read(self):
        owed, _ = lane_gap.needs_fallback(doc(a={'status': 'LIVE', 'score_read_age_s': None}), NOW)
        self.assertTrue(owed)

    def test_no_readable_document_owes_a_read(self):
        self.assertTrue(lane_gap.needs_fallback(None, NOW)[0])


class TheWorkflowAsksTheFunction(unittest.TestCase):
    def test_the_mirror_calls_the_gap_before_giving_up(self):
        wf = open(os.path.join(ROOT, '.github', 'workflows', 'live-lane-mirror.yml'), encoding='utf8').read()
        self.assertIn('scripts/lane_gap.py', wf)
        self.assertIn('elif python3 scripts/lane_gap.py; then', wf)
        # and the fallback under that branch reads the pages on this egress
        i = wf.index('elif python3 scripts/lane_gap.py; then')
        self.assertIn('live_job.py --max-pages 40', wf[i:i + 1400])

    def test_the_cli_exit_code_is_the_answer(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        json.dump(doc(a={'status': 'LIVE', 'score_read_age_s': 900}),
                  open(os.path.join(root, 'live_ticks.json'), 'w', encoding='utf8'))
        owed = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'lane_gap.py'), '--root', root],
                              capture_output=True, text=True)
        self.assertEqual(0, owed.returncode, owed.stdout + owed.stderr)
        json.dump(doc(a={'status': 'LIVE', 'score_read_age_s': 10}),
                  open(os.path.join(root, 'live_ticks.json'), 'w', encoding='utf8'))
        fine = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'lane_gap.py'), '--root', root],
                              capture_output=True, text=True)
        self.assertEqual(1, fine.returncode, fine.stdout + fine.stderr)


if __name__ == '__main__':
    unittest.main()
