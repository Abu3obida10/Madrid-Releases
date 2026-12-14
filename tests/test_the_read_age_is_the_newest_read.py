#!/usr/bin/env python3
"""The age of a commentator read is the newest read on the row, not the provenance clock.

Owner 2026-12-14 10:45 Cairo (parent): three fixtures carried `commentator_read_at_utc` 2026-12-14T04:48:10Z and a
`commentator_provenance.read_at_utc` from 2026-12-11T15:53Z. `settle_commentator_read_state` took the provenance
because it came first in an `or`, so a page read four hours earlier was published as `stale_read` at 64.5 hours -
and the lane's own queue, which reads that field, sent the same three pages back to be read again on the next
cycle. A stale flag that is wrong is worse than no flag: it is a number a person plans work around.

The age is now the newest moment the row carries for this fixture's commentator: the provenance read, the row's own
commentator read clock, or the lane's `name_checked_no_name` block.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as m  # noqa: E402

NOW = dt.datetime(2026, 12, 14, 8, 45, tzinfo=dt.timezone.utc)


def a_row(**kw):
    rec = {'match_key': 'k', 'commentator_state': 'not_listed',
           'commentator_provenance': {'source_url': 'https://www.ysscores.com/ar/match/5970227/x',
                                      'read_at_utc': '2026-12-11T15:53:00Z'}}
    rec.update(kw)
    return rec


class TheAgeIsTheNewestRead(unittest.TestCase):
    def test_a_newer_commentator_read_clock_beats_an_older_provenance(self):
        rec = a_row(commentator_read_at_utc='2026-12-14T04:48:10Z')
        m.settle_commentator_read_state([rec], NOW)
        self.assertEqual(rec['commentator_read_state'], 'fresh')
        self.assertEqual(rec['commentator_read_age_hours'], 3.9)

    def test_the_provenance_clock_still_counts_when_it_is_the_newest(self):
        rec = a_row(commentator_read_at_utc='2026-12-11T02:00:00Z')
        m.settle_commentator_read_state([rec], NOW)
        self.assertEqual(rec['commentator_read_state'], 'stale_read')
        self.assertAlmostEqual(rec['commentator_read_age_hours'], 64.9, places=1)

    def test_the_lanes_own_check_block_counts_too(self):
        rec = a_row(commentator_read_at_utc=None,
                    name_checked_no_name={'source_url': 'https://www.ysscores.com/ar/match/5970227/x',
                                          'read_at_utc': '2026-12-14T08:00:00Z'})
        m.settle_commentator_read_state([rec], NOW)
        self.assertEqual(rec['commentator_read_state'], 'fresh')
        self.assertEqual(rec['commentator_read_age_hours'], 0.8)

    def test_a_row_with_no_clock_at_all_is_never_read(self):
        rec = a_row(commentator_read_at_utc=None)
        rec['commentator_provenance'] = {}
        m.settle_commentator_read_state([rec], NOW)
        self.assertEqual(rec['commentator_read_state'], 'never_read')

    def test_a_sentence_in_the_clock_is_not_a_moment(self):
        rec = a_row(commentator_read_at_utc='read on the 13th')
        rec['commentator_provenance'] = {'read_at_utc': 'منصتان على نفس الماتش'}
        m.settle_commentator_read_state([rec], NOW)
        self.assertEqual(rec['commentator_read_state'], 'never_read')

    def test_the_default_clock_is_the_build_clock(self):
        # the default parameter path: no `now` passed, exactly as the build calls it
        rec = a_row(commentator_read_at_utc=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
        m.settle_commentator_read_state([rec])
        self.assertEqual(rec['commentator_read_state'], 'fresh')
        self.assertLess(rec['commentator_read_age_hours'], 0.1)

    def test_a_row_with_a_name_carries_no_read_state(self):
        rec = a_row(commentator_state='announced', commentator_ar='حسن العيدروس',
                    commentator_read_state='stale_read')
        m.settle_commentator_read_state([rec], NOW)
        self.assertNotIn('commentator_read_state', rec)


if __name__ == '__main__':
    unittest.main()
