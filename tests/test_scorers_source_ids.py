"""A team id in a field named ys_match_id is not a second match page, and a page index is a source.

twelve finished rows with a score carried no goal source at all. Two things kept them
there. `repo_match_ids` read a lane's team id out of a field named `ys_match_id` and called it a rival id, so the
row was held `needs_review` against itself while the real match id sat in the same repo. And the FilGoal page
index, which knows the page for a fixture, was never read for an id at all.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as S  # noqa: E402

KEY = '2026-12-08|11:00|ys:101646|ys:1034621'          # 101646 is the home TEAM id, 18883390 the match id


class ATeamIdIsNotAMatchId(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, name, doc):
        with open(os.path.join(self.root, name), 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)

    def test_the_team_id_a_lane_wrote_is_not_a_second_candidate(self):
        self.write('match_live.json', {'block': [{'match_key': KEY, 'ys_match_id': '101646'}]})
        self.write('match_center.json', {'matches': [{'match_key': KEY,
                                                     'score': {'verified_url': 'https://www.ysscores.com/ar/match/18883390/x'}}]})
        ids, conflicts = S.repo_match_ids([KEY], root=self.root)
        self.assertEqual(conflicts, {})
        self.assertEqual(ids[KEY][0], '18883390')

    def test_two_real_ids_still_disagree_and_are_never_settled_here(self):
        self.write('match_live.json', {'block': [{'match_key': KEY, 'ys_match_id': '11111111'}]})
        self.write('match_center.json', {'matches': [{'match_key': KEY, 'ys_match_id': '22222222'}]})
        ids, conflicts = S.repo_match_ids([KEY], root=self.root)
        self.assertIn(KEY, conflicts)
        self.assertNotIn(KEY, ids)


class TheFilgoalPageIndexIsASource(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), 'filgoal_match_pages.json')

    def tearDown(self):
        shutil.rmtree(os.path.dirname(self.path), ignore_errors=True)

    def test_only_an_attached_page_counts(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump({'matches': {
                'k-attached': {'filgoal_match_id': 379401},
                'k-failed': {'filgoal_match_id': None, 'error': 'no_candidate_page_verified'},
                'k-empty': {},
            }}, f)
        self.assertEqual(S.filgoal_page_ids(self.path), {'k-attached': '379401'})

    def test_no_index_means_no_id_and_no_guess(self):
        self.assertEqual(S.filgoal_page_ids('/nonexistent/filgoal_match_pages.json'), {})

    def test_a_row_with_no_repo_id_takes_the_page_id_and_is_not_called_unresolved(self):
        doc = {'rows': [{'match_key': KEY, 'scorers_state': 'not_parsed', 'filgoal_id': None,
                         'home_slug': 'ys:101646', 'away_slug': 'ys:1034621'}]}
        out, counts = S.attach_repo_ids(doc, root=tempfile.mkdtemp(), pages={KEY: '379401'})
        row = out['rows'][0]
        self.assertEqual(row['filgoal_id'], '379401')
        self.assertEqual(row['filgoal_id_source'], 'data/filgoal_match_pages.json')
        self.assertEqual(counts['filgoal_filled'], 1)
        self.assertEqual(counts['unresolved'], 0)
        self.assertEqual(row['scorers_state'], 'not_parsed')   # an id is not a read

    def test_a_row_with_no_source_anywhere_stays_unresolved(self):
        doc = {'rows': [{'match_key': KEY, 'scorers_state': 'not_parsed', 'filgoal_id': None,
                         'home_slug': 'ys:101646', 'away_slug': 'ys:1034621'}]}
        out, counts = S.attach_repo_ids(doc, root=tempfile.mkdtemp(), pages={})
        self.assertIsNone(out['rows'][0]['filgoal_id'])
        self.assertEqual(counts['unresolved'], 1)
        self.assertEqual(counts['filgoal_filled'], 0)


if __name__ == '__main__':
    unittest.main()
