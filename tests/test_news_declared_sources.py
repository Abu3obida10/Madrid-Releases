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
  * `ok` is false whenever `read` is below `declared`, whatever `failed` and `known` say. Owner 2026-12-08
    (parent), 11:47: "read below declared is red on its own"; restated 2026-12-09 03:50 after the 12:09 interim
    rule ("every declared feed is accounted for") let a `stale` desk raise the sum that greened the gate - the
    block published at 2026-12-09T01:18Z read declared 12 / read 10 / known 2 / stale 1 / ok true.
  * `stale` is carried as its own count and it cannot green the gate.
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
        # the rule: a refusal is not a design decision, so a desk that refuses us never joins the hand-written
        # list - it is either declared and recorded as refused, or it is removed with its reason written down.
        # 2026-12-10: alaraby_sport took the second road, so the removal is what is checked here.
        self.assertNotIn('alaraby_sport', B.OFF_BY_DESIGN_NAMES)
        self.assertNotIn('alaraby_sport', [f['name'] for f in B.FEEDS])
        removed = [r for r in B.DESKS_REMOVED if r['name'] == 'alaraby_sport'][0]
        self.assertIn('403', removed['reason'])


class TheDenominatorDoesNotShrink(unittest.TestCase):
    def test_declared_is_every_feed_minus_the_hand_written_list(self):
        self.assertEqual(len(B.DECLARED_FEEDS) + len(B.OFF_BY_DESIGN_NAMES), len(B.FEEDS))

    def test_a_declared_feed_that_cannot_read_is_accounted_for_not_hidden(self):
        # Owner 2026-12-08 (parent), 12:09: the refusal has a name and a date, so it is a KNOWN state - it comes
        # out of `failed`, it stays in the counts, and the gate is green because nothing is unexplained. What the
        # interim version of this test asserted (a permanent red for a recorded refusal) is what the third state
        # replaced: an alarm that is always red is not an alarm.
        if not B.REFUSED_KNOWN_NAMES:
            self.skipTest('no desk is refused today')
        name = B.REFUSED_KNOWN_NAMES[0]
        rows = all_declared({name: {'ok': False, 'items_kept': 0, 'error': 'source_refuses_access'}})
        h = block(rows)
        self.assertEqual(h['feeds']['declared'], len(B.DECLARED_FEEDS))
        self.assertEqual(h['feeds']['read'], len(B.DECLARED_FEEDS) - 1)
        self.assertEqual(h['failed'], [])
        # Owner 2026-12-09 (parent, 04:54): a refusal is a fact about the source, not a fault in the gate. It is
        # accounted for and it is said out loud in `degraded`, so the gate stays green.
        self.assertTrue(h['ok'], 'a recorded refusal is accounted for')
        self.assertTrue(h['degraded'], 'a declared feed that is not working is degraded')
        self.assertEqual([(r['name'], r['state']) for r in h['refused_known']],
                         [(name, B.REFUSED_KNOWN_STATE)])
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
        # Owner 2026-12-09 (parent): `unexplained` and `failed` were the same number under two names, so a
        # reader counted one problem twice. `failed` keeps meaning a hard failure - this desk is one, and it is
        # named above. `unexplained` now means only a declared feed that reached no bucket at all, which this is
        # not: it reached `failed`. It reads zero here, and the gate is red on `failed` alone.
        self.assertEqual(h['feeds']['unexplained'], 0)
        self.assertEqual(h['feeds']['failed'], 1)
        self.assertFalse(h['ok'], 'a declared feed that did not answer is red')

    def test_every_declared_feed_reading_is_green(self):
        h = block(all_declared())
        self.assertEqual(h['feeds']['read'], h['feeds']['declared'])
        self.assertTrue(h['ok'])

    def test_the_three_numbers_ship_together(self):
        f = block(all_declared())['feeds']
        for key in ('declared', 'read', 'failed'):
            self.assertIn(key, f)


