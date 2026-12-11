#!/usr/bin/env python3
"""A row the archive holds is a row the form block can reach, whichever club it belongs to.

`load_team_results` indexed only the clubs the archive was asked about (`teams`). A club that was never asked about
still appears in `games`, as the opponent of one that was, so its matches sat in the file and no caller could reach
them. Measured on the served archive on 2026-12-11: Al Ahly and Petrol Asyut had 13 finished matches each inside
`games` and no index entry, and the form block for their fixture published three rows and two from the centre while
the file held thirteen.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as F  # noqa: E402


def game(gid, home, away, status='انتهت', score=(1, 0), ko='2026-12-01T18:00:00Z'):
    return {'game_id_365': gid, 'kickoff_utc': ko, 'status_text': status,
            'home': {'id_365': gid * 2, 'name_ar': home}, 'away': {'id_365': gid * 2 + 1, 'name_ar': away},
            'score_home': score[0], 'score_away': score[1]}


class TheIndexReachesEveryClubInTheFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'team_results_365.json')
        self.doc = {
            'read_at_utc': '2026-12-11T12:15:36Z',
            'teams': [{'id_365': 1, 'team_ar': 'الأهلي', 'game_ids': [10]}],
            'competitions': [],
            'games': {
                '10': game(10, 'الأهلي', 'بترول اسيوط'),
                '11': game(11, 'بترول اسيوط', 'الزمالك'),
                '12': game(12, 'الزمالك', 'الأهلي', status='لم تبدأ', score=(None, None)),
            },
        }
        with open(self.path, 'w', encoding='utf-8') as fh:
            json.dump(self.doc, fh, ensure_ascii=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_club_the_archive_was_not_asked_about_is_indexed_from_its_games(self):
        index, _meta = F.load_team_results(self.path)
        self.assertIn(F.norm('بترول اسيوط'), index)
        self.assertEqual(len(index[F.norm('بترول اسيوط')]), 2)

    def test_the_asked_about_club_keeps_the_rows_it_had(self):
        index, _meta = F.load_team_results(self.path)
        self.assertEqual(len(index[F.norm("الأهلي")]), 1)

    def test_a_game_that_has_not_finished_is_not_a_result(self):
        index, _meta = F.load_team_results(self.path)
        for rows in index.values():
            for g in rows:
                self.assertEqual(g.get('status_text'), 'انتهت')

    def test_a_game_with_no_score_is_not_a_result(self):
        index, _meta = F.load_team_results(self.path)
        for rows in index.values():
            for g in rows:
                self.assertIsInstance(g.get('score_home'), (int, float))
                self.assertIsInstance(g.get('score_away'), (int, float))

    def test_one_game_is_counted_once_for_the_same_club(self):
        index, _meta = F.load_team_results(self.path)
        ids = [g.get('game_id_365') for g in index[F.norm('الأهلي')]]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == '__main__':
    unittest.main()
