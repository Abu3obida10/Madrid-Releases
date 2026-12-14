#!/usr/bin/env python3
"""A live page carries the time it came back, not the build clock.

Owner 2026-12-09 13:41 Cairo (parent): 87 of 87 published rows had checked_at equal to generated_at to the
microsecond, because `read_at = now if fresh`. The stamp said "built", not "read".
"""
import datetime as dt
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as b  # noqa: E402

BUILD = dt.datetime(2026, 12, 9, 11, 0, tzinfo=dt.timezone.utc)
KICK = dt.datetime(2026, 12, 9, 18, 0, tzinfo=dt.timezone.utc)


class ReadTime(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.real_cache, self.real_get, self.real_clock = b.b365.CACHE, b.b365.get_json, b._clock
        b.b365.CACHE = self.tmp
        self.tick = [BUILD + dt.timedelta(seconds=7)]

        def clock():
            t = self.tick[0]
            self.tick[0] = t + dt.timedelta(seconds=2)
            return t
        b._clock = clock
        self.gets = []

        def get(url, name, fresh):
            self.gets.append((name, fresh))
            return {'game': {}}
        b.b365.get_json = get

    def tearDown(self):
        b.b365.CACHE, b.b365.get_json, b._clock = self.real_cache, self.real_get, self.real_clock

    def test_a_live_read_is_stamped_after_the_get_not_at_the_build_clock(self):
        _, read_at, mode = b.read_game_page(1, KICK, BUILD, True)
        self.assertEqual(mode, 'live')
        self.assertGreater(read_at, BUILD)
        self.assertNotEqual(read_at, BUILD)

    def test_two_live_reads_in_one_build_do_not_share_a_stamp(self):
        _, a, _ = b.read_game_page(1, KICK, BUILD, True)
        _, c, _ = b.read_game_page(2, KICK, BUILD, True)
        self.assertNotEqual(a, c)
        self.assertLess(a, c)

    def test_the_clock_is_taken_after_the_request_returns(self):
        order = []
        b.b365.get_json = lambda *a: order.append('get') or {'game': {}}
        real = b._clock
        b._clock = lambda: order.append('clock') or BUILD + dt.timedelta(seconds=9)
        try:
            b.read_game_page(1, KICK, BUILD, True)
        finally:
            b._clock = real
        self.assertEqual(order, ['get', 'clock'])

    def test_a_cached_page_keeps_the_cache_files_own_time_and_never_the_clock(self):
        path = b.page_cache(5)
        with open(path, 'w') as fh:
            fh.write('{"game": {}}')
        mt = BUILD.timestamp() - 600
        os.utime(path, (mt, mt))
        _, read_at, mode = b.read_game_page(5, KICK, BUILD, False)
        if mode == 'cache':
            self.assertEqual(read_at, dt.datetime.fromtimestamp(mt, dt.timezone.utc))
        else:
            self.assertGreater(read_at, BUILD)


if __name__ == '__main__':
    unittest.main()
