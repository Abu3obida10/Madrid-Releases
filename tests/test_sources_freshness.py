"""The sources screen's "old sources" line is computed when the file is rendered, not read out of a snapshot.

2026-12-11 (parent): `match_satellite.json`'s `source_freshness` was a snapshot from the last run of a builder no lane
calls any more (2026-12-10T23:50:31Z). Its `live-feed` entry carried `age_min: 0`, which can only be true at the
instant it was built, and its `filgoal` entry carried `2026-12-05T02:05:35Z` while 98 filgoal pages were read on
2026-12-11. So the whole block was yesterday's ages presented as today's, and the sources screen drew its alarm from
it. These tests pin the replacement: every age is computed at render time from the clock its own reader writes.

Each case builds a temp tree and renders, so a test fails on the rule rather than on a fixture file.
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
import build_sources as S  # noqa: E402

NOW = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.timezone.utc)


def at(minutes_ago):
    return (NOW - dt.timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')


class Render(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.old_root = S.ROOT
        os.makedirs(os.path.join(self.tmp, 'data'), exist_ok=True)

    def tearDown(self):
        S.ROOT = self.old_root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, doc):
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)

    def pages(self, newest_minutes_ago, records=3):
        """A filgoal pages file whose newest read is `newest_minutes_ago` minutes before NOW."""
        matches = {}
        for i in range(records):
            matches['m%d' % i] = {'last_attempt_at': at(newest_minutes_ago + i * 30), 'tried': True}
        self.write(os.path.join('data', 'filgoal_match_pages.json'),
                   {'schema': 1, 'generated_at': at(1), 'matches': matches})

    def satellite(self, stale_sources=None, freshness=None):
        self.write('match_satellite.json', {'generated_at_utc': at(700),
                                            'stale_sources': stale_sources or [],
                                            'source_freshness': freshness or {}})

    def row(self):
        doc = S.build(now=NOW, root=self.tmp)
        return next(r for r in doc['sources'] if r['id'] == 'match_satellite')


class TheLineIsComputedAtRenderTime(Render):
    def test_a_page_read_two_hours_ago_does_not_raise_the_line(self):
        self.pages(120)
        self.satellite()
        row = self.row()
        self.assertNotEqual(row['state'], 'degraded')
        self.assertIsNone(row['detail'])
        self.assertEqual(row['source_freshness']['filgoal']['age_min'], 120)

    def test_a_page_read_two_days_ago_raises_the_line_and_names_filgoal(self):
        self.pages(2 * 24 * 60)
        self.satellite()
        row = self.row()
        self.assertEqual(row['state'], 'degraded')
        self.assertIn('filgoal', row['detail'])

    def test_the_frozen_block_is_not_what_raises_the_line(self):
        # the block says filgoal is five days old and stale; the reader says ten minutes. The reader wins.
        self.pages(10)
        self.satellite(stale_sources=['filgoal'],
                       freshness={'filgoal': {'fetched_at_utc': '2026-12-05T02:05:35Z', 'age_min': 8504,
                                              'rows': 147, 'stale_after_minutes': 1560}})
        row = self.row()
        self.assertNotEqual(row['state'], 'degraded', 'the snapshot still decides the alarm')
        self.assertIsNone(row['detail'])
        self.assertEqual(row['source_freshness']['filgoal']['age_min'], 10)

    def test_live_feed_is_measured_from_sat_feeds_own_read_time(self):
        self.pages(10)
        self.write('sat_feeds.json', {'read_at_utc': at(90), 'matches': [{'k': 1}]})
        self.satellite()
        row = self.row()
        self.assertEqual(row['state'], 'degraded')
        self.assertIn('live-feed', row['detail'])
        self.assertEqual(row['source_freshness']['live-feed']['age_min'], 90)

    def test_match_channels_is_measured_from_its_own_write_stamp(self):
        self.pages(10)
        self.write('match_channels.json', {'updated_at': at(5), 'matches': []})
        self.satellite()
        row = self.row()
        self.assertEqual(row['source_freshness']['match_channels']['age_min'], 5)

    def test_a_source_with_no_clock_is_unknown_not_zero(self):
        self.satellite()
        row = self.row()
        self.assertIsNone(row['source_freshness']['filgoal']['age_min'])
        self.assertEqual(row['source_freshness']['filgoal']['fetched_at_utc'], 'unknown')


class TheThresholdsLiveInOnePlace(unittest.TestCase):
    def test_the_builder_imports_the_table_instead_of_copying_it(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_satellite.py'), encoding='utf-8').read()
        self.assertIn('from build_sources import SOURCE_STALE_AFTER_MINUTES', src)
        self.assertNotIn('SOURCE_STALE_AFTER_MINUTES = {"live-feed"', src)


if __name__ == '__main__':
    unittest.main()
