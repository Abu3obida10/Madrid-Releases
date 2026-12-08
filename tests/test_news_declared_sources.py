"""The denominator is a hand-written list, not the feeds that happened to answer.

Owner 2026-12-08 (parent), measured at 11:45Z: alaraby_sport moved failed -> redirect -> refused in two hours and
`publish: false` came with it, so it left the denominator. The same block then said `feeds.read 11 of 15`,
`failed: 0` and `ok: true`. A denominator that shrinks with the failures is a report that always agrees with itself.

The contract these tests hold:
  * `off_by_design` is a list written in the file, with a reason beside each name. A source never joins it by failing.
  * `declared` is every other feed, fixed by that list - flipping a feed's `publish` flag off does not shrink it.
  * `read` is the declared feeds that kept an item this build.
  * `ok` is false when `read < declared`, whatever `failed` says.
  * the block carries declared, read and failed together, so the difference is visible without arithmetic.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
_spec = importlib.util.spec_from_file_location('B', os.path.join(ROOT, 'scripts', 'build_news_ticker.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

NOW = B.dt.datetime(2026, 12, 8, 11, 45, tzinfo=B.dt.timezone.utc)


def block(feed_health, per=None):
    return B.source_health_block(NOW, per or {}, feed_health, [], {}, {}, {})


def all_declared(over=None):
    rows = {n: {'ok': True, 'items_kept': 4, 'items_display': 2} for n in B.DECLARED_FEEDS}
    rows.update(over or {})
    return rows


class OffByDesignIsWrittenByHand(unittest.TestCase):
    def test_every_name_has_a_reason_and_is_a_real_feed(self):
        names = {f['name'] for f in B.FEEDS}
        for name, reason in B.OFF_BY_DESIGN:
            self.assertIn(name, names)
            self.assertTrue(reason.strip(), '%s needs a reason beside it' % name)

    def test_the_list_matches_the_feeds_that_do_not_publish(self):
        off = {f['name'] for f in B.FEEDS if not f.get('publish', True)}
        self.assertTrue(set(B.OFF_BY_DESIGN_NAMES) <= off)

    def test_a_feed_that_refuses_access_is_not_off_by_design(self):
        # the exact reversal: a source we said we use stays declared however it answers
        self.assertNotIn('alaraby_sport', B.OFF_BY_DESIGN_NAMES)
        self.assertIn('alaraby_sport', B.DECLARED_FEEDS)


class TheDenominatorDoesNotShrink(unittest.TestCase):
    def test_declared_is_every_feed_minus_the_hand_written_list(self):
        self.assertEqual(len(B.DECLARED_FEEDS) + len(B.OFF_BY_DESIGN_NAMES), len(B.FEEDS))

    def test_a_declared_feed_that_cannot_read_makes_the_block_red(self):
        rows = all_declared({'alaraby_sport': {'ok': False, 'items_kept': 0, 'error': 'source_refuses_access'}})
        h = block(rows)
        self.assertEqual(h['feeds']['declared'], len(B.DECLARED_FEEDS))
        self.assertEqual(h['feeds']['read'], len(B.DECLARED_FEEDS) - 1)
        self.assertFalse(h['ok'])
        self.assertEqual([(r['name'], r['state']) for r in h['failed']], [('alaraby_sport', 'refused')])

    def test_a_short_read_is_red_even_with_no_failed_row(self):
        rows = all_declared()
        rows.pop('alarabiya_sport', None)
        h = block(rows)
        self.assertEqual(h['failed'], [])
        self.assertLess(h['feeds']['read'], h['feeds']['declared'])
        self.assertFalse(h['ok'], 'read below declared is red on its own')

    def test_every_declared_feed_reading_is_green(self):
        h = block(all_declared())
        self.assertEqual(h['feeds']['read'], h['feeds']['declared'])
        self.assertTrue(h['ok'])

    def test_the_three_numbers_ship_together(self):
        f = block(all_declared())['feeds']
        for key in ('declared', 'read', 'failed'):
            self.assertIn(key, f)


if __name__ == '__main__':
    unittest.main()
