#!/usr/bin/env python3
"""The payload-drift check: is the worker that answers the payload committed in the repo?

Owner 2026-12-09 (parent 13:35Z): "قارن قيم الحقن اللي بتوصف سلوك - max-age و stale_ms و build", and 13:46Z:
"شيل مقارنة أسماء الحقول... حارس بيصرخ على دليل ضعيف بيعلّم الناس يتجاهلوه".

The first draft of this check compared the served document's field names with the payload and called `ticks_keys`
and `served_at_utc` drift. Both are written by this repo's own builders (scripts/live_job.py:386,421 and :411), so
the check was asking a question about a neighbouring artifact, not about the worker. The regression test below
holds that mistake out: a body full of repo-written fields must not trip it.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import check_served_matches_committed as C  # noqa: E402


def body(**extra):
    """A served body shaped like the real one, including the fields the repo's own builders add."""
    doc = {
        'schema': 1,
        'build': 'v109',
        'generated_utc': '2026-12-09T11:31:34.229Z',
        'served_at_utc': '2026-12-09T11:31:40.624Z',
        'age_s': 6,
        'paused': False,
        'ticks_keys': {'total': 211, 'translated': 152, 'untranslated': 59, 'collided': 0},
        'matches': {'2026-12-09|20:00|ys:9823|ys:7787': {'status': 'live', 'home_goals': 0, 'away_goals': 0,
                                                         'status_stale': False}},
    }
    doc.update(extra)
    return doc


PAYLOAD = ("const out={schema:1,build:'v109',generated_utc:new Date(now).toISOString(),age_s:lastOk?1:null,"
           "paused:!this.st.active,matches:ms}; ms[f.key]={status:'live',home_goals:0,away_goals:0}; "
           "h.set('cache-control','public, max-age=1'); h.set('x-live-data','live, max 1s old at edge');")


class TheFieldsTheRepoWrites(unittest.TestCase):
    def test_repo_written_fields_do_not_trip_the_check(self):
        # the regression: ticks_keys and served_at_utc are live_job.py's own fields, not the worker's, and an
        # earlier draft of this check failed on them on every run
        self.assertIsNone(C.payload_drift(body(), {'cache-control': 'public, max-age=1',
                                                   'x-live-data': 'live, max 1s old at edge'}, PAYLOAD))

    def test_the_check_does_not_read_field_names_at_all(self):
        doc = body(anything_the_worker_never_had=True)
        self.assertIsNone(C.payload_drift(doc, {'cache-control': 'public, max-age=1'}, PAYLOAD))


class TheBehaviourLiterals(unittest.TestCase):
    def test_a_cache_ceiling_that_differs_is_a_drift(self):
        # max-age=8 served against max-age=1 in the payload: the measured difference on 2026-12-09 11:33Z
        row = C.payload_drift(body(), {'cache-control': 'public, max-age=8'}, PAYLOAD)
        self.assertIsNotNone(row, 'a cache ceiling the payload does not set passed the check')
        self.assertEqual(row[1], 'payload drift')
        self.assertIn('max-age=8', row[2])

    def test_a_cache_ceiling_the_payload_carries_is_clean(self):
        self.assertIsNone(C.payload_drift(body(), {'cache-control': 'public, max-age=1'}, PAYLOAD))

    def test_the_edge_wording_is_compared(self):
        row = C.payload_drift(body(), {'x-live-data': 'live, max 8s old at edge'}, PAYLOAD)
        self.assertIsNotNone(row)
        self.assertIn('x-live-data', row[2])

    def test_a_build_the_payload_does_not_know_is_a_drift(self):
        row = C.payload_drift(body(build='v110'), {}, PAYLOAD)
        self.assertIsNotNone(row)
        self.assertIn('v110', row[2])


class TheCommittedPayload(unittest.TestCase):
    def test_a_drift_is_a_failure_and_not_a_warning(self):
        # the row lands in the same list the exit code is computed from; a drift printed as a warning would be the
        # lying green this guard exists to remove
        self.assertIn('payload drift', C.FAILING)

    def test_the_committed_payload_reads_and_sets_its_own_literals(self):
        # The edge ceiling and the edge wording below are the ones the payload carries since it was taken from the
        # worker on 2026-12-10: max-age=8 and "live, max 8s old at edge". The fork that used to be committed here
        # said max-age=1 and "max 1s", and this test passed on it - a test calibrated to a payload that was not the
        # worker agrees with the drift instead of catching it.
        payload = C.payload_text()
        self.assertIn("build:'v109'", payload)
        self.assertIn('max-age=8', payload)
        self.assertIsNone(C.payload_drift(body(), {'cache-control': 'public, max-age=8',
                                                   'x-live-data': 'live, max 8s old at edge'}, payload))

    def test_the_version_marker_alone_would_miss_it(self):
        # the same build on both sides and the drift is still there: this is why the literals are compared
        self.assertIsNotNone(C.payload_drift(body(), {'cache-control': 'public, max-age=9'}, C.payload_text()))


if __name__ == '__main__':
    unittest.main()
