#!/usr/bin/env python3
"""The writer that runs every five minutes is the one that has to refuse a team id.

Owner 2026-12-09 (parent 14:54): match_live.json is written by live_from_lane.py every five minutes, and it copied
`ys_match_id` from the published file untouched - so the guard in live_job.py and the guard in build_match_stats.py
never saw the 69 rows they were written to catch, and 36 rows of match_stats.json served a team id in
`fotmob_match_id` under `fotmob_id_source: ys_id_same_numbering`. A test that only exercises live_job tests the guard,
not the writer, which is how nine hours passed with the number still wrong.

Every row here carries its own `/match/<id>/` url, because all 69 published rows do: the real id is on the row, and
nothing has to be read again to repair it.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_stats as B  # noqa: E402
import live_from_lane as L  # noqa: E402
import live_job as J  # noqa: E402

KEY = '2026-12-09|18:00|ys:101646|ys:1034621'
URL = 'https://www.ysscores.com/ar/match/18883390/Al-Quwa-vs-Al-Shorta'
TEAM_ID = '101646'
REAL_ID = '18883390'


def live_row(**kw):
    r = {'match_key': KEY, 'date': '2026-12-09', 'kickoff_utc': '2026-12-09T18:00:00Z',
         'ys_match_id': TEAM_ID, 'source_url': URL, 'status': 'not_started'}
    r.update(kw)
    return r


class TheWriterRefusesATeamId(unittest.TestCase):
    """live_from_lane.finish_rows is the last thing both publish paths call before save_feed."""

    def _finish(self, rows):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        live = {'rows': rows}
        L.finish_rows(live, root)
        return live['rows'][0]

    def test_a_team_id_is_replaced_by_the_id_on_the_row_s_own_page(self):
        got = self._finish([live_row()])
        self.assertEqual(got['ys_match_id'], REAL_ID)
        self.assertNotIn('ys_match_id_rejected', got)

    def test_a_team_id_with_no_page_keeps_no_id_and_says_which_one_it_refused(self):
        got = self._finish([live_row(source_url=None)])
        self.assertIsNone(got['ys_match_id'])
        self.assertEqual(got['ys_match_id_rejected'], TEAM_ID)

    def test_a_real_match_id_is_left_alone(self):
        got = self._finish([live_row(ys_match_id=REAL_ID)])
        self.assertEqual(got['ys_match_id'], REAL_ID)
        self.assertNotIn('ys_match_id_rejected', got)


class TheStatsFileIsRepairedOnTheWayOut(unittest.TestCase):
    def test_a_served_team_id_is_replaced_from_the_live_row_s_url(self):
        kept = {'k': {'match_key': KEY, 'fotmob_match_id': TEAM_ID, 'fotmob_id_source': 'ys_id_same_numbering'}}
        fixed, refused = B.repair_fotmob_ids(kept, [{'match_key': KEY, 'source_url': URL}])
        self.assertEqual((fixed, refused), (1, 0))
        self.assertEqual(kept['k']['fotmob_match_id'], REAL_ID)
        self.assertEqual(kept['k']['fotmob_id_source'], 'live_source_url')

    def test_a_team_id_with_no_url_is_dropped_and_kept_as_the_refusal(self):
        kept = {'k': {'match_key': KEY, 'fotmob_match_id': TEAM_ID}}
        fixed, refused = B.repair_fotmob_ids(kept, [])
        self.assertEqual((fixed, refused), (0, 1))
        self.assertIsNone(kept['k']['fotmob_match_id'])
        self.assertEqual(kept['k']['fotmob_id_rejected'], TEAM_ID)

    def test_a_real_id_is_left_alone(self):
        kept = {'k': {'match_key': KEY, 'fotmob_match_id': REAL_ID}}
        self.assertEqual(B.repair_fotmob_ids(kept, []), (0, 0))
        self.assertEqual(kept['k']['fotmob_match_id'], REAL_ID)


class TheOtherCallerStillFillsAnEmptyFieldFromThePage(unittest.TestCase):
    """live_job takes an id from the page when the row has none (d7d85973); the shared body keeps that."""

    def test_an_empty_field_takes_the_id_from_the_page(self):
        self.assertEqual(J.live_match_id(None, KEY, URL), REAL_ID)

    def test_a_team_id_is_replaced(self):
        self.assertEqual(J.live_match_id(TEAM_ID, KEY, URL), REAL_ID)

    def test_a_real_id_is_kept(self):
        self.assertEqual(J.live_match_id('5550001', KEY, URL), '5550001')


if __name__ == '__main__':
    unittest.main()
