import contextlib, datetime as dt, io, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import refresh_channels as R

PAGE = ('<h2>\u0627\u0644\u062f\u0648\u0631\u064a \u0627\u0644\u0625\u064a\u0637\u0627\u0644\u064a</h2><table><tr><td><p>A\u0628 - \u062c\u0640</p></td><td>17:00 \u0627\u0644\u0633\u0639\u0648\u062f\u064a\u0629\u060c 18:00 \u0627\u0644\u0625\u0645\u0627\u0631\u0627\u062a</td><td><a href="x">stc tv</a></td><td>c</td></tr>'
        '<tr><td>\u0633 - \u0635</td><td>20:00 \u0627\u0644\u0633\u0639\u0648\u062f\u064a\u0629</td><td>-</td><td></td></tr></table>')


def row(key, h, a, k, pairs=()):
    return {'match_key': key, 'home': h, 'away': a, 'kickoff_utc': k, 'pairs': list(pairs)}


class T(unittest.TestCase):
    def test_parse(self):
        t = R.parse_table(PAGE)
        self.assertEqual(len(t), 2)
        self.assertEqual((t[0]['channel'], t[0]['time_sa']), ('stc tv', (17, 0)))
        self.assertIsNone(t[1]['channel'])

    def test_apply_adds_only_listed_and_marks_blank(self):
        feed = {'matches': [row('k1', 'A\u0628', '\u062c', '2026-12-05T14:00:00Z'),
                            row('k2', 'zz', 'yy', '2026-12-05T11:00:00Z'),
                            row('k3', 'old', 'old2', '2026-12-04T11:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        r = R.apply(feed, R.parse_table(PAGE), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(r['added'], 1)
        # owner 2026-12-07: the pair carries the registry's name and id, not the spelling the page used. A pair
        # naming a registry channel without its id is what failed the channel id gate at 10:56Z.
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel'], '\u0625\u0633 \u062a\u064a \u0633\u064a \u062a\u064a \u0641\u064a')
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel_id'], 'stc-tv')
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel_as_listed'], 'stc tv')
        self.assertIsNone(feed['matches'][0]['pairs'][0]['commentator'])
        self.assertIn('no broadcaster', feed['matches'][1]['channel_note'])
        self.assertNotIn('channel_state', feed['matches'][1])
        self.assertNotIn('channel_state', feed['matches'][2])

    def test_no_wrong_match_and_idempotent(self):
        feed = {'matches': [row('k1', 'qqq', 'www', '2026-12-05T14:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        R.apply(feed, R.parse_table(PAGE), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(feed['matches'][0]['pairs'], [])
        feed = {'matches': [row('k1', 'A\u0628', '\u062c', '2026-12-05T14:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        for _ in range(2):
            R.apply(feed, R.parse_table(PAGE), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(len(feed['matches'][0]['pairs']), 1)


    def test_a_channel_the_registry_cannot_name_writes_no_pair(self):
        """Owner 2026-12-07: fail closed and name it, rather than publish a channel nobody can resolve."""
        page = ('<h2>\u0627\u0644\u062f\u0648\u0631\u064a</h2><table><tr><td><p>A\u0628 - \u062c\u0640</p></td>'
                '<td>17:00 \u0627\u0644\u0633\u0639\u0648\u062f\u064a\u0629\u060c 18:00 \u0627\u0644\u0625\u0645\u0627\u0631\u0627\u062a</td>'
                '<td><a href="x">Zzz Channel 9</a></td><td>c</td></tr></table>')
        feed = {'matches': [row('k1', 'A\u0628', '\u062c', '2026-12-05T14:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        r = R.apply(feed, R.parse_table(page), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(feed['matches'][0]['pairs'], [])
        self.assertEqual(r['channel_not_in_registry'], 1)

    def test_same_channel_other_spelling_not_duplicated(self):
        self.assertEqual(R.chan_keys('beIN SPORTS 1'), R.chan_keys('\u0628\u064a \u0625\u0646 \u0633\u0628\u0648\u0631\u062a 1'))
        self.assertNotEqual(R.chan_keys('beIN SPORTS 1'), R.chan_keys('beIN SPORTS 2'))
        self.assertTrue(R.chan_keys('stc tv') <= R.chan_keys('stc tv / StarzPlay'))


class DayLayerFreshness(unittest.TestCase):
    """A layer for other days must never merge, and must never be deleted either (owner 2026-12-07)."""

    def test_a_window_containing_today_is_current(self):
        self.assertTrue(R.day_layer_window_is_current(['2026-12-07', '2026-12-09'], '2026-12-08'))
        self.assertTrue(R.day_layer_window_is_current(['2026-12-07', '2026-12-09'], '2026-12-07'))

    def test_a_window_that_has_passed_is_stale(self):
        self.assertFalse(R.day_layer_window_is_current(['2026-12-05', '2026-12-07'], '2026-12-08'))
        self.assertFalse(R.day_layer_window_is_current(['2026-12-09', '2026-12-11'], '2026-12-08'))

    def test_a_layer_with_no_window_is_left_to_the_merge_to_report(self):
        self.assertTrue(R.day_layer_window_is_current(None, '2026-12-08'))
        self.assertTrue(R.day_layer_window_is_current([], '2026-12-08'))


class ChannelStateReadsItsOwnBroadcasts(unittest.TestCase):
    """Owner 2026-12-09 (parent): a row may not say `not_yet` while its own `broadcasts` names a channel.

    The published row `2026-12-09|20:00|ys:316652|ys:102035` carried `channel_state: not_yet`,
    `channel_kind: none`, `pairs: []` and a real tv broadcast «المغربية الرياضية» at the same time: the state
    was computed from `pairs` alone, so a channel that arrived on the broadcast layer left the row
    contradicting itself. These cases pin the state and the kind to the row's own evidence in both layers.
    """

    def test_a_broadcast_with_no_pair_is_announced(self):
        m = {'match_key': 'k', 'pairs': [],
             'broadcasts': [{'channel': 'المغربية الرياضية', 'channel_id': 'arryadia', 'channel_kind': 'tv'}]}
        self.assertEqual(R.channel_state_of(m), 'announced')

    def test_the_row_kind_comes_from_the_broadcast_when_there_is_no_pair(self):
        feed = {'matches': [{'match_key': 'k', 'pairs': [], 'channel_kind': 'none',
                             'broadcasts': [{'channel': 'المغربية الرياضية', 'channel_kind': 'tv'}]}]}
        R.fill_channel_kinds(feed)
        self.assertEqual(feed['matches'][0]['channel_kind'], 'tv')

    def test_a_row_with_nothing_still_says_not_yet(self):
        self.assertEqual(R.channel_state_of({'pairs': [], 'broadcasts': []}), 'not_yet')

    def test_an_announced_row_with_no_broadcast_is_unchanged(self):
        # the pre-existing shape: a pair names the channel, broadcasts may be empty
        self.assertEqual(R.channel_state_of({'pairs': [{'channel': 'beIN 1'}], 'broadcasts': []}), 'announced')


if __name__ == '__main__':
    unittest.main()


class ALayerThatRaisesTurnsTheRunRed(unittest.TestCase):
    """2026-12-10 (parent): channel_listing_layer raised on its second row, the cycle printed one line, wrote the
    file and exited 0. A whole tv-guide round was dropped and the run said it was fine - a green run that lies,
    which is worse than a red one. The raise is recorded, the file is still written, and the run is red.
    """

    def setUp(self):
        R.LAYER_FAILURES[:] = []
        self.addCleanup(R.LAYER_FAILURES.clear)

    def _module(self, name, fn):
        import sys
        import types
        mod = types.ModuleType(name)
        mod.apply_layer = fn
        sys.modules[name] = mod
        self.addCleanup(sys.modules.pop, name, None)
        return name

    def test_a_layer_that_raises_is_recorded_not_only_printed(self):
        # 2026-12-11 (parent): this test asserted on a message the function also prints, and the print carries the
        # real `::error::` annotation the lane uses to turn a step red. So a green suite painted red lines on the run
        # page - run 24 of match-channels-file printed "CHANNELS LANE: x apply failed: ValueError: boom" between a
        # passing suite and its own `tests: 108 passed` line. A green suite that paints red trains everyone to ignore
        # red, which is how a real one is missed later. The message is still asserted; the annotation is not emitted.
        def boom(args=None):
            raise AttributeError("'set' object has no attribute 'get'")
        name = self._module('fake_layer_that_raises', boom)
        with contextlib.redirect_stdout(io.StringIO()):
            recorded = R.apply_layer_or_record(name, 'channel listing')
        self.assertFalse(recorded)
        self.assertEqual(len(R.LAYER_FAILURES), 1)
        self.assertIn('channel listing apply failed', R.LAYER_FAILURES[0])
        self.assertIn("'set' object has no attribute 'get'", R.LAYER_FAILURES[0])

    def test_the_cycle_exits_non_zero_when_a_layer_raised(self):
        self.assertEqual(R.layer_exit_code([]), 0)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = R.layer_exit_code(['x apply failed: ValueError: boom'])
        self.assertEqual(code, 1)
        # the annotation is what makes the step red, so it is asserted here instead of being printed into the log
        self.assertIn('::error::CHANNELS LANE: x apply failed', out.getvalue())

    def test_a_layer_that_applies_leaves_the_run_green(self):
        name = self._module('fake_layer_that_works', lambda args=None: 0)
        self.assertTrue(R.apply_layer_or_record(name, 'ys layer'))
        self.assertEqual(R.layer_exit_code(R.LAYER_FAILURES), 0)
