"""`never_attempted` is the only commentator label that is a gap of ours, and it may not grow.

Pipeline parent 2026-12-13. The served file mixed two situations under `not_attempted`: a fixture a page was opened
for that printed nobody (344 rows, with a read clock), and a fixture nobody ever opened (9 rows). The first is the
source's answer; the second is work not done. This guard counts them apart and fails when the second one grows.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_commentator_attempts as G  # noqa: E402


def centre(rows):
    return {'updated_at': '2026-12-13T00:00:00Z',
            'matches': [dict({'status': 'not_started'}, **r) for r in rows]}


class TheAttemptCountIsSplitAndHeld(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.centre = os.path.join(self.dir, 'match_center.json')
        self.base = os.path.join(self.dir, 'baseline.json')

    def write(self, rows):
        with open(self.centre, 'w', encoding='utf-8') as f:
            json.dump(centre(rows), f)

    def test_a_read_row_is_not_counted_as_never_attempted(self):
        self.write([{'commentator_page_state': 'page_read_no_name', 'commentator_read_at_utc': '2026-12-12T10:00:00Z'},
                    {'commentator_page_state': 'never_attempted'},
                    {'commentator_page_state': 'page_printed_the_name'}])
        got = G.counts(json.load(open(self.centre, encoding='utf-8')))
        self.assertEqual(got['page_read_no_name'], 1)
        self.assertEqual(got['never_attempted'], 1)
        self.assertEqual(got['not_attempted'], 0)

    def test_growth_fails_the_guard(self):
        self.write([{'commentator_page_state': 'never_attempted'}])
        self.assertEqual(G.check(self.centre, self.base), 0)
        self.write([{'commentator_page_state': 'never_attempted'}, {'commentator_page_state': 'never_attempted'}])
        self.assertEqual(G.check(self.centre, self.base), 1)

    def test_a_fall_moves_the_baseline_down_and_a_finished_row_is_not_counted(self):
        self.write([{'commentator_page_state': 'never_attempted'}, {'commentator_page_state': 'never_attempted'}])
        self.assertEqual(G.check(self.centre, self.base), 0)
        self.write([{'commentator_page_state': 'never_attempted'},
                    {'commentator_page_state': 'never_attempted', 'status': 'finished'}])
        self.assertEqual(G.check(self.centre, self.base), 0)
        with open(self.base, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['never_attempted'], 1)


if __name__ == '__main__':
    unittest.main()
