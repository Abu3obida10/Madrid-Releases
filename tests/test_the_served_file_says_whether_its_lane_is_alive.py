"""The served match_live.json has to answer a question its own age cannot: is the lane behind it reading?

2026-12-10: the file is rebuilt on every request, so its updated_at moves with the mirror and its age stays green
whatever the lane did. Measured on the served file: updated_at 07:36:39Z and content_stale true, because the base
the rows came from was last read at 2026-12-09T22:58:31Z. The worker now derives lane_state, lane_age_s and
lane_stale from the lane's own stamp, and this guard reads that flag instead of the file's age.

Two shapes are accepted while the worker change is in flight. The old shape is named and is not a failure - a
guard that goes red for a deploy it cannot control is the red that teaches everyone to ignore it - and the new
shape is a failure in the three ways it can lie: the lane is stale, the flag contradicts the numbers beside it,
or the flag is null and says nothing at all.
"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import check_served_matches_committed as C  # noqa: E402

NOW = datetime.datetime(2026, 12, 10, 7, 36, 0, tzinfo=datetime.timezone.utc)
SIZES = 'served 1.1 MB, committed 1.1 MB'
FRESH_STAMP = '2026-12-10T07:33:00Z'


def doc(**extra):
    """A served match_live.json with a fresh updated_at, which is what the mirror guarantees either way."""
    base = {'updated_at': FRESH_STAMP, 'rows': [{'match_key': 'a', 'status': 'live'}]}
    base.update(extra)
    return base


def verdict(served, path='match_live.json'):
    return C.live_verdict(path, served, served, SIZES, now=NOW)


class TheOldShapeIsNamedAndIsNotAFailure(unittest.TestCase):
    def test_the_served_file_as_it_is_published_today_names_the_deploy_and_stays_green(self):
        # the exact shape served now: content_stale present, no lane_stale, updated_at fresh
        _path, name, detail = verdict(doc(content_stale=True, base_updated_at='2026-12-09T21:58:36Z',
                                         base_age_s=34683))
        self.assertEqual(name, 'lane flag not deployed')
        self.assertIn('content_stale', detail)
        self.assertIn('base_updated_at', detail)
        self.assertNotIn(name, C.FAILING)

    def test_a_frozen_updated_at_on_the_old_shape_is_still_the_age_failure(self):
        # the deploy note must not mask a stopped writer: the age rule still owns the old shape
        served = doc(updated_at='2026-12-09T21:58:36Z', content_stale=True)
        _path, name, detail = verdict(served)
        self.assertEqual(name, 'snapshot stale')
        self.assertIn(name, C.FAILING)


class TheNewShapeIsAFailureWhenTheLaneIsNotReading(unittest.TestCase):
    def test_a_live_lane_is_green_and_says_its_numbers(self):
        _path, name, detail = verdict(doc(lane_state='live', lane_age_s=40, lane_stale=False))
        self.assertEqual(name, 'lane flag fresh')
        self.assertIn('lane_age_s 40', detail)
        self.assertNotIn(name, C.FAILING)

    def test_a_lane_that_stopped_is_a_failure_naming_the_age(self):
        _path, name, detail = verdict(doc(lane_state='stale', lane_age_s=34683, lane_stale=True))
        self.assertEqual(name, 'lane flag stale')
        self.assertIn('34683', detail)
        self.assertIn(name, C.FAILING)

    def test_a_flag_that_contradicts_the_numbers_beside_it_is_its_own_failure(self):
        # the green that lies: the flag says fine while the state it was derived from says otherwise
        _path, name, detail = verdict(doc(lane_state='stale', lane_age_s=34683, lane_stale=False))
        self.assertEqual(name, 'lane flag disagrees')
        self.assertIn('lane_state stale', detail)
        self.assertIn(name, C.FAILING)

    def test_a_null_flag_is_a_failure_because_it_answers_nothing(self):
        _path, name, detail = verdict(doc(lane_state=None, lane_age_s=None, lane_stale=None))
        self.assertEqual(name, 'lane flag missing')
        self.assertIn('lane_stale: null', detail)
        self.assertIn(name, C.FAILING)

    def test_with_no_state_the_age_alone_still_decides(self):
        self.assertEqual(verdict(doc(lane_age_s=10, lane_stale=False))[1], 'lane flag fresh')
        self.assertEqual(verdict(doc(lane_age_s=4000, lane_stale=True))[1], 'lane flag stale')


class EveryOtherLiveFileIsUnchanged(unittest.TestCase):
    def test_live_ticks_keeps_the_age_rule_and_carries_no_flag_note(self):
        served = {'generated_utc': '2026-12-10T07:35:30Z', 'served_from': 'live'}
        _path, name, detail = verdict(served, path='live_ticks.json')
        self.assertEqual(name, 'live snapshot')
        self.assertNotIn('lane_stale', detail)

    def test_a_file_that_is_not_a_live_snapshot_is_still_not_measured_here(self):
        self.assertIsNone(C.live_verdict('team_canon.json', {}, {}, SIZES, now=NOW))


if __name__ == '__main__':
    unittest.main()
