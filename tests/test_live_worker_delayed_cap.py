"""The worker stops publishing a row it built from the schedule once the inference has expired.

The row is an inference: kickoff passed five minutes ago and no live row exists. That is evidence at +6 minutes. On
2026-12-09 five Iraqi league rows still said `delayed` 172 minutes after kickoff while the source had published the
result, and nothing ever re-decided them. After two hours, with no live row and no delayed flag on the fixture
itself, the row is not published at all, and the drop is recorded in the worker's log instead of being silent.
"""
import os
import re
import unittest

from tests import pending_worker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TheScheduleBuiltRowHasAShelfLife(unittest.TestCase):
    def setUp(self):
        # the cap is a pending change, not a deployed one: read the payload with worker/pending/ applied
        self.src = pending_worker.source()

    def test_the_cap_is_two_hours_and_skips_the_row(self):
        self.assertIn('if(!f.dl&&late>=120*60e3){', self.src)
        i = self.src.index('if(!f.dl&&late>=120*60e3){')
        block = self.src[i:i + 400]
        self.assertIn('continue;', block, 'the capped row must not be published')

    def test_a_fixture_the_source_flagged_keeps_its_row_to_the_six_hour_bound(self):
        self.assertIn('f.ko<now-6*3600e3', self.src)
        self.assertIn('if(!f.dl&&late>=120*60e3){', self.src)

    def test_the_drop_is_recorded_rather_than_silent(self):
        i = self.src.index('if(!f.dl&&late>=120*60e3){')
        self.assertIn("glog.push", self.src[i:i + 400])

    def test_the_delayed_overlay_does_not_claim_a_read(self):
        # the overlay publishes status scheduled + status_note delayed and reads no match page
        i = self.src.index("status_note:'delayed'")
        block = self.src[i:i + 400]
        self.assertNotIn('read_at_utc:atD', block)


if __name__ == '__main__':
    unittest.main()
