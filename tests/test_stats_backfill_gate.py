"""A fixture outside the read window is only read when data/stats_backfill.json names it, and only once.

Owner 2026-12-08 01:47 EET: six finished fixtures from 2026-12-01/02 were never read by any source - their
kickoff left the three-day window before anything read them and their FotMob ids 404 - so the details
screen drew an empty stats tab on matches that had finished. The fix is a closed list, not a wider window:
every entry says why it is there, and an entry buys one read only.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_stats as b  # noqa: E402

PAST, FUTURE = b.datetime.datetime(2026, 12, 4), b.datetime.datetime(2026, 12, 8)


class ReadAllowedTest(unittest.TestCase):
    def test_inside_the_window_is_read(self):
        ko = b.datetime.datetime(2026, 12, 6)
        self.assertTrue(b.read_allowed(ko, PAST, FUTURE, None, False))
        self.assertTrue(b.read_allowed(ko, PAST, FUTURE, None, True))

    def test_outside_the_window_is_skipped(self):
        ko = b.datetime.datetime(2026, 12, 1)
        self.assertFalse(b.read_allowed(ko, PAST, FUTURE, None, False))
        self.assertFalse(b.read_allowed(ko, PAST, FUTURE, None, True))

    def test_backfill_buys_exactly_one_read(self):
        ko = b.datetime.datetime(2026, 12, 1)
        self.assertTrue(b.read_allowed(ko, PAST, FUTURE, 'never read, YSscores has it', False))
        self.assertFalse(b.read_allowed(ko, PAST, FUTURE, 'never read, YSscores has it', True),
                         'a row that already has stats must not be re-read through the backfill list')

    def test_unknown_kickoff_is_not_read_unless_listed(self):
        self.assertFalse(b.read_allowed(None, PAST, FUTURE, None, False))
        self.assertTrue(b.read_allowed(None, PAST, FUTURE, 'listed with a reason', False))


class BackfillListTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, 'data', 'stats_backfill.json'), encoding='utf-8') as fh:
            self.doc = json.load(fh)

    def test_every_entry_states_why(self):
        self.assertTrue(self.doc.get('matches'))
        for key, entry in self.doc['matches'].items():
            self.assertTrue((entry.get('reason') or '').strip(), 'entry without a reason: %s' % key)
            self.assertEqual(key.count('|'), 3, 'not a match key: %s' % key)

    def test_the_list_is_closed_and_named(self):
        self.assertIn('never a wider window', self.doc.get('note', ''))


if __name__ == '__main__':
    unittest.main()
