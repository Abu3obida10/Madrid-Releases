"""The reader rebuilds a row per fixture and says where it came from - and no lane calls it."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import restore_ticks_from_history as restore  # noqa: E402


class TheReader(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.write('2026-12-17.jsonl', [
            {'match_key': 'a', 'ts': '2026-12-17T10:00:00Z', 'status': 'live', 'score_home': 1, 'score_away': 0},
            {'match_key': 'a', 'ts': '2026-12-17T11:00:00Z', 'status': 'finished', 'score_home': 2, 'score_away': 0},
            {'match_key': 'b', 'ts': '2026-12-17T10:30:00Z', 'status': 'live', 'score_home': 0, 'score_away': 0},
        ])
        self.write('2026-12-16.jsonl', [
            {'match_key': 'c', 'ts': '2026-12-16T10:00:00Z', 'status': 'live', 'score_home': 0, 'score_away': 1},
        ])

    def write(self, name, rows):
        with open(os.path.join(self.dir, name), 'w', encoding='utf-8') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')

    def test_the_newest_line_for_a_key_wins(self):
        rows = restore.load_latest(self.dir)
        self.assertEqual(2, rows['a']['home_goals'])
        self.assertEqual('finished', rows['a']['status'])
        self.assertEqual('2026-12-17T11:00:00Z', rows['a']['read_at_utc'])

    def test_every_restored_row_says_it_came_from_history(self):
        rows = restore.load_latest(self.dir)
        self.assertTrue(all(r['restored'] is True for r in rows.values()))
        self.assertEqual('2026-12-17', rows['a']['restored_from']['history_day'])

    def test_a_since_bound_leaves_older_days_out(self):
        rows = restore.load_latest(self.dir, since='2026-12-17')
        self.assertNotIn('c', rows)
        self.assertEqual({'a', 'b'}, set(rows))

    def test_one_key_can_be_asked_for_alone(self):
        rows = restore.load_latest(self.dir, only_key='b')
        self.assertEqual(['b'], list(rows))


if __name__ == '__main__':
    unittest.main()
