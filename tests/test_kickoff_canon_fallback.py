"""A refused reading never erases an accepted time, and canon is where a lost time comes back from.

Owner 2026-12-09 (parent 09:37), decision (ب) plus recovery from canon. The row `2026-12-10|NA|ys:101752|ys:101745`
published no time while its own canon said 18:00Z, because a refused reading erased the accepted time instead of
leaving it in place. These tests hold the four rules that replace that behaviour.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import kickoff_policy as P  # noqa: E402

DATE = '2026-12-10'
IDS = ('101752', '101745')
NA_KEY = '%s|NA|ys:%s|ys:%s' % (DATE, IDS[0], IDS[1])
TIMED_KEY = '%s|18:00|ys:%s|ys:%s' % (DATE, IDS[0], IDS[1])
CANON_STR = DATE + 'T18:00:00Z'
CANON_TIME = dt.datetime(2026, 12, 10, 18, 0, tzinfo=dt.timezone.utc)


def row(**extra):
    rec = {'match_key': NA_KEY, 'canon': '%s|ys:%s|ys:%s' % (CANON_STR, IDS[0], IDS[1]),
           'kickoff_utc': None, 'kickoff_gmt': None, 'kickoff_time_unknown': True,
           'kickoff_state': 'not_announced', 'home_team_id': int(IDS[0]), 'away_team_id': int(IDS[1])}
    rec.update(extra)
    return rec


class CanonFallback(unittest.TestCase):
    def test_a_row_with_no_time_recovers_the_time_canon_holds(self):
        rec = row()
        changed = P._not_announced(rec, 'الوقت المعلن من المصدر (20:00 UTC) مش من أوقات البطولة',
                                   {'url': 'https://www.ysscores.com/ar/match_date_to?December 10,2026'},
                                   P.SLOT_IMPOSSIBLE_WHY)
        self.assertTrue(changed)
        self.assertEqual(rec['kickoff_utc'], CANON_TIME)
        self.assertEqual(rec['match_key'], TIMED_KEY)
        self.assertIn(NA_KEY, rec['legacy_keys'])
        self.assertEqual(rec['kickoff_state'], 'conflicted')
        self.assertEqual(rec['kickoff_source_kind'], P.KIND_CANON_FALLBACK)
        self.assertFalse(rec['kickoff_time_unknown'])
        self.assertEqual(rec['kickoff_conflict']['recovered_from'], 'canon')
        self.assertEqual(rec['kickoff_conflict']['kept_time_utc'], CANON_TIME)
        self.assertEqual(rec['kickoff_policy'], P.SLOT_IMPOSSIBLE_WHY)

    def test_the_recovered_time_says_where_it_came_from(self):
        rec = row()
        P._not_announced(rec, 'سبب', None, P.SLOT_IMPOSSIBLE_WHY)
        self.assertEqual(P.record_source(rec), P.KIND_CANON_FALLBACK)

    def test_canon_without_a_time_leaves_the_row_not_announced(self):
        rec = row(canon='NA|ys:%s|ys:%s' % IDS)
        changed = P._not_announced(rec, 'سبب', None, P.SLOT_IMPOSSIBLE_WHY)
        self.assertFalse(changed)
        self.assertIsNone(rec['kickoff_utc'])
        self.assertEqual(rec['kickoff_state'], 'not_announced')
        self.assertTrue(rec['kickoff_time_unknown'])
        self.assertEqual(rec['match_key'], NA_KEY)

    def test_an_accepted_time_beats_canon(self):
        rec = row(match_key=TIMED_KEY, kickoff_utc=CANON_TIME, kickoff_time_unknown=False,
                  kickoff_state=None, canon='%sT20:00:00Z|ys:%s|ys:%s' % (DATE, IDS[0], IDS[1]))
        P._not_announced(rec, 'سبب', None, P.SLOT_IMPOSSIBLE_WHY)
        self.assertEqual(rec['kickoff_utc'], CANON_TIME)
        self.assertEqual(rec['match_key'], TIMED_KEY)
        # The row's own published time wins over canon, and the slot the table did not know is flagged on the row.
        # `conflicted` used to stand here and said the sources disagreed; nothing disagreed.
        self.assertIs(rec['kickoff_slot_unusual'], True)
        self.assertNotIn('kickoff_state', rec)
        self.assertEqual(rec['kickoff_policy'], P.SLOT_UNUSUAL)

    def test_a_withdrawn_time_is_not_resurrected_from_canon(self):
        rec = row(kickoff_state=None, kickoff_time_unknown=False, kickoff_utc=None)
        changed = P._not_announced(rec, 'المصدر شال الوقت', None, 'pinned')
        self.assertTrue(changed)
        self.assertIsNone(rec['kickoff_utc'])
        self.assertEqual(rec['kickoff_state'], 'not_announced')
        self.assertTrue(rec['kickoff_time_unknown'])


if __name__ == '__main__':
    unittest.main()
