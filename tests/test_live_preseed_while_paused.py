"""A paused lane still pre-seeds the fixtures about to kick off.

Owner 2026-12-08 (parent 12:24Z): main() returned on a paused lane before preseed_upcoming, so a fixture was only
added after the lane's first tick, and the 11:00Z fixtures were missing from the served match_live.json 37 minutes
before kickoff. This test runs main() itself, on a paused lane, which no unit test of preseed_upcoming did.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import live_from_lane as L  # noqa: E402


def _iso(t):
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


class PausedLane(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.now = dt.datetime.now(dt.timezone.utc)

    def _root(self, minutes):
        k = _iso(self.now + dt.timedelta(minutes=minutes))
        key = '%s|%s|ys:1|ys:2' % (k[:10], k[11:16])
        json.dump({'schema': 1, 'updated_at': '2026-12-07T23:13:54Z', 'rows': []},
                  open(os.path.join(self.tmp, 'match_live.json'), 'w'))
        json.dump({'matches': [{'match_key': key, 'date': k[:10], 'kickoff_utc': k, 'home_name_ar': 'أ',
                                'away_name_ar': 'ب', 'competition': 'دوري', 'canon': 'ys:1|ys:2'}]},
                  open(os.path.join(self.tmp, 'match_channels.json'), 'w'))
        lane = os.path.join(self.tmp, 'lane.json')
        json.dump({'paused': True, 'matches': {}}, open(lane, 'w'))
        return key, lane

    def _run(self, lane):
        old = sys.argv
        sys.argv = ['live_from_lane.py', '--input', lane, '--root', self.tmp]
        try:
            return L.main()
        finally:
            sys.argv = old

    def test_a_fixture_inside_the_hour_is_added_on_a_paused_lane(self):
        key, lane = self._root(37)
        self.assertEqual(self._run(lane), L.RC_PAUSED)
        rows = json.load(open(os.path.join(self.tmp, 'match_live.json')))['rows']
        self.assertEqual([r['match_key'] for r in rows], [key])
        self.assertEqual(rows[0]['state'], 'preseeded_from_channels')
        self.assertEqual((rows[0]['home_id'], rows[0]['away_id']), ('ys:1', 'ys:2'))

    def test_a_fixture_two_hours_away_writes_nothing(self):
        # Owner 2026-12-14 (parent 12:34 Cairo): the paused branch now also stamps the file (data_as_of, one
        # availability per row, stale_after_min) because it used to return before that ever ran and a quiet day left
        # the file un-stamped for twenty-three hours. So the first paused run may rewrite the file once - but it must
        # not add or remove a row, and a file that is already stamped must not be touched at all. Both halves are
        # asserted, so the churn this test exists for is still caught.
        import json as _json
        key, lane = self._root(120)
        path = os.path.join(self.tmp, 'match_live.json')
        before = _json.loads(open(path).read())
        self.assertEqual(self._run(lane), L.RC_PAUSED)
        after = _json.loads(open(path).read())
        self.assertEqual([r.get('match_key') for r in before.get('rows') or []],
                         [r.get('match_key') for r in after.get('rows') or []],
                         'a paused run with nothing inside the hour adds and removes no row')
        stamped = open(path).read()
        self.assertEqual(self._run(lane), L.RC_PAUSED)
        self.assertEqual(open(path).read(), stamped, 'a file that is already stamped is not rewritten')


if __name__ == '__main__':
    unittest.main()
