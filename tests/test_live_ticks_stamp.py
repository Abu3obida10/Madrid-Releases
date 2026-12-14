"""Owner 2026-12-08 (parent): live_ticks.json was served carrying generated_utc 2026-12-01T11:00:00.000Z,
served_at_utc the same instant, age_s 0 and stale_ms 0. The file said it was fresh while its data was a week old,
and anything reading the age off the file believed it. These tests pin the honest header: a real write time, an
age measured from the lane's own build time, null rather than 0 when there is nothing to measure, and no commit
when only the clock moved.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import feed_stamp
from live_from_lane import (HEADER_MAX_DRIFT_S, LANE_STALE_S, parse_utc, publish_lane, publish_stale_header,
                            stamp_served)

NOW = dt.datetime(2026, 12, 8, 12, 0, 0, tzinfo=dt.timezone.utc)


def z(t):
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


class StaleHeader(unittest.TestCase):
    def test_a_week_old_document_reports_its_real_age_and_is_not_live(self):
        lane = {'generated_utc': '2026-12-01T11:00:00.000Z', 'served_at_utc': '2026-12-01T11:00:00.000Z',
                'age_s': 0, 'stale_ms': 0, 'last_poll_utc': '2026-12-01T11:00:00.000Z', 'matches': {}}
        stamp_served(lane, NOW)
        self.assertEqual(lane['age_s'], 608400)
        self.assertEqual(lane['stale_ms'], 608400000)
        self.assertEqual(lane['lane_state'], 'stale')
        self.assertEqual(lane['served_at_utc'], z(NOW))

    def test_the_lane_build_time_is_not_rewritten_and_a_write_is_not_a_poll(self):
        lane = {'generated_utc': '2026-12-01T11:00:00.000Z', 'last_poll_utc': '2026-12-01T11:00:00.000Z'}
        stamp_served(lane, NOW)
        self.assertEqual(lane['generated_utc'], '2026-12-01T11:00:00.000Z')
        self.assertEqual(lane['last_poll_utc'], '2026-12-01T11:00:00.000Z')

    def test_a_fresh_document_is_live(self):
        lane = {'generated_utc': '2026-12-08T11:59:00Z'}
        stamp_served(lane, NOW)
        self.assertEqual((lane['age_s'], lane['lane_state']), (60, 'live'))

    def test_the_stale_line_is_the_workers_own(self):
        lane = {'generated_utc': '2026-12-08T11:54:59Z'}
        stamp_served(lane, NOW)
        self.assertEqual((lane['age_s'], lane['lane_state']), (LANE_STALE_S + 1, 'stale'))

    def test_no_build_time_is_unknown_never_zero(self):
        lane = {}
        stamp_served(lane, NOW)
        self.assertIsNone(lane['age_s'])
        self.assertIsNone(lane['stale_ms'])
        self.assertEqual(lane['lane_state'], 'unknown')

    def test_an_unparseable_build_time_is_unknown_never_zero(self):
        lane = {'generated_utc': 'Z'}
        stamp_served(lane, NOW)
        self.assertIsNone(lane['age_s'])
        self.assertEqual(lane['lane_state'], 'unknown')

    def test_a_cycle_that_just_read_the_lane_is_live_even_with_nothing_in_play(self):
        # Pipeline parent 2026-12-10: the lane's `paused` means "no match in play", not "the lane stopped", and it
        # already travels on the document as `paused`. Reading it into lane_state made a fresh cycle publish itself
        # as stopped, which is the one thing a reader must be able to tell apart.
        lane = {'generated_utc': '2026-12-08T11:59:59Z', 'paused': True}
        stamp_served(lane, NOW)
        self.assertEqual(lane['lane_state'], 'live')
        self.assertIs(lane['paused'], True)

    def test_parse_utc_reads_both_lane_shapes(self):
        self.assertEqual(parse_utc('2026-12-01T11:00:00.000Z'),
                         dt.datetime(2026, 12, 1, 11, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(parse_utc('2026-12-01T11:00:00Z'),
                         dt.datetime(2026, 12, 1, 11, 0, tzinfo=dt.timezone.utc))
        self.assertIsNone(parse_utc(None))


class RestampIsNotAContentChange(unittest.TestCase):
    """A run whose rows are identical must not commit every five minutes, and must not leave a header claiming a
    state the lane no longer has."""

    def _root(self, lane, now):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        publish_lane(d, lane, now)
        return d

    def test_identical_rows_and_a_fresh_header_write_nothing(self):
        lane = {'generated_utc': z(NOW), 'matches': {'a': {'status': 'FT'}}}
        d = self._root(lane, NOW)
        before = open(os.path.join(d, 'live_ticks.json')).read()
        later = NOW + dt.timedelta(seconds=300)
        lane['generated_utc'] = z(later)
        changed, stamp = publish_lane(d, lane, later)
        self.assertEqual((changed, stamp), (False, None))
        self.assertEqual(open(os.path.join(d, 'live_ticks.json')).read(), before)

    def test_a_header_that_drifted_is_refreshed(self):
        lane = {'generated_utc': z(NOW), 'matches': {'a': {'status': 'FT'}}}
        d = self._root(lane, NOW)
        later = NOW + dt.timedelta(seconds=HEADER_MAX_DRIFT_S + 200)
        lane['generated_utc'] = z(later)
        publish_lane(d, lane, later)
        on_disk = json.load(open(os.path.join(d, 'live_ticks.json')))
        self.assertEqual(on_disk['served_at_utc'], z(later))
        self.assertEqual(on_disk['lane_state'], 'live')

    def test_a_lane_that_went_stale_is_rewritten_even_with_identical_rows(self):
        lane = {'generated_utc': z(NOW), 'matches': {'a': {'status': 'FT'}}}
        d = self._root(lane, NOW)
        later = NOW + dt.timedelta(seconds=LANE_STALE_S + 100)
        publish_lane(d, lane, later)
        on_disk = json.load(open(os.path.join(d, 'live_ticks.json')))
        self.assertEqual(on_disk['lane_state'], 'stale')
        self.assertEqual(on_disk['age_s'], LANE_STALE_S + 100)

    def test_a_row_change_still_writes(self):
        # Owner 2026-12-09 (parent 05:26Z): the row is reopened by a live source, which is the only kind of source
        # allowed to reopen a finished match (scripts/lane_guard.py); an unknown or schedule-derived one is held.
        lane = {'generated_utc': z(NOW), 'matches': {'a': {'status': 'FT', 'status_source': '365scores'}}}
        d = self._root(lane, NOW)
        lane['matches']['a']['status'] = 'LIVE'
        changed, _ = publish_lane(d, lane, NOW + dt.timedelta(seconds=60))
        self.assertTrue(changed)
        self.assertEqual(json.load(open(os.path.join(d, 'live_ticks.json')))['matches']['a']['status'], 'LIVE')


class FailedReadStillTellsTheTruth(unittest.TestCase):
    """Owner 2026-12-08 (parent): when the lane cannot be read the published file used to stay exactly as it was,
    so it froze with an old header that still called itself live. A failed read now republishes it as stale."""

    def test_the_published_file_is_restamped_stale_and_keeps_its_rows(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        old = {'generated_utc': '2026-12-01T11:00:00.000Z', 'served_at_utc': '2026-12-01T11:00:00.000Z',
               'age_s': 0, 'stale_ms': 0, 'last_poll_utc': '2026-12-01T11:00:00.000Z',
               'matches': {'a': {'status': 'FT'}}}
        json.dump(old, open(os.path.join(d, 'live_ticks.json'), 'w'))
        stamp = publish_stale_header(d, 'lane unreadable: HTTP 429')
        self.assertIsNotNone(stamp)
        on_disk = json.load(open(os.path.join(d, 'live_ticks.json')))
        self.assertEqual(on_disk['lane_state'], 'stale')
        self.assertEqual(on_disk['served_from'], 'repo')
        self.assertGreater(on_disk['age_s'], 600000)
        # the row is kept - that is the property this test is for - and it is no longer
        # the bare {'status': 'FT'} it was written as. publish_lane runs normalise_lane_rows over every row before
        # the document replaces the file (live_from_lane.py, owner 2026-12-09 00:16Z), and that pass writes `stale`
        # and `stale_reason` on the row: an FT row whose own confidence agrees is not exposed, and it says so by
        # name. The assertion names both fields rather than comparing the row to a shape the writer no longer
        # produces, so a third field appearing here is still a failure and a row that disappears still is too.
        self.assertEqual(sorted(on_disk['matches']), ['a'])
        row = on_disk['matches']['a']
        self.assertEqual(row.get('status'), 'FT')
        self.assertIs(row.get('stale'), False)
        self.assertEqual(row.get('stale_reason'), 'ft_agreed')

    def test_a_file_that_looks_young_is_still_stale_after_a_failed_read(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        fresh = {'generated_utc': NOW.strftime('%Y-%m-%dT%H:%M:%SZ'), 'matches': {}}
        json.dump(fresh, open(os.path.join(d, 'live_ticks.json'), 'w'))
        publish_stale_header(d, 'lane unreadable: HTTP 429')
        on_disk = json.load(open(os.path.join(d, 'live_ticks.json')))
        self.assertIsNotNone(on_disk['age_s'])
        self.assertEqual(on_disk['lane_state'], 'stale')

    def test_no_published_file_is_not_an_error(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.assertIsNone(publish_stale_header(d, 'lane unreadable: HTTP 429'))


class WriteTicksNeverDeclaresAnAge(unittest.TestCase):
    """scripts/live_job.py write_ticks() wrote age_s 0 and stale_ms 0 on every publish, whatever the map held."""

    def setUp(self):
        import live_job
        self.L = live_job
        self._tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)
        self._orig = live_job.TICKS
        live_job.TICKS = os.path.join(self._tmp, 'live_ticks.json')

    def tearDown(self):
        self.L.TICKS = self._orig

    def _prev(self, doc):
        json.dump(doc, open(self.L.TICKS, 'w'))

    def test_a_run_that_read_rows_is_live_at_zero(self):
        # the row carries a key TICK_KEY accepts: with `canon: 'k'` the tick was dropped as unkeyable, so this
        # fixture was measuring an idle run, not a run that read rows.
        self.L.write_ticks([{'match_key': '2026-12-08|20:15|ys:9780|ys:8348', 'status': 'live', 'minute': "12'",
                             'score_home': 1, 'score_away': 0}], NOW)
        on_disk = json.load(open(self.L.TICKS))
        self.assertEqual(on_disk['age_s'], 0)
        self.assertEqual(on_disk['lane_state'], 'live')
        self.assertEqual(on_disk['last_poll_utc'], NOW.strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % 0)

    def test_a_run_that_read_nothing_carries_the_poll_time_and_measures_the_age(self):
        old = NOW - dt.timedelta(hours=3)
        self._prev({'last_poll_utc': old.strftime('%Y-%m-%dT%H:%M:%SZ'), 'matches': {'k': {'status': 'FT'}}})
        self.L.write_ticks([], NOW)
        on_disk = json.load(open(self.L.TICKS))
        self.assertEqual(on_disk['age_s'], 10800)
        self.assertEqual(on_disk['stale_ms'], 10800000)
        self.assertEqual(on_disk['lane_state'], 'stale')
        self.assertEqual(on_disk['last_poll_utc'], old.strftime('%Y-%m-%dT%H:%M:%SZ'))

    def test_no_poll_time_anywhere_is_null_never_zero(self):
        self._prev({'matches': {}})
        self.L.write_ticks([], NOW)
        on_disk = json.load(open(self.L.TICKS))
        self.assertIsNone(on_disk['age_s'])
        self.assertIsNone(on_disk['stale_ms'])
        self.assertIsNone(on_disk['last_poll_utc'])
        self.assertEqual(on_disk['lane_state'], 'stale')


class OnlyFixtureKeys(unittest.TestCase):
    """A tick is keyed by the fixture and nothing else.

    Owner 2026-12-08 (parent): the published live_ticks.json carried `k1` and `k3` - development keys, not
    matches - and merging rows into the file kept them and their header alive. The guard is on read and on write:
    a key that is not date|time|ys:x|ys:y is dropped from what was published and refused from what a run brings.
    """

    def test_a_key_that_is_not_a_fixture_never_enters_the_map(self):
        import live_job as L
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = os.path.join(tmp, 'live_ticks.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'matches': {'k1': {'status': 'FT'}, 'k3': {'status': 'NS'},
                                   '2026-12-08|15:00|ys:1|ys:2': {'status': 'FT'}}}, f)
        old = L.TICKS
        L.TICKS = path
        try:
            L.write_ticks([{'canon': 'k1', 'status': 'live', 'minute': '10'},
                           {'canon': '2026-12-08|18:00|ys:3|ys:4', 'status': 'live', 'minute': '22'}],
                          dt.datetime(2026, 12, 8, 13, 0, tzinfo=dt.timezone.utc))
        finally:
            L.TICKS = old
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        self.assertEqual(sorted(doc['matches']), ['2026-12-08|15:00|ys:1|ys:2', '2026-12-08|18:00|ys:3|ys:4'])
        # Owner 2026-12-08 (parent): minute is a number the app parses, so the tick carries 22, not '22'. The
        # printed form lives in minute_text.
        self.assertEqual(doc['matches']['2026-12-08|18:00|ys:3|ys:4']['minute'], 22)
        self.assertEqual(doc['matches']['2026-12-08|18:00|ys:3|ys:4']['minute_text'], '22')


class TheSuiteDoesNotWriteTheRepoFile(unittest.TestCase):
    """Owner 2026-12-08 (parent): a test that writes a published file writes data into the repository. The tick
    map's path is computed from ROOT at import, so a test that redirects ROOT alone still writes the real file -
    that is how k1 and k3 reached the served live_ticks.json."""

    def test_writing_the_tick_map_leaves_the_repo_file_byte_identical(self):
        import live_job
        repo = os.path.join(ROOT, 'live_ticks.json')
        before = open(repo, 'rb').read() if os.path.exists(repo) else None
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        orig = live_job.TICKS
        live_job.TICKS = os.path.join(d, 'live_ticks.json')
        try:
            live_job.write_ticks([{'canon': 'k1', 'status': 'live', 'minute': "5'",
                                   'score_home': 1, 'score_away': 0}], NOW)
        finally:
            live_job.TICKS = orig
        after = open(repo, 'rb').read() if os.path.exists(repo) else None
        self.assertEqual(after, before)

    def test_no_published_feed_is_modified_in_the_working_tree(self):
        feeds = ['live_ticks.json', 'match_live.json', 'match_center.json', 'match_channels.json',
                 'match_scorers.json', 'match_stats.json', 'state.json']
        try:
            out = subprocess.check_output(['git', '-C', ROOT, 'status', '--porcelain', '--'] + feeds,
                                          stderr=subprocess.DEVNULL).decode()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest('git is not available here')
        self.assertEqual(out.strip(), '')


if __name__ == '__main__':
    unittest.main()