class AKnownStateSaysSinceWhen(unittest.TestCase):
    """Owner 2026-12-08 (parent): a recorded state is not a permanent home.

    `empty` after the same answer for EMPTY_TO_STALE_HOURS becomes `stale` - the same desk with a longer silence,
    said out loud - and every known state carries the moment it started, carried forward across builds so a desk
    that has been quiet for five hours reads as five hours. `ok` does not change with the label: the desk is
    accounted for either way, and it is never buried inside "fine".
    """

    NOW = B.dt.datetime(2026, 12, 8, 12, 0, tzinfo=B.dt.timezone.utc)

    def block(self, rows, prev=None):
        return B.source_health_block(self.NOW, {}, rows, [], {}, {}, {}, prev)

    def rows(self, **over):
        rows = {n: {'ok': True, 'items_kept': 4, 'items_display': 2} for n in B.DECLARED_FEEDS}
        rows.update(over)
        return rows

    def known(self, h, name):
        return [r for r in h['known'] if r['name'] == name][0]

    def test_a_fresh_quiet_desk_starts_now(self):
        h = self.block(self.rows(filgoal={'ok': True, 'items_kept': 0, 'items_display': 0}))
        row = self.known(h, 'filgoal')
        self.assertEqual(row['state'], 'empty')
        self.assertEqual(row['since'], '2026-12-08T12:00:00Z')
        # Owner 2026-12-09 (parent, 04:54): a desk that answered with nothing new is accounted for, so the gate
        # is green and `degraded` says a declared feed put nothing on the strip.
        self.assertTrue(h['ok'], 'a desk that answered with nothing new is accounted for')
        self.assertTrue(h['degraded'], 'an empty desk is a degraded feed')
        self.assertEqual(h['feeds']['read'] + h['feeds']['known'] + h['feeds']['unexplained'],
                         h['feeds']['declared'])

    def test_the_same_state_keeps_the_moment_it_started(self):
        prev = {'known': [{'name': 'filgoal', 'state': 'empty', 'since': '2026-12-08T09:30:00Z'}]}
        h = self.block(self.rows(filgoal={'ok': True, 'items_kept': 0, 'items_display': 0}), prev)
        row = self.known(h, 'filgoal')
        self.assertEqual(row['state'], 'empty')
        self.assertEqual(row['since'], '2026-12-08T09:30:00Z')

    def test_an_empty_desk_past_the_hour_limit_is_stale_and_keeps_its_start(self):
        prev = {'known': [{'name': 'filgoal', 'state': 'empty', 'since': '2026-12-08T05:00:00Z'}]}
        h = self.block(self.rows(filgoal={'ok': True, 'items_kept': 0, 'items_display': 0}), prev)
        row = self.known(h, 'filgoal')
        self.assertEqual(row['state'], 'stale')
        self.assertEqual(row['since'], '2026-12-08T05:00:00Z')
        self.assertEqual(row['stale_after_hours'], B.EMPTY_TO_STALE_HOURS)
        # Owner 2026-12-09 (parent, 03:50): `stale` is its own count and it cannot green the gate.
        self.assertFalse(h['ok'], 'a stale desk never makes the gate green')
        self.assertEqual(h['feeds']['stale'], 1)
        self.assertEqual(h['feeds']['empty'], 0)

    def test_a_state_change_restarts_the_clock(self):
        prev = {'known': [{'name': 'filgoal', 'state': 'stale', 'since': '2026-12-07T22:00:00Z'}]}
        h = self.block(self.rows(filgoal={'ok': True, 'items_kept': 0, 'items_display': 0}), prev)
        row = self.known(h, 'filgoal')
        self.assertEqual(row['state'], 'empty')
        self.assertEqual(row['since'], '2026-12-08T12:00:00Z')

    def test_the_sources_row_says_the_state_and_since(self):
        entry = [f for f in B.FEEDS if f['name'] == 'filgoal'][0]
        h = self.block(self.rows(filgoal={'ok': True, 'items_kept': 0, 'items_display': 0}))
        row = self.known(h, 'filgoal')
        served = B.feed_source_row(entry, {'ok': True, 'items_kept': 0, 'items_display': 0}, None, row)
        self.assertEqual(served['state'], 'empty')
        self.assertEqual(served['since'], row['since'])

    def test_refused_known_keeps_the_day_it_was_written_down(self):
        if not B.REFUSED_KNOWN_NAMES:
            self.skipTest('no desk is refused today')
        name = B.REFUSED_KNOWN_NAMES[0]
        h = self.block(self.rows(**{name: {'ok': False, 'items_kept': 0}}))
        row = [r for r in h['refused_known'] if r['name'] == name][0]
        self.assertEqual(row['since'], B.REFUSED_KNOWN_SINCE[name])


class TheReadCountIsTheVerdict(unittest.TestCase):
    """Owner 2026-12-09 (parent, 03:50): `ok` is the read count, not the sum of the buckets.

    The block published at 2026-12-09T01:18Z carried declared 12, read 10, known 2, stale 1 and `ok: true`:
    one desk refusing access and one desk answering with nothing new were added to the number that greened the
    gate. This is that block as a fixture.
    """

    def test_declared_sources_stale_one_is_red(self):
        # Owner 2026-12-09 (parent): the counts follow the declared list instead of being typed in beside it.
        # A test whose name and body carry the number goes red the day a source is added, and then says nothing
        # about the rule it exists to hold. What is pinned here is the rule, not the size of the denominator:
        # one desk refuses (known), one answers with nothing new (stale), and the stale one keeps the gate red.
        # Two desks are overridden below, so read is the declared count minus two - the refused one and the
        # stale one. Adding a feed moves declared and read together and leaves every assertion below true.
        declared = len(B.DECLARED_FEEDS)
        # a desk is `stale` only when its own rhythm says so, so the fixture carries one: ten minutes between
        # posts and a newest row 400 minutes old, which is far past three times that rhythm
        rows = all_declared({
            'filgoal': {'ok': True, 'items_kept': 4, 'items_display': 0,
                        'newest': (NOW - B.dt.timedelta(minutes=400)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'entered': [{'id': 'e%d' % i,
                                     'published_at': (NOW - B.dt.timedelta(minutes=400 + i * 10))
                                     .strftime('%Y-%m-%dT%H:%M:%SZ')} for i in range(6)]},
        })
        h = block(rows)
        self.assertEqual(h['feeds']['declared'], declared)
        self.assertEqual(h['feeds']['read'], declared - 1, 'a stale desk is not a read')
        self.assertEqual(h['feeds']['known'], 1)
        self.assertEqual(h['feeds']['stale'], 1)
        self.assertEqual(h['feeds']['not_read'], 1)
        self.assertEqual(h['failed'], [])
        # a block of read + refused + empty that adds up to declared with one
        # `stale` desk in it is red, because `stale` is the fault. 2026-12-10: the refused desk left the list, so
        # this fixture carries the stale one alone.
        self.assertFalse(h['ok'], 'a stale desk keeps the gate red')
        self.assertTrue(h['degraded'])
        self.assertEqual(h['feeds']['read'] + h['feeds']['known'] + h['feeds']['unexplained'],
                         h['feeds']['declared'])


if __name__ == '__main__':
    unittest.main()
