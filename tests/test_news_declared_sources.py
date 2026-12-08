"""The denominator is a hand-written list, not the feeds that happened to answer.

Owner 2026-12-08 (parent), measured at 11:45Z: alaraby_sport moved failed -> redirect -> refused in two hours and
`publish: false` came with it, so it left the denominator. The same block then said `feeds.read 11 of 15`,
`failed: 0` and `ok: true`. A denominator that shrinks with the failures is a report that always agrees with itself.

The contract these tests hold:
  * `off_by_design` is a list written in the file, with a reason beside each name. A source never joins it by failing.
  * `declared` is every other feed, fixed by that list - flipping a feed's `publish` flag off does not shrink it.
  * `read` is the declared feeds that answered AND put a line on the strip this build.
  * every declared feed is one of three things, and the three add up to `declared`: read, a recorded state
    (`refused_known` for a refusal someone wrote down, `stale`/`empty` for a desk that answered with nothing
    new), or unexplained - and an unexplained one is named in `failed`.
  * `ok` is false when any declared feed is unexplained, and true when every one of them is accounted for.
    Owner 2026-12-08 (parent), 12:09: "no feed passes without saying what it is" - which replaced the interim
    rule this file was written for ("read below declared is red on its own, whatever `failed` says").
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

    def test_a_declared_feed_that_cannot_read_is_accounted_for_not_hidden(self):
        # Owner 2026-12-08 (parent), 12:09: the refusal has a name and a date, so it is a KNOWN state - it comes
        # out of `failed`, it stays in the counts, and the gate is green because nothing is unexplained. What the
        # interim version of this test asserted (a permanent red for a recorded refusal) is what the third state
        # replaced: an alarm that is always red is not an alarm.
        rows = all_declared({'alaraby_sport': {'ok': False, 'items_kept': 0, 'error': 'source_refuses_access'}})
        h = block(rows)
        self.assertEqual(h['feeds']['declared'], len(B.DECLARED_FEEDS))
        self.assertEqual(h['feeds']['read'], len(B.DECLARED_FEEDS) - 1)
        self.assertEqual(h['failed'], [])
        self.assertTrue(h['ok'])
        self.assertEqual([(r['name'], r['state']) for r in h['refused_known']],
                         [('alaraby_sport', B.REFUSED_KNOWN_STATE)])
        self.assertEqual(h['feeds']['read'] + h['feeds']['known'] + h['feeds']['unexplained'],
                         h['feeds']['declared'])

    def test_a_declared_feed_that_did_not_answer_is_named_not_silent(self):
        # Owner 2026-12-08 (parent), 12:09: "no feed passes without saying what it is". A declared desk with no
        # row and no recorded state is the one thing that may not slip through, so it is named in `failed` and
        # the gate is red - the same verdict the interim test wanted, now with the desk named instead of absent.
        rows = all_declared()
        rows.pop('alarabiya_sport', None)
        h = block(rows)
        self.assertEqual([(r['name'], r['state']) for r in h['failed']], [('alarabiya_sport', 'fetch')])
        self.assertLess(h['feeds']['read'], h['feeds']['declared'])
        self.assertEqual(h['feeds']['unexplained'], 1)
        self.assertFalse(h['ok'], 'an unexplained declared feed is red')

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
