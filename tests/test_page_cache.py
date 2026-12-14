"""Tests for the two page caches - no network, no published files.

Owner 2026-12-08 (parent): one fixture sat inside the three-hour window for twenty-four fires and every fire
read its page again, and match_stats' hour-long cache pointed at the runner's temp directory, so it was empty
at the start of every run - a cache in the code and not in reality. What these assert: a page younger than the
TTL costs no read, an older one does, a live row is never served from the cache, and a hit never moves the
page's read time to the moment of the hit. A cached page stamped "now" would claim a read that never happened.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details as bmd  # noqa: E402
import build_match_stats as bms  # noqa: E402

PAGE = {'content': {'lineup': {}, 'matchFacts': {}, 'h2h': None}}


class MatchPageCache(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.saved = (bmd.PAGE_CACHE, bmd.PAGE_TTL, dict(bmd.PAGE_STATS), bmd.get_json)
        bmd.PAGE_CACHE = self.dir
        bmd.PAGE_TTL = 900
        bmd.PAGE_STATS.clear()
        bmd.PAGE_STATS.update({'hit': 0, 'fetch': 0, 'unusable': 0})
        self.calls = []
        bmd.get_json = lambda url, tries=3: (self.calls.append(url), PAGE)[1]

    def tearDown(self):
        stats = self.saved[2]
        bmd.PAGE_CACHE, bmd.PAGE_TTL, _s, bmd.get_json = self.saved
        bmd.PAGE_STATS.clear()
        bmd.PAGE_STATS.update(stats)

    def test_a_page_read_once_is_not_read_again_inside_the_ttl(self):
        first, first_at = bmd.page_json('111')
        second, second_at = bmd.page_json('111')
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(first, second)
        self.assertEqual(first_at, second_at, 'a cache hit moved the page read time to the moment of the hit')
        self.assertEqual(bmd.PAGE_STATS, {'hit': 1, 'fetch': 1, 'unusable': 0})

    def test_an_entry_older_than_the_ttl_is_read_again(self):
        bmd.page_json('222')
        path = os.path.join(self.dir, 'match-222.json')
        with open(path, encoding='utf-8') as f:
            entry = json.load(f)
        entry['read_at_utc'] = '2020-01-01T00:00:00Z'   # the entry's own read time is the authority
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(entry, f)
        bmd.page_json('222')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(bmd.PAGE_STATS['fetch'], 2)

    def test_ttl_zero_always_reads(self):
        bmd.PAGE_TTL = 0
        bmd.page_json('333')
        bmd.page_json('333')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(bmd.PAGE_STATS['hit'], 0)

    def test_a_corrupt_cache_file_is_a_miss_not_a_crash(self):
        bmd.page_json('444')
        with open(os.path.join(self.dir, 'match-444.json'), 'w', encoding='utf-8') as f:
            f.write('{not json')
        page, _at = bmd.page_json('444')
        self.assertEqual(page, PAGE)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(bmd.PAGE_STATS['unusable'], 1)

    def test_the_block_carries_the_read_not_the_hit(self):
        first = bmd.match_page('555')
        time.sleep(1.1)
        again = bmd.match_page('555')
        self.assertEqual(first['page_read_at_utc'], again['page_read_at_utc'])
        self.assertNotEqual(again['page_read_at_utc'], bmd.now(),
                            'the reused page stamped the hit time as its read time')


class StatsPageCache(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.saved = (bms.CACHE, bms.STATS_TTL, dict(bms.FETCH_STATS), bms.fetch)
        bms.CACHE = self.dir
        bms.STATS_TTL = 3600
        bms.FETCH_STATS.clear()
        bms.FETCH_STATS.update({'hit': 0, 'fetch': 0})
        self.calls = []
        bms.fetch = lambda url: (self.calls.append(url), ('<html>%d</html>' % len(self.calls), None))[1]

    def tearDown(self):
        stats = self.saved[2]
        bms.CACHE, bms.STATS_TTL, _s, bms.fetch = self.saved
        bms.FETCH_STATS.clear()
        bms.FETCH_STATS.update(stats)

    def test_a_page_is_read_once_inside_the_ttl(self):
        body, how, at = bms.cached_fetch('https://x/1', 'fm_1.html')
        self.assertEqual(how, 'fetch')
        body2, how2, at2 = bms.cached_fetch('https://x/1', 'fm_1.html')
        self.assertEqual(how2, 'cache')
        self.assertEqual(body, body2)
        self.assertEqual(at, at2, 'the cached read reported the hit time as the read time')
        self.assertEqual(len(self.calls), 1)

    def test_an_entry_older_than_the_ttl_is_read_again(self):
        bms.cached_fetch('https://x/2', 'fm_2.html')
        old = time.time() - 7200
        os.utime(os.path.join(self.dir, 'fm_2.html'), (old, old))
        _body, how, _at = bms.cached_fetch('https://x/2', 'fm_2.html')
        self.assertEqual(how, 'fetch')
        self.assertEqual(len(self.calls), 2)

    def test_a_live_row_is_never_served_from_the_cache(self):
        bms.cached_fetch('https://x/3', 'fm_3.html')
        _body, how, _at = bms.cached_fetch('https://x/3', 'fm_3.html', 0)
        self.assertEqual(how, 'fetch')
        self.assertEqual(len(self.calls), 2)


class KickoffAwareReuse(unittest.TestCase):
    """The reuse rule, held against a still clock.

    Owner 2026-12-08 (parent): the bucket counts are the deliverable, the XI window is not negotiable, and a
    fixture is "finished" only because a page said so - never because its kickoff was hours ago.
    """
    KO = '2026-12-08T16:00:00Z'

    def page(self, finished=False, started=True, cancelled=False, utc='2026-12-08T16:00:00.000Z'):
        return {'header': {'status': {'finished': finished, 'started': started,
                                      'cancelled': cancelled, 'utcTime': utc}},
                'content': {'lineup': {}, 'matchFacts': {}, 'h2h': None}}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.saved = (bmd.PAGE_CACHE, bmd.PAGE_TTL, bmd.XI_LEAD_MIN, bmd.XI_TAIL_MIN, bmd.PRE_KICKOFF_TTL,
                      dict(bmd.PAGE_BUCKETS), {b: list(v) for b, v in bmd.BUCKET_IDS.items()},
                      list(bmd.KICKOFF_DISAGREEMENTS), bmd.get_json)
        bmd.PAGE_CACHE = self.dir
        bmd.PAGE_TTL = 900
        bmd.XI_LEAD_MIN, bmd.XI_TAIL_MIN, bmd.PRE_KICKOFF_TTL = 60, 15, 3600
        for b in bmd.BUCKETS:
            bmd.PAGE_BUCKETS[b] = {'fires': 0, 'hits': 0}
            bmd.BUCKET_IDS[b] = []
        del bmd.KICKOFF_DISAGREEMENTS[:]
        self.calls = []
        self.reply = self.page()
        bmd.get_json = lambda url, tries=3: (self.calls.append(url), self.reply)[1]

    def tearDown(self):
        (bmd.PAGE_CACHE, bmd.PAGE_TTL, bmd.XI_LEAD_MIN, bmd.XI_TAIL_MIN, bmd.PRE_KICKOFF_TTL,
         buckets, ids, disagree, bmd.get_json) = self.saved
        bmd.PAGE_BUCKETS.update(buckets)
        for b, v in ids.items():
            bmd.BUCKET_IDS[b] = v
        bmd.KICKOFF_DISAGREEMENTS[:] = disagree

    def at(self, iso):
        return dt.datetime.fromisoformat(iso.replace('Z', '+00:00'))

    def test_a_fresh_page_inside_the_xi_window_is_read_anyway(self):
        bmd.page_for('900', self.KO, self.at('2026-12-08T14:00:00Z'))
        self.assertEqual(len(self.calls), 1)
        _p, _a, bucket, how = bmd.page_for('900', self.KO, self.at('2026-12-08T15:30:00Z'))
        self.assertEqual(bucket, 'window')
        self.assertEqual(how, 'fetch', 'a cache hit inside the XI window is a bug, not a saving')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(bmd.PAGE_BUCKETS['window'], {'fires': 1, 'hits': 0})
        self.assertIn('900', bmd.BUCKET_IDS['window'])

    def test_before_the_window_a_page_is_reused_for_an_hour(self):
        bmd.page_for('901', self.KO, self.at('2026-12-08T10:00:00Z'))
        _p, _a, bucket, how = bmd.page_for('901', self.KO, self.at('2026-12-08T10:30:00Z'))
        self.assertEqual((bucket, how), ('pre_kickoff', 'cache'))
        _p, _a, bucket, how = bmd.page_for('901', self.KO, self.at('2026-12-08T11:30:00Z'))
        self.assertEqual((bucket, how), ('pre_kickoff', 'fetch'))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(bmd.PAGE_BUCKETS['pre_kickoff'], {'fires': 3, 'hits': 1})

    def test_a_page_that_said_finished_is_reused_for_the_rest_of_the_day(self):
        self.reply = self.page(finished=True)
        _p, _a, bucket, how = bmd.page_for('902', self.KO, self.at('2026-12-08T18:00:00Z'))
        self.assertEqual((bucket, how), ('pre_kickoff', 'fetch'))
        for iso in ('2026-12-08T19:00:00Z', '2026-12-08T23:50:00Z'):
            _p, _a, bucket, how = bmd.page_for('902', self.KO, self.at(iso))
            self.assertEqual((bucket, how), ('terminal', 'cache'), iso)
        self.assertEqual(len(self.calls), 1)

    def test_a_started_match_is_not_treated_as_finished_by_the_clock(self):
        _p, _a, bucket, how = bmd.page_for('903', self.KO, self.at('2026-12-08T17:00:00Z'))
        self.assertEqual((bucket, how), ('pre_kickoff', 'fetch'))
        _p, _a, bucket, how = bmd.page_for('903', self.KO, self.at('2026-12-08T17:30:00Z'))
        self.assertEqual((bucket, how), ('pre_kickoff', 'cache'))
        _p, _a, bucket, how = bmd.page_for('903', self.KO, self.at('2026-12-08T18:30:00Z'))
        self.assertEqual((bucket, how), ('pre_kickoff', 'fetch'),
                         'a fixture whose page never said finished must keep being read')
        self.assertEqual(len(self.calls), 2)

    def test_no_kickoff_falls_back_to_the_flat_ttl_and_says_so(self):
        _p, _a, bucket, how = bmd.page_for('904', None, self.at('2026-12-08T12:00:00Z'))
        self.assertEqual((bucket, how), ('unknown_kickoff', 'fetch'))
        _p, _a, bucket, how = bmd.page_for('904', None, self.at('2026-12-08T12:05:00Z'))
        self.assertEqual((bucket, how), ('unknown_kickoff', 'cache'))
        self.assertEqual(bmd.PAGE_BUCKETS['unknown_kickoff'], {'fires': 2, 'hits': 1})

    def test_a_page_kickoff_that_disagrees_is_reported_and_the_centre_is_used(self):
        self.reply = self.page(utc='2026-12-08T18:00:00.000Z')
        _p, _a, bucket, how = bmd.page_for('905', self.KO, self.at('2026-12-08T15:30:00Z'))
        self.assertEqual(bucket, 'window', 'the decision must run on the centre kickoff, not the page one')
        self.assertEqual(len(bmd.KICKOFF_DISAGREEMENTS), 1)
        self.assertIn('centre 2026-12-08T16:00:00Z', bmd.KICKOFF_DISAGREEMENTS[0])


if __name__ == '__main__':
    unittest.main()
