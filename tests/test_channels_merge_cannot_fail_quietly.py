"""The channels merge cannot fail quietly (parent 2026-12-08).

The committed day layer carried `window: 2`; len() of it raised TypeError, a broad except printed one line, and the
lane published 496 rows with 331 fixtures never merged, green. Pinned: an int window is not a window, the committed
layer merges in full, and the workflow step ends with the refresh's own exit code.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fixture_layer_merge as F  # noqa: E402
import refresh_channels as R  # noqa: E402


class TheWindow(unittest.TestCase):
    def test_an_int_window_does_not_raise_and_is_not_a_window(self):
        self.assertTrue(R.day_layer_window_is_current(2, '2026-12-08'))

    def test_a_string_or_short_list_is_not_a_window(self):
        for w in ('x', ['2026-12-08'], {}, 0):
            self.assertTrue(R.day_layer_window_is_current(w, '2026-12-08'))


class TheLayer(unittest.TestCase):
    def test_the_committed_layer_merges_every_row_it_carries(self):
        feed = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))
        path = os.path.join(ROOT, 'pipeline', 'ys_day_layer.json')
        layer = json.load(open(path, encoding='utf-8'))
        res = F.merge_from_repo(feed, path=path)
        accounted = res.get('appended', 0) + res.get('skipped', 0) + res.get('refused', 0)
        self.assertEqual(accounted, len(layer.get('rows') or []))


class TheStep(unittest.TestCase):
    def test_a_failed_refresh_is_not_a_warning_and_every_exit_carries_its_code(self):
        t = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-live.yml'), encoding='utf-8').read()
        self.assertIn('REFRESH_RC=1', t)
        self.assertNotIn('::warning::CHANNELS LANE: refresh_channels.py FAILED', t)
        a = t.index('REFRESH_RC=0')
        b = t.index('could not land the channel build')
        self.assertNotIn('exit 0', t[a:b])


class TheSource(unittest.TestCase):
    def test_the_counter_line_and_the_hard_failures_are_in_the_script(self):
        s = open(os.path.join(ROOT, 'scripts', 'refresh_channels.py'), encoding='utf-8').read()
        self.assertIn('refresh_channels counters:', s)
        self.assertIn("'::error::fixture layer not merged", s)
        self.assertIn('rows went', s)


if __name__ == '__main__':
    unittest.main()
