#!/usr/bin/env python3
"""A build that reads every page from the network cannot be run inside one call, and a call cut off loses the work.

`--fetch-cache PATH` lets a run fill a cache and reuse it across calls: a page the file already holds is served
from it whatever its age, so each call adds what is missing and the last call reads from disk. Three things have
to stay true for that to be honest: the plain run still fetches, the run says how many pages came off the disk and
how old the oldest one was, and the path is never the default.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_stats as S  # noqa: E402


class CachePathFromArgv(unittest.TestCase):
    def test_no_flag_is_no_path(self):
        self.assertIsNone(S.cache_path_from_argv([]))
        self.assertIsNone(S.cache_path_from_argv(['--write', 'x']))

    def test_the_path_follows_the_flag(self):
        self.assertEqual(S.cache_path_from_argv(['--fetch-cache', '/tmp/c']), '/tmp/c')
        self.assertEqual(S.cache_path_from_argv(['--write', '--fetch-cache', '/tmp/c']), '/tmp/c')

    def test_an_equals_form_is_read_too(self):
        self.assertEqual(S.cache_path_from_argv(['--fetch-cache=/tmp/c']), '/tmp/c')

    def test_a_flag_with_no_path_is_an_empty_path_not_none(self):
        # '' means "asked for a cache and gave none", which is an error; None means "not asked"
        self.assertEqual(S.cache_path_from_argv(['--fetch-cache']), '')


class CacheNoExpiry(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.saved = (S.CACHE, S.CACHE_NO_EXPIRY, dict(S.FETCH_STATS), S.fetch)
        S.CACHE = self.dir
        S.FETCH_STATS.clear()
        S.FETCH_STATS.update({'hit': 0, 'miss': 0, 'fetch': 0})

    def tearDown(self):
        S.CACHE, S.CACHE_NO_EXPIRY, _stats, S.fetch = self.saved
        S.FETCH_STATS.clear()
        S.FETCH_STATS.update(_stats)

    def _stale_file(self, name='page.html', body='old page', hours=48):
        p = os.path.join(self.dir, name)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(body)
        old = time.time() - hours * 3600
        os.utime(p, (old, old))
        return p

    def _no_network(self, url):
        raise AssertionError('the network was called for %r' % url)

    def test_a_stale_page_is_read_from_disk_when_no_expiry_is_on(self):
        self._stale_file()
        S.CACHE_NO_EXPIRY = True
        S.fetch = self._no_network
        body, how, _read_at = S.cached_fetch('https://example.invalid/x', 'page.html', 3600)
        self.assertEqual(body, 'old page')
        self.assertEqual(how, 'cache')
        self.assertEqual(S.FETCH_STATS['hit'], 1)
        self.assertEqual(S.FETCH_STATS['miss'], 0)

    def test_the_plain_run_still_fetches_a_stale_page(self):
        self._stale_file()
        S.CACHE_NO_EXPIRY = False
        calls = []

        def fake(url):
            calls.append(url)
            return 'fresh page', None

        S.fetch = fake
        body, how, _read_at = S.cached_fetch('https://example.invalid/x', 'page.html', 3600)
        self.assertEqual(body, 'fresh page')
        self.assertEqual(how, 'fetch')
        self.assertEqual(calls, ['https://example.invalid/x'])
        self.assertEqual(S.FETCH_STATS['miss'], 1)
        self.assertEqual(S.FETCH_STATS['hit'], 0)

    def test_a_live_row_is_never_served_from_the_disk_even_with_no_expiry(self):
        self._stale_file()
        S.CACHE_NO_EXPIRY = True
        S.fetch = lambda url: ('live page', None)
        body, how, _read_at = S.cached_fetch('https://example.invalid/x', 'page.html', 0)
        self.assertEqual(body, 'live page')
        self.assertEqual(how, 'fetch')

    def test_a_page_that_was_never_read_is_fetched_and_kept(self):
        S.CACHE_NO_EXPIRY = True
        S.fetch = lambda url: ('new page', None)
        body, how, _read_at = S.cached_fetch('https://example.invalid/x', 'page.html', 3600)
        self.assertEqual(body, 'new page')
        self.assertEqual(S.FETCH_STATS['miss'], 1)
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'page.html')))


class CacheAge(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.saved = S.CACHE
        S.CACHE = self.dir

    def tearDown(self):
        S.CACHE = self.saved

    def test_an_empty_cache_has_no_age(self):
        self.assertEqual(S.cache_oldest_hours(), 0.0)

    def test_a_missing_directory_has_no_age(self):
        S.CACHE = os.path.join(self.dir, 'nope')
        self.assertEqual(S.cache_oldest_hours(), 0.0)

    def test_the_oldest_entry_is_the_one_reported(self):
        young = os.path.join(self.dir, 'young.html')
        old = os.path.join(self.dir, 'old.html')
        for p, hours in ((young, 1), (old, 30)):
            with open(p, 'w', encoding='utf-8') as f:
                f.write('x')
            t = time.time() - hours * 3600
            os.utime(p, (t, t))
        self.assertAlmostEqual(S.cache_oldest_hours(), 30, delta=0.2)


class ThePathIsNotTheDefault(unittest.TestCase):
    def test_a_plain_import_has_no_expiry_off(self):
        self.assertFalse(S.CACHE_NO_EXPIRY)
        self.assertIsNone(S.CACHE_ARG)


class FailedReadsAreRemembered(unittest.TestCase):
    """A fill run that forgets a 404 pays for it on every call and never reaches the pages behind it."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.saved = (S.CACHE, S.CACHE_NO_EXPIRY, dict(S.FETCH_STATS), S.fetch)
        S.CACHE = self.dir
        S.CACHE_NO_EXPIRY = True
        S.FETCH_STATS.clear()
        S.FETCH_STATS.update({'hit': 0, 'miss': 0, 'fetch': 0})

    def tearDown(self):
        S.CACHE, S.CACHE_NO_EXPIRY, _stats, S.fetch = self.saved
        S.FETCH_STATS.clear()
        S.FETCH_STATS.update(_stats)

    def test_a_failure_is_answered_from_the_file_on_the_next_call(self):
        S.fetch = lambda url: (None, 'http 404')
        body, how, _ = S.cached_fetch('https://example.invalid/x', 'fm_1.html', 3600)
        self.assertIsNone(body)
        self.assertEqual(how, 'http 404')
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'fm_1.html.miss')))
        calls = []
        S.fetch = lambda url: calls.append(url) or ('should not happen', None)
        body2, how2, _ = S.cached_fetch('https://example.invalid/x', 'fm_1.html', 3600)
        self.assertIsNone(body2)
        self.assertEqual(how2, 'http 404')
        self.assertEqual(calls, [])

    def test_a_page_that_answers_removes_the_note(self):
        S.fetch = lambda url: (None, 'http 404')
        S.cached_fetch('https://example.invalid/x', 'fm_2.html', 3600)
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'fm_2.html.miss')))
        os.remove(os.path.join(self.dir, 'fm_2.html.miss'))
        S.fetch = lambda url: ('page', None)
        body, how, _ = S.cached_fetch('https://example.invalid/x', 'fm_2.html', 3600)
        self.assertEqual(body, 'page')
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'fm_2.html.miss')))

    def test_the_plain_run_keeps_no_failure_note(self):
        S.CACHE_NO_EXPIRY = False
        S.fetch = lambda url: (None, 'http 404')
        S.cached_fetch('https://example.invalid/x', 'fm_3.html', 3600)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'fm_3.html.miss')))


if __name__ == '__main__':
    unittest.main()
