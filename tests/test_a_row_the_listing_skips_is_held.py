"""A fixture the listing stops naming is carried, not dropped, until it is a week past its own kickoff.

Owner 2026-12-16 (parent 03:27 Cairo): "لو مصدر ساب صف ليلة، الماتش بيختفي من شاشة مصطفى. صف زيادة في ملف أحسن من
ماتش ناقص." Measured on run 49688175453 at 01:22:07Z: pipeline/ys_day_layer.json grew from 14 rows to 32 and lost 14
fixtures dated 2026-12-18..2026-12-22 - all in the future - and the content guard refused the push because a fixture
that has not kicked off may not leave the file.

The hold is not for ever: past HOLD_MAX_DAYS from the row's own kickoff it leaves by the same path, so a fixture that
was really postponed comes back from the source with a new date instead of the old row sitting in the file.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import ys_day_fixtures as Y  # noqa: E402


def row(key, kickoff):
    return {'match_key': key, 'kickoff_utc': kickoff, 'home_ar': 'أ', 'away_ar': 'ب'}


NOW = '2026-12-16T01:00:00Z'


class TheHold(unittest.TestCase):

    def test_a_row_the_listing_did_not_name_is_carried(self):
        old = [row('2026-12-18|19:00|ys:1|ys:2', '2026-12-18T19:00:00Z')]
        fresh = [row('2026-12-17|20:00|ys:3|ys:4', '2026-12-17T20:00:00Z')]
        held, released = Y.hold_unread_rows(fresh, old, NOW)
        self.assertEqual([r['match_key'] for r in held], ['2026-12-18|19:00|ys:1|ys:2'])
        self.assertEqual(released, [])

    def test_a_row_past_its_hold_leaves(self):
        old = [row('2026-12-01|19:00|ys:1|ys:2', '2026-12-01T19:00:00Z')]
        held, released = Y.hold_unread_rows([], old, NOW)
        self.assertEqual(held, [])
        self.assertEqual(released, ['2026-12-01|19:00|ys:1|ys:2'])

    def test_a_row_still_named_is_not_carried_twice(self):
        same = row('2026-12-18|19:00|ys:1|ys:2', '2026-12-18T19:00:00Z')
        held, released = Y.hold_unread_rows([dict(same)], [same], NOW)
        self.assertEqual((held, released), ([], []))

    def test_a_row_with_no_kickoff_cannot_prove_its_age_and_leaves(self):
        held, released = Y.hold_unread_rows([], [{'match_key': 'k1'}], NOW)
        self.assertEqual(held, [])
        self.assertEqual(released, ['k1'])

    def test_the_hold_is_seven_days_by_default(self):
        self.assertEqual(7, Y.HOLD_MAX_DAYS)
        inside = [row('2026-12-22|19:00|ys:1|ys:2', '2026-12-22T19:00:00Z')]
        outside = [row('2026-12-08|19:00|ys:5|ys:6', '2026-12-08T19:00:00Z')]
        held, released = Y.hold_unread_rows([], inside + outside, NOW)
        self.assertEqual([r['match_key'] for r in held], ['2026-12-22|19:00|ys:1|ys:2'])
        self.assertEqual(released, ['2026-12-08|19:00|ys:5|ys:6'])


if __name__ == '__main__':
    unittest.main()
