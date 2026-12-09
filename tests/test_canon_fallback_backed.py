#!/usr/bin/env python3
"""A row that says its kickoff came back from canon must show the canon that holds it.

Owner 2026-12-09 (parent 09:45): kickoff_policy grew a sixth kind, canon_fallback - a refused reading whose time was
recovered from the canon record beside the row - and source_kind_conflicts had no branch for it, so the build check
passed the kind by not knowing it. A new kind that nothing judges is not a fault today and is one in a week.

Both sides are held here: the build's own check (kickoff_policy.source_kind_conflicts) and the gate's reader on the
published file (validate_feeds.check_canon_fallback_backing). Both build their own rows; nothing here reads a
published file, so nothing here goes red by the clock.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import kickoff_policy as KP  # noqa: E402
import validate_feeds as V  # noqa: E402

KEY = '2026-12-10|18:00|ys:101752|ys:101745'
CANON = '2026-12-10T18:00:00Z|ys:101752|ys:101745'
READ = 'https://www.ysscores.com/ar/match_date_to?December 10,2026'


def row(**over):
    r = {'match_key': KEY, 'kickoff_utc': '2026-12-10T18:00:00Z', 'kickoff_source_kind': KP.KIND_CANON_FALLBACK,
         'kickoff_source': READ, 'canon': CANON}
    r.update(over)
    return r


class TheBuildCheck(unittest.TestCase):
    def test_a_fallback_its_canon_backs_is_not_a_conflict(self):
        self.assertEqual(KP.source_kind_conflicts([row()]), [])

    def test_a_canon_with_no_time_is_a_conflict(self):
        found = KP.source_kind_conflicts([row(canon='NA|ys:101752|ys:101745')])
        self.assertEqual([f['why'] for f in found], ['canon_fallback with no time in canon'])

    def test_a_canon_that_holds_another_minute_is_a_conflict(self):
        found = KP.source_kind_conflicts([row(canon='2026-12-10T20:00:00Z|ys:101752|ys:101745')])
        self.assertEqual(len(found), 1)
        self.assertIn('canon_fallback whose canon holds', found[0]['why'])
        self.assertIn('20:00', found[0]['why'])

    def test_a_row_with_no_canon_field_at_all_is_a_conflict(self):
        r = row()
        del r['canon']
        self.assertEqual(len(KP.source_kind_conflicts([r])), 1)

    def test_the_branch_does_not_fire_on_another_kind(self):
        # own_read carries a page and no canon: the canon branch must leave it to its own rule.
        self.assertEqual(KP.source_kind_conflicts([row(kickoff_source_kind=KP.KIND_OWN_READ, canon=None)]), [])


class TheGateCheck(unittest.TestCase):
    @staticmethod
    def errors(rows):
        res = {'errors': [], 'warnings': []}
        V.check_canon_fallback_backing(res, [(m['match_key'], m) for m in rows], {'now': '2026-12-09T08:00:00Z'})
        return res['errors']

    def test_a_fallback_its_canon_backs_raises_nothing(self):
        self.assertEqual(self.errors([row()]), [])

    def test_an_unbacked_fallback_is_an_error_with_its_row_named(self):
        errs = self.errors([row(canon='NA|ys:101752|ys:101745')])
        self.assertEqual([e['check'] for e in errs], ['canon_fallback_unbacked'])
        self.assertEqual(errs[0]['count'], 1)
        self.assertIn(KEY, errs[0]['sample'][0])

    def test_the_comparison_is_on_the_instant_not_the_string(self):
        # The channels lane may write milliseconds; the same minute is the same minute.
        self.assertEqual(self.errors([row(canon='2026-12-10T18:00:00.000Z|ys:101752|ys:101745')]), [])

    def test_a_row_of_another_kind_is_not_read_here(self):
        self.assertEqual(self.errors([row(kickoff_source_kind=KP.KIND_LISTING_READ, canon=None)]), [])

    def test_the_ceiling_is_zero_and_carries_the_day_it_was_measured(self):
        self.assertEqual(V.CANON_FALLBACK_UNBACKED, 0)
        self.assertTrue(V.CANON_FALLBACK_MEASURED.startswith('2026-12-09'))


if __name__ == '__main__':
    unittest.main()
