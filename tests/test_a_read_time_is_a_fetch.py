#!/usr/bin/env python3
"""A read time is the moment the bytes came off the network, and a cache replay is not a read.

2026-12-10: 38 rows of `match_center.json` carried two `verified_at` values between them - 38 different pages,
1.0 second apart, with 0.03 s per row. `backfill_scores.py` sleeps 1.4 s between requests and says "Do not make
this concurrent", so 38 network reads cannot fit in a second. The cause was in the writer:
`read_at_utc` was stamped with `iso(now_utc())` when the body was *parsed* (`:296` filgoal, `:476` ysscores,
`:505` 365scores), not when it was fetched, and `get()` served the local page cache with no network and no
delay. A field named "read at" was recording "parsed at".

The contract these tests hold:
  * the read time is taken where the network call returns, and nowhere else;
  * a page served from `.score_cache` carries `cache_hit` and `served_from_cache_at` and NO `read_at_utc`;
  * a failed fetch writes no read time at all;
  * the 365 day listing is ONE request for a whole date, so its moment is shared on purpose and `read_from`
    says so - a shared moment must be explained, never accidental.
"""
import datetime as dt
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('backfill_scores', os.path.join(ROOT, 'scripts',
                                                                                'backfill_scores.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

FG = ('<div class="f"><a><strong>كربلاء</strong></a></div>'
      '<b class="home-score">0 <text> </text></b>'
      '<div class="s"><a><strong>غاز الشمال</strong></a></div>'
      '<b class="away-score"><text> </text> 1</b>'
      '<span class="status over"> انتهت </span>')
YS = '<html><head><title>نتيجة مباراة بيترو أتلتيكو ونواذيبو 0-0 | دوري أبطال أفريقيا</title></head></html>'


def game(home, away, hs, as_, status='انتهت'):
    return {'homeCompetitor': {'id': 1, 'name': home, 'score': hs},
            'awayCompetitor': {'id': 2, 'name': away, 'score': as_},
            'statusText': status, 'statusGroup': 4, 'id': 999, 'competitionDisplayName': 'دوري',
            'startTime': '2026-12-09T17:00:00Z'}


class _Resp(object):
    def __init__(self, body):
        self._b = body.encode('utf-8')

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Clock(object):
    """A clock that moves only when the test moves it, so a stamp is provably the moment of the call."""

    def __init__(self, start='2026-12-10T01:00:00Z'):
        self.t = dt.datetime.strptime(start, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)

    def __call__(self):
        return self.t

    def tick(self, seconds=2):
        self.t = self.t + dt.timedelta(seconds=seconds)


class Base(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.mkdtemp(prefix='score-cache-')
        self.addCleanup(shutil.rmtree, self.cache, ignore_errors=True)
        self._cache, self._delay, self._now = B.CACHE, B.DELAY, B.now_utc
        self._urlopen = B.urllib.request.urlopen
        B.CACHE = self.cache
        B.DELAY = 0
        self.clock = _Clock()
        B.now_utc = self.clock
        self.requests = []

    def tearDown(self):
        B.CACHE, B.DELAY, B.now_utc = self._cache, self._delay, self._now
        B.urllib.request.urlopen = self._urlopen
        shutil.rmtree(self.cache, ignore_errors=True)

    def serve(self, body):
        def _open(req, timeout=None):
            self.requests.append(req.full_url)
            self.clock.tick(2)          # the network call takes time; the stamp must be taken after it returns
            return _Resp(body)
        B.urllib.request.urlopen = _open

    def fail(self, code=403):
        def _open(req, timeout=None):
            self.requests.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, code, 'no', {}, None)
        B.urllib.request.urlopen = _open


class AReadTimeIsTheFetch(Base):
    def test_the_network_read_time_is_taken_after_the_call_returns(self):
        self.serve(FG)
        body, at = B.fetch('https://www.filgoal.com/matches/1/x', 'fg_1.html')
        self.assertEqual(at, '2026-12-10T01:00:02Z', 'the stamp is the moment the bytes came back, not before')
        self.assertEqual(len(self.requests), 1)

    def test_a_cached_page_has_no_read_time(self):
        self.serve(FG)
        B.get('https://www.filgoal.com/matches/1/x', 'fg_1.html')
        body, at = B.fetch('https://www.filgoal.com/matches/1/x', 'fg_1.html')
        self.assertIsNone(at, 'the cache is not a read')
        self.assertEqual(len(self.requests), 1, 'the second call must not touch the network')

    def test_a_failed_fetch_writes_no_read_time(self):
        self.fail(403)
        with self.assertRaises(B.FetchFailed):
            B.fetch('https://www.ysscores.com/ar/match/1/x', 'ys_1.html')
        self.assertTrue(os.path.exists(os.path.join(self.cache, 'ys_1.html.err')))
        self.assertFalse(os.path.exists(os.path.join(self.cache, 'ys_1.html')))

    def test_two_reads_two_moments(self):
        stamps = []
        for i in range(3):
            self.serve(FG)
            _b, at = B.fetch('https://www.filgoal.com/matches/%d/x' % i, 'fg_%d.html' % i)
            stamps.append(at)
        self.assertEqual(len(set(stamps)), 3, 'each page read has its own moment: %s' % stamps)


class AParserCarriesTheReadTimeItWasGiven(Base):
    def test_filgoal(self):
        self.assertEqual(B.parse_filgoal(FG, '1', '2026-12-10T01:00:02Z')['read_at_utc'], '2026-12-10T01:00:02Z')

    def test_ysscores(self):
        self.assertEqual(B.parse_ysscores(YS, '1', '2026-12-10T01:00:02Z')['read_at_utc'], '2026-12-10T01:00:02Z')

    def test_a_parser_given_no_read_time_does_not_invent_one(self):
        for read in (B.parse_filgoal(FG, '1', None), B.parse_ysscores(YS, '1', None),
                     B.parse_365(game('أ', 'ب', 1, 0), None)):
            self.assertNotIn('read_at_utc', read, 'a cache replay has no read time to carry')
            self.assertTrue(read.get('cache_hit'))
            self.assertTrue(str(read.get('served_from_cache_at') or '').endswith('Z'))

    def test_no_parser_stamps_a_clock_of_its_own(self):
        src = open(os.path.join(ROOT, 'scripts', 'backfill_scores.py'), encoding='utf-8').read()
        for name in ('parse_filgoal', 'parse_ysscores', 'parse_365'):
            start = src.index('def %s(' % name)
            nxt = src.find('\ndef ', start + 1)
            body = src[start:nxt if nxt > 0 else len(src)]
            self.assertNotIn('now_utc()', body,
                             '%s must take its read time from the fetch, not from a clock it reads itself' % name)


class OneListingOneMoment(Base):
    def test_the_day_listing_moment_is_shared_and_says_so(self):
        at = '2026-12-10T01:00:02Z'
        a = B.parse_365(game('الأهلي', 'الزمالك', 2, 1), at)
        b = B.parse_365(game('بيراميدز', 'سموحة', 0, 0), at)
        self.assertEqual(a['read_at_utc'], b['read_at_utc'], 'one request served both fixtures')
        self.assertEqual(a['read_from'], 'day_listing', 'a shared moment is explained on the read')

    def test_a_per_page_read_does_not_claim_to_be_a_listing(self):
        read = B.parse_filgoal(FG, '1', '2026-12-10T01:00:02Z')
        self.assertNotIn('read_from', read)


class ThirtyEightRowsInOneSecond(unittest.TestCase):
    """The shape that produced 38 rows in one second cannot be produced again."""

    def test_no_two_per_page_reads_can_share_a_second_through_the_cache(self):
        src = open(os.path.join(ROOT, 'scripts', 'backfill_scores.py'), encoding='utf-8').read()
        # the read time is written in exactly two places: the fetch, and the cache replay's own field
        self.assertEqual(len(re.findall(r"read\['read_at_utc'\] = read_at", src)), 1)
        self.assertEqual(len(re.findall(r'read_at = iso\(now_utc\(\)\)', src)), 1,
                         'the fetch is the only place a read time is taken')
        # and a cache hit never reaches the row: the record builder refuses a read with no moment
        self.assertIn("if not primary.get('read_at_utc'):", src)
        self.assertIn("if len(ended) > 1 and ended[1].get('read_at_utc'):", src)


class TheOldSignatureStillWorks(Base):
    """`build_expected_lineups` and `lineup_post_whistle` call `get_json` and expect a dict. They keep it."""

    def test_get_json_returns_the_document(self):
        self.serve('{"games": [{"id": 1}]}')
        doc = B.get_json('https://webws.365scores.com/web/games/allscores/?s=1', 'day_x.json')
        self.assertEqual(doc, {'games': [{'id': 1}]})

    def test_get_returns_the_body(self):
        self.serve(FG)
        self.assertIn('home-score', B.get('https://www.filgoal.com/matches/1/x', 'fg_1.html'))

    def test_the_wrapper_reads_the_cache_the_same_way(self):
        self.serve(FG)
        B.get('https://www.filgoal.com/matches/1/x', 'fg_1.html')
        self.assertIn('home-score', B.get('https://www.filgoal.com/matches/1/x', 'fg_1.html'))
        self.assertEqual(len(self.requests), 1)


if __name__ == '__main__':
    unittest.main()
