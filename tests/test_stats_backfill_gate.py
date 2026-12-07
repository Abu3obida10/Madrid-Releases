"""A fixture outside the read window is only read when data/stats_backfill.json names it, and only in its window.

Six finished fixtures from 2026-12-01/02 were never read by any source: their kickoff left the three-day
window before anything read them and their FotMob ids answer 404, while YSscores serves them, so the details
screen drew an empty stats tab on matches that had finished.

The fix is a closed list with a clock, not a wider window: an entry is eligible for 24 hours from its
added_at and never after, so an entry whose read comes back empty cannot be retried for ever. After the
window the row carries backfill_gap and stays a gap on screen.
"""
import datetime
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_stats as b  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 8, 0, 0, tzinfo=UTC)
PAST, FUTURE = datetime.datetime(2026, 12, 4), datetime.datetime(2026, 12, 8)


class BackfillEligibleTest(unittest.TestCase):
    def test_inside_the_window_and_unread_is_eligible(self):
        self.assertTrue(b.backfill_eligible('2026-12-07T23:50:00Z', NOW, False))

    def test_after_24_hours_it_is_not(self):
        self.assertFalse(b.backfill_eligible('2026-12-06T20:00:00Z', NOW, False),
                         'an entry older than 24 hours must not keep buying reads')

    def test_24_hours_is_the_boundary(self):
        self.assertTrue(b.backfill_eligible('2026-12-07T00:00:01Z', NOW, False))
        self.assertFalse(b.backfill_eligible('2026-12-06T23:59:59Z', NOW, False))

    def test_a_row_that_already_has_stats_is_never_eligible(self):
        self.assertFalse(b.backfill_eligible('2026-12-07T23:50:00Z', NOW, True))

    def test_a_missing_or_bad_added_at_fails_closed(self):
        self.assertFalse(b.backfill_eligible(None, NOW, False))
        self.assertFalse(b.backfill_eligible('yesterday', NOW, False))


class ReadAllowedTest(unittest.TestCase):
    def test_inside_the_window_is_read(self):
        ko = datetime.datetime(2026, 12, 6)
        self.assertTrue(b.read_allowed(ko, PAST, FUTURE, False, False))
        self.assertTrue(b.read_allowed(ko, PAST, FUTURE, False, True))

    def test_outside_the_window_needs_an_eligible_entry(self):
        ko = datetime.datetime(2026, 12, 1)
        self.assertFalse(b.read_allowed(ko, PAST, FUTURE, False, False))
        self.assertTrue(b.read_allowed(ko, PAST, FUTURE, True, False))
        self.assertFalse(b.read_allowed(ko, PAST, FUTURE, True, True),
                         'a row that already has stats must not be re-read through the backfill list')

    def test_unknown_kickoff_is_not_read_unless_listed(self):
        self.assertFalse(b.read_allowed(None, PAST, FUTURE, False, False))
        self.assertTrue(b.read_allowed(None, PAST, FUTURE, True, False))


class BackfillListTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, 'data', 'stats_backfill.json'), encoding='utf-8') as fh:
            self.doc = json.load(fh)

    def test_every_entry_states_why_and_when(self):
        self.assertTrue(self.doc.get('matches'))
        for key, entry in self.doc['matches'].items():
            self.assertTrue((entry.get('reason') or '').strip(), 'entry without a reason: %s' % key)
            self.assertTrue((entry.get('added_at') or '').strip(), 'entry without added_at: %s' % key)
            self.assertEqual(key.count('|'), 3, 'not a match key: %s' % key)

    def test_no_claim_a_repo_file_cannot_back(self):
        text = json.dumps(self.doc, ensure_ascii=False)
        self.assertNotIn('owner', text.lower(),
                         'who asked and when belongs in the commit message, not in the data file')
        self.assertIn('never a wider window', self.doc.get('note', ''))


if __name__ == '__main__':
    unittest.main()
