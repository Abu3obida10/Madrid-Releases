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

    def test_an_event_in_the_live_window_is_not_a_channel_row(self):
        """Owner 2026-12-10: a goal event is real and is not a channel. Calling it a yield is how six channels read
        as working while the served file carried no channel row from any of them."""
        news = {'x': {'ok': True, 'posts': 20, 'posts_24h': 20, 'last_post_at': '2026-12-10T10:27:31Z'}}
        r = T.classify('x', news, {}, {'x'}, {'x': 52}, {}, NOW)
        self.assertEqual(r['state'], 'news_only')
        self.assertFalse(r['contributed_to_served_file'])

    def test_a_fresh_channel_row_in_the_served_file_is_the_only_yield(self):
        news = {'x': {'ok': True, 'posts': 20, 'posts_24h': 20, 'last_post_at': '2026-12-10T10:27:31Z'}}
        r = T.classify('x', news, {}, {'x'}, {}, {'x': '2026-12-10'}, NOW)
        self.assertEqual(r['state'], 'yields')
        self.assertTrue(r['contributed_to_served_file'])

    def test_the_recorded_pause_wins_over_a_guess_from_the_logs(self):
        paused = {'x': {'state': 'gone', 'why': 'measured elsewhere', 'measured_at': '2026-12-10'}}
        news = {'x': {'ok': True, 'posts': 0, 'posts_24h': 0, 'last_post_at': None}}
        r = T.classify('x', news, {}, {'x'}, {}, {}, NOW, paused)
        self.assertEqual(r['state'], 'gone')


class TheFetchListDropsOnlyThroughARecord(unittest.TestCase):
    def test_every_paused_name_carries_the_measurement_that_took_it_out(self):
        self.assertTrue(M.TG_PAUSED)
        for name, rec in M.TG_PAUSED.items():
            # a paused name is named either in this lane's own list or in the registry the lanes share: a pause
            # whose channel is named nowhere cannot be reversed by deleting one entry
            self.assertTrue(name in M.TG_ALL or name in T.NOT_FETCHED,
                            '%s is paused and named in no list' % name)
            self.assertTrue(rec.get('why'), '%s is paused with no reason' % name)
            self.assertTrue(rec.get('measured_at'), '%s is paused with no date on the measurement' % name)
            # a channel read every cycle that produces nothing is paused on the same record, with its own state.
            # `no_table` is OWSR_3: alive and posting, and carrying a competition list that links away instead
            # of a table - a different thing, not a broken read, and not a channel that will start yielding.
            self.assertIn(rec.get('state'), ('gone', 'quiet', 'read_no_yield', 'no_table'))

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


class AChannelThatWasClosedIsRecorded(unittest.TestCase):
    def test_fixturesonsat_is_excluded_with_its_reason(self):
        rec = T.EXCLUDED.get('fixturesonsat')
        self.assertIsNotNone(rec, 'fixturesonsat was named by the owner and is not in any lane; it has to be recorded')
        self.assertEqual(rec['state'], 'excluded')
        self.assertIn('2026-11-08', rec['why'])
        self.assertTrue(rec.get('measured_by'))

    def test_an_excluded_channel_is_in_the_written_state_and_in_no_fetch_list(self):
        doc = T.build()
        handles = {r['handle']: r for r in doc['channels']}
        self.assertIn('fixturesonsat', handles)
        self.assertEqual(handles['fixturesonsat']['state'], 'excluded')
        self.assertNotIn('fixturesonsat', M.TG_ALL)
        self.assertNotIn('fixturesonsat', T.OWNER_LIST)


class TheOwnerSpellsAPlatformMoreThanOneWay(unittest.TestCase):
    """The spellings he named are resolved where the file is written, not by the bare index.

    Owner 2026-12-10 (parent): a test ships with the patch that makes it true. These three assertions were written
    against `build_platform_index` alone, which no table fills, so they asserted a value the code never produced and
    the suite went red on main the moment this file landed. The spellings are now in `channel_merge.
    PLATFORM_ALIASES_ADDED` and are asserted through the fill in tests/test_platform_spellings_unified.py.
    """

    def test_the_index_invents_no_platform_of_its_own(self):
        # an empty table names nothing: every spelling of a platform has to be written down, never inferred
        idx = B.build_platform_index({}, {})
        self.assertIsNone(B.platform_of('star player', idx))

    def test_a_numbered_tv_channel_is_not_claimed_by_its_networks_platform(self):
        # Thmanyah is exact-only, so the bare token cannot claim «ثمانية 1»; the row is named through the table's
        # own whole-name entry with the trailing number dropped, which is a different question from this one.
        idx = B.build_platform_index({'Thmanyah': ['ثمانية']}, {'Thmanyah': ['ثمانية']})
        self.assertIsNone(B.platform_of('ثمانية 1', idx))


if __name__ == '__main__':
    unittest.main()
