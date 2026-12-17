#!/usr/bin/env python3
"""The history records the lane's state, not one word repeated.

2026-12-17 (parent 22:10 Cairo). Measured on live_history/2026-12-16.jsonl: 157 lines, every one `status: live`
lowercase, while live_ticks.json for the same fixtures carried FT 25 / LIVE 14 / DELAYED 9. The recorder read
match_live.json first and kept the first row per match_key, so the tick never reached the file, and an in-play
filter dropped every finished match before it could be written.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import record_live_history as R


def _root(tmp, ticks, live_rows):
    json.dump({'matches': ticks}, open(os.path.join(tmp, 'live_ticks.json'), 'w', encoding='utf-8'))
    json.dump({'rows': live_rows}, open(os.path.join(tmp, 'match_live.json'), 'w', encoding='utf-8'))


def _lines(tmp, day='2026-12-17'):
    p = os.path.join(tmp, 'live_history', '%s.jsonl' % day)
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()]


class TheHistorySaysWhatTheTickSaid(unittest.TestCase):
    def test_the_tick_wins_over_the_mirror_for_the_same_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-17|20:00|ys:1|ys:2'
            _root(tmp,
                  {key: {'status': 'FT', 'minute': None, 'status_text': 'انتهت'}},
                  [{'match_key': key, 'status': 'live', 'minute': 90}])
            R.main(['--root', tmp, '--now', '2026-12-17T22:00:00Z'])
            got = _lines(tmp)
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]['status'], 'FT', got[0])
            self.assertEqual(got[0]['status_text'], 'انتهت')

    def test_a_finished_match_is_written_at_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            _root(tmp, {'k1': {'status': 'FT', 'minute': None}}, [])
            R.main(['--root', tmp, '--now', '2026-12-17T22:00:00Z'])
            self.assertEqual([r['status'] for r in _lines(tmp)], ['FT'])

    def test_the_distribution_keeps_every_state_the_lane_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            _root(tmp, {'k1': {'status': 'LIVE', 'minute': 30},
                        'k2': {'status': 'HT', 'minute': 45},
                        'k3': {'status': 'FT', 'minute': None},
                        'k4': {'status': 'DELAYED', 'minute': None}}, [])
            R.main(['--root', tmp, '--now', '2026-12-17T22:00:00Z'])
            self.assertEqual(sorted(r['status'] for r in _lines(tmp)),
                             ['DELAYED', 'FT', 'HT', 'LIVE'])

    def test_a_status_change_at_the_same_minute_is_a_new_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            _root(tmp, {'k1': {'status': 'LIVE', 'minute': 45}}, [])
            R.main(['--root', tmp, '--now', '2026-12-17T22:00:00Z'])
            _root(tmp, {'k1': {'status': 'HT', 'minute': 45}}, [])
            R.main(['--root', tmp, '--now', '2026-12-17T22:00:00Z'])
            self.assertEqual([r['status'] for r in _lines(tmp)], ['LIVE', 'HT'])

    def test_the_same_state_at_the_same_minute_is_not_written_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            _root(tmp, {'k1': {'status': 'LIVE', 'minute': 30}}, [])
            R.main(['--root', tmp, '--now', '2026-12-17T22:00:00Z'])
            R.main(['--root', tmp, '--now', '2026-12-17T22:00:00Z'])
            self.assertEqual(len(_lines(tmp)), 1)


if __name__ == '__main__':
    unittest.main()
