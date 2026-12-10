"""Every channel the owner named carries a recorded state, and a paused channel says why it is paused.

Owner 2026-12-10 (parent): ten of the sixteen channels he listed returned nothing, `matches_today2317260` was
still being fetched every cycle although the account is gone, and nobody could say which channel was dead and
which was merely quiet. The answer is a state per channel built from the lanes' own logs, and a fetch list that
drops a channel only through a written record - never by deleting a name.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = _load('tg_status', 'scripts/telegram_channels_status.py')
B = _load('bb', 'scripts/build_broadcasts.py')
M = _load('cm', 'scripts/channel_merge.py')

NOW = '2026-12-10T11:35:23Z'


class AChannelIsGoneNotQuiet(unittest.TestCase):
    def test_a_preview_that_answers_with_nothing_is_gone(self):
        news = {'x': {'ok': True, 'posts': 0, 'posts_24h': 0, 'last_post_at': None}}
        r = T.classify('x', news, {}, {'x'}, {}, {}, NOW)
        self.assertEqual(r['state'], 'gone')

    def test_a_channel_with_no_post_in_the_window_is_quiet_and_keeps_its_last_post(self):
        news = {'x': {'ok': True, 'posts': 3, 'posts_24h': 0, 'last_post_at': '2026-12-08T20:07:40Z'}}
        r = T.classify('x', news, {}, {'x'}, {}, {}, NOW)
        self.assertEqual(r['state'], 'quiet')
        self.assertEqual(r['last_post_at'], '2026-12-08T20:07:40Z')
        self.assertGreater(r['post_age_days'], 1)

    def test_a_channel_that_posts_and_yields_nothing_is_read_no_yield(self):
        news = {'x': {'ok': True, 'posts': 15, 'posts_24h': 3, 'last_post_at': '2026-12-10T06:53:08Z'}}
        r = T.classify('x', news, {}, {'x'}, {}, {}, NOW)
        self.assertEqual(r['state'], 'read_no_yield')

    def test_a_row_from_last_week_is_not_a_current_yield(self):
        news = {'x': {'ok': True, 'posts': 19, 'posts_24h': 6, 'last_post_at': '2026-12-10T09:52:21Z'}}
        r = T.classify('x', news, {}, {'x'}, {}, {'x': '2026-12-04'}, NOW)
        self.assertEqual(r['state'], 'read_no_yield')

    def test_an_event_in_the_live_window_is_a_yield(self):
        news = {'x': {'ok': True, 'posts': 20, 'posts_24h': 20, 'last_post_at': '2026-12-10T10:27:31Z'}}
        r = T.classify('x', news, {}, {'x'}, {'x': 52}, {}, NOW)
        self.assertEqual(r['state'], 'yields')

    def test_the_recorded_pause_wins_over_a_guess_from_the_logs(self):
        paused = {'x': {'state': 'gone', 'why': 'measured elsewhere', 'measured_at': '2026-12-10'}}
        news = {'x': {'ok': True, 'posts': 0, 'posts_24h': 0, 'last_post_at': None}}
        r = T.classify('x', news, {}, {'x'}, {}, {}, NOW, paused)
        self.assertEqual(r['state'], 'gone')


class TheFetchListDropsOnlyThroughARecord(unittest.TestCase):
    def test_every_paused_name_carries_the_measurement_that_took_it_out(self):
        self.assertTrue(M.TG_PAUSED)
        for name, rec in M.TG_PAUSED.items():
            self.assertIn(name, M.TG_ALL, '%s is paused and not even in the list' % name)
            self.assertTrue(rec.get('why'), '%s is paused with no reason' % name)
            self.assertTrue(rec.get('measured_at'), '%s is paused with no date on the measurement' % name)
            self.assertIn(rec.get('state'), ('gone', 'quiet'))

    def test_a_paused_channel_is_not_fetched(self):
        for name in M.TG_PAUSED:
            self.assertNotIn(name, M.TG)

    def test_a_gone_account_leaves_the_fetch_list(self):
        self.assertIn('matches_today2317260', M.TG_ALL)
        self.assertNotIn('matches_today2317260', M.TG)

    def test_the_health_line_prints_what_was_skipped(self):
        # the skipped map is built from TG_PAUSED on every run, so a fetch that stops says so in the log
        skipped = M.paused_health()
        self.assertEqual(sorted(skipped), sorted(M.TG_PAUSED))
        for name, rec in skipped.items():
            self.assertTrue(rec['why'], '%s is printed as skipped with no reason' % name)
            self.assertTrue(rec['measured_at'], '%s is printed as skipped with no measurement date' % name)


class TheOwnerSpellsAPlatformMoreThanOneWay(unittest.TestCase):
    def setUp(self):
        self.idx = B.build_platform_index({'Starz Play': ['starzplay'], 'MBC': ['mbc'],
                                           'Shasha': ['شاشا'], 'STC': ['stc']},
                                          {'Thmanyah': ['ثمانية']})

    def test_the_spellings_he_named_resolve_to_the_platform(self):
        self.assertEqual(B.platform_of('star player', self.idx), 'Starz Play')
        self.assertEqual(B.platform_of('stars player hd', self.idx), 'Starz Play')
        self.assertEqual(B.platform_of('MBC شاهد | رياضة', self.idx), 'MBC')

    def test_a_numbered_tv_channel_is_not_claimed_by_its_networks_platform(self):
        # Thmanyah is exact-only: «ثمانية 1» is a channel of its own and carries no platform
        self.assertIsNone(B.platform_of('ثمانية 1', self.idx))

    def test_the_extra_spellings_never_add_a_platform_the_table_does_not_have(self):
        idx = B.build_platform_index({}, {})
        self.assertIsNone(B.platform_of('star player', idx))


if __name__ == '__main__':
    unittest.main()
