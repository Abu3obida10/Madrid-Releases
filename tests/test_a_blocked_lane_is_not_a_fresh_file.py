"""A file whose lane could not read must not read as a fresh file.

Owner 2026-12-13 (parent): measured 17:10Z-17:40Z on the served lane - a Cloudflare challenge every five minutes,
the first attempt after every pause challenged again, four of twelve in-play rows 6 to 27 minutes old, and the
document still said `lane_state: live` with `age_s: 4`. The app asks the file how fresh it is and the file answers
about its own bytes. `lane_blocked` answers the other question: could the lane behind these rows read at all, and
which in-play rows are already past the gate.

The rules pinned here:
  * an unread /debug is `known: false`, never `blocked: false` - a check that did not run is not a pass;
  * a row with no read clock counts as past the gate - unknown is not fresh;
  * the two facts are independent - a lane can be blocked while every row it holds happens to be young.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import lane_blocked as LB  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 17, 40, tzinfo=dt.timezone.utc)
MS = lambda d: int(d.timestamp() * 1000)  # noqa: E731


def debug_doc(pause_at):
    return {'ys_urls': {'pause_ms': MS(pause_at), 'challenges': 94,
                        'det_hour': {'h': 499217, 'n': 143}}}


class ABlockedLaneSaysSo(unittest.TestCase):
    def test_a_pause_still_running_is_a_blocked_lane(self):
        st = LB.from_debug(debug_doc(NOW + dt.timedelta(minutes=3)), NOW)
        self.assertTrue(st['known'])
        self.assertTrue(st['blocked'])
        self.assertEqual('2026-12-13T17:43:00Z', st['until_utc'])
        self.assertEqual(94, st['challenges'])
        self.assertEqual(143, st['detections_this_hour'])
        self.assertEqual('worker', st['egress'])

    def test_a_pause_that_expired_is_not_a_block(self):
        st = LB.from_debug(debug_doc(NOW - dt.timedelta(minutes=1)), NOW)
        self.assertTrue(st['known'])
        self.assertFalse(st['blocked'])
        self.assertIsNone(st['until_utc'])

    def test_a_payload_this_build_does_not_understand_is_unknown_not_fine(self):
        for doc in ({}, {'ys_urls': {}}, {'ys_urls': {'pause_ms': 'x'}}, None):
            st = LB.from_debug(doc, NOW)
            self.assertFalse(st['known'], doc)
            self.assertIsNone(st['blocked'], doc)
            self.assertTrue(st['why'])

    def test_an_unreadable_debug_is_unknown_not_fine(self):
        def dead(url, timeout):
            return None, 'URLError: timed out'
        st = LB.read_block_state(now=NOW, fetch=dead)
        self.assertFalse(st['known'])
        self.assertIsNone(st['blocked'])
        self.assertIn('timed out', st['why'])

    def test_a_writer_that_never_checked_says_so(self):
        LB._LAST['state'] = None
        doc = LB.stamp_into({'matches': {}}, now=NOW)
        self.assertFalse(doc['lane_blocked']['known'])
        self.assertIsNone(doc['lane_blocked']['blocked'])


class TheInPlayRowsPastTheGate(unittest.TestCase):
    def rows(self):
        return {
            'a': {'status': 'LIVE', 'score_read_age_s': 30},
            'b': {'status': 'LIVE', 'score_read_age_s': 300},
            'c': {'status': 'LIVE', 'score_read_age_s': None},
            'd': {'status': 'FT', 'score_read_age_s': 400000},
            'e': {'status': 'HT', 'read_at_utc': '2026-12-13T17:20:00Z'},   # 20 min, no age field
        }

    def test_a_finished_row_is_not_in_play_however_old(self):
        got = LB.rows_past_the_gate(self.rows(), NOW)
        self.assertEqual(4, got['in_play'])
        self.assertNotIn('d', [r['key'] for r in got['rows']])

    def test_a_row_with_no_read_clock_is_past_the_gate(self):
        got = LB.rows_past_the_gate(self.rows(), NOW)
        keys = [r['key'] for r in got['rows']]
        self.assertIn('c', keys)
        self.assertIn('b', keys)
        self.assertIn('e', keys)
        self.assertNotIn('a', keys)
        self.assertEqual(120, got['gate_s'])

    def test_the_gate_is_the_apps_own_number(self):
        self.assertEqual(120, LB.GATE_S)


class TheServedFileCarriesBoth(unittest.TestCase):
    def test_a_blocked_lane_over_young_rows_still_says_blocked(self):
        doc = {'matches': {'a': {'status': 'LIVE', 'score_read_age_s': 5}}}
        block = LB.from_debug(debug_doc(NOW + dt.timedelta(minutes=4)), NOW)
        LB.stamp_into(doc, block=block, now=NOW)
        self.assertTrue(doc['lane_blocked']['blocked'])
        self.assertEqual(0, doc['live_rows']['past_gate'])   # the rows are young; the lane still cannot read
        self.assertEqual(1, doc['live_rows']['in_play'])


class TheMirrorPublishesIt(unittest.TestCase):
    """The real writer, not the module: the served file is the thing the app reads."""

    def test_the_mirror_stamps_the_block_and_the_gate_on_every_publish(self):
        import tempfile
        from live_from_lane import publish_lane
        LB._LAST['state'] = LB.from_debug(debug_doc(NOW + dt.timedelta(minutes=5)), NOW)
        try:
            root = tempfile.mkdtemp()
            lane = {'generated_utc': '2026-12-13T17:39:00Z', 'matches': {
                '2026-12-13|16:30|ys:1|ys:2': {'status': 'LIVE', 'score_read_age_s': 1620},
                '2026-12-13|17:30|ys:3|ys:4': {'status': 'LIVE', 'score_read_age_s': 20}}}
            publish_lane(root, lane, NOW)
            import json
            served = json.load(open(os.path.join(root, 'live_ticks.json'), encoding='utf8'))
        finally:
            LB._LAST['state'] = None
        self.assertTrue(served['lane_blocked']['blocked'])
        self.assertEqual('2026-12-13T17:45:00Z', served['lane_blocked']['until_utc'])
        self.assertEqual(2, served['live_rows']['in_play'])
        self.assertEqual(1, served['live_rows']['past_gate'])
        self.assertEqual('2026-12-13|16:30|ys:1|ys:2', served['live_rows']['rows'][0]['key'])


if __name__ == '__main__':
    unittest.main()
