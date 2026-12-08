"""A score says which site it came from, and a page says what it is.

Owner 2026-12-09: 167 rows named a lane instead of a site, 127 of them with a URL from a different site, and no row
said what its URL was. Unknown is null; a lane name is never a source; a URL without its site is refused.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import score_provenance as P  # noqa: E402


class TheSiteIsNamed(unittest.TestCase):
    def test_the_site_comes_from_the_page_that_was_read(self):
        got = P.score_provenance({'source_url': 'https://www.ysscores.com/ar/match/5963612/x', 'lane': 'live-lane'})
        self.assertEqual(got['source'], 'ysscores')
        self.assertEqual(got['source_url_source'], 'ysscores')
        self.assertEqual(got['lane'], 'live-lane')

    def test_an_unknown_host_names_itself(self):
        got = P.score_provenance({'url': 'https://example.org/page'})
        self.assertEqual(got['source'], 'example.org')

    def test_no_page_means_no_source_and_never_a_word_that_looks_like_one(self):
        got = P.score_provenance({'lane': 'live-lane'})
        self.assertIsNone(got['source'])
        self.assertIsNone(got['source_url'])
        self.assertIsNone(got['source_url_source'])
        self.assertEqual(got['lane'], 'live-lane')

    def test_a_lane_name_is_never_promoted_into_a_source(self):
        got = P.score_provenance({'lane': '365scores'})
        self.assertIsNone(got['source'])


class APublishedRowIsCheckable(unittest.TestCase):
    def test_a_lane_path_is_a_defect(self):
        bad = {'score': {'source': 'live-lane/365scores'},
               'source_url': 'https://www.ysscores.com/ar/match/1/x', 'source_url_source': 'ysscores'}
        self.assertTrue(any('lane path' in p for p in P.problems(bad)))

    def test_unstated_is_a_defect(self):
        self.assertTrue(any('unstated' in p for p in P.problems({'score': {'source': 'unstated'}})))

    def test_a_url_without_its_site_is_a_defect(self):
        row = {'score': {'source': 'ysscores'}, 'source_url': 'https://www.ysscores.com/ar/match/1/x'}
        self.assertTrue(any('no source_url_source' in p for p in P.problems(row)))

    def test_a_url_from_another_site_than_the_named_source_is_a_defect(self):
        row = {'score': {'source': '365scores'}, 'source_url': 'https://www.ysscores.com/ar/match/1/x',
               'source_url_source': 'ysscores'}
        self.assertTrue(any('disagree' in p for p in P.problems(row)))

    def test_a_correct_row_has_nothing_wrong_with_it(self):
        row = {'score': {'source': 'ysscores'}, 'source_url': 'https://www.ysscores.com/ar/match/1/x',
               'source_url_source': 'ysscores'}
        self.assertEqual(P.problems(row), [])


if __name__ == '__main__':
    unittest.main()
