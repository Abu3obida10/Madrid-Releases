"""A match with no announced kickoff is still a match.

Owner 2026-12-07 (parent): a postponed fixture keyed `2026-12-05|NA|...` left the centre when the hold-out rule took
every row whose key carries no time. A postponed match that leaves the centre does not show as postponed in the app, it
simply disappears, and the user looking for a match he knows is postponed finds nothing.

The rule now: a key with no time is held out only when the row is not postponed. A postponed row is published, flagged
kickoff_time_unknown, and its reason is kept in held[] as a record rather than used as a gate.
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
ROWS = DOC.get('matches') or []
TIME = re.compile(r'^\d{1,2}:\d{2}$')


def key_time(row):
    parts = str(row.get('match_key') or '').split('|')
    return parts[1].strip() if len(parts) >= 2 else ''


class Holdout(unittest.TestCase):
    def test_no_published_row_carries_a_key_without_a_time_unless_it_is_postponed(self):
        bad = [(r.get('match_key'), r.get('status')) for r in ROWS
               if not TIME.match(key_time(r)) and (r.get('status') or '') != 'postponed']
        self.assertEqual(bad, [])

    def test_a_published_row_without_a_time_says_so(self):
        bad = [r.get('match_key') for r in ROWS
               if not TIME.match(key_time(r)) and not r.get('kickoff_time_unknown')]
        self.assertEqual(bad, [])

    def test_an_unknown_time_carries_no_invented_kickoff(self):
        bad = [(r.get('match_key'), r.get('kickoff_utc')) for r in ROWS
               if r.get('kickoff_time_unknown') and r.get('kickoff_utc')]
        self.assertEqual(bad, [])

    def test_the_postponed_orlando_row_is_published(self):
        hit = [r for r in ROWS if 'had607ef5' in str(r.get('match_key'))]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0].get('status'), 'postponed')
        self.assertTrue(hit[0].get('kickoff_time_unknown'))

    def test_every_held_key_really_has_no_time(self):
        bad = [h.get('match_key') for h in DOC.get('held') or [] if TIME.match(
            (str(h.get('match_key') or '').split('|') + ['', ''])[1].strip())]
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
