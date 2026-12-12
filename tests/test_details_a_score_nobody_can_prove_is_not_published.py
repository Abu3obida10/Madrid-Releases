"""A score the centre calls `unverified` is not published, and neither are the numbers off a refused page.

Measured on the served centre at 2026-12-11T11:03:12Z: 291 rows `sourced`, 45 `unverified`, 470 with no score - and
every unverified row is a finished match. One of them, `2026-12-10|17:45|ys:9752|ys:7758`, published 0-1 for a match
the source it names (365scores game 4828859) ended 2-0, with two goals for the home side at 34' and 90+2.

And over the 1,454 served documents: 4,401 star rows, every one of them carrying `value_source_banned_host:
www.fotmob.com` beside a `numbers` block the screen prints as the match's top players. The permitted source publishes
no rating at all, so the honest state is that we do not have ratings.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as b  # noqa: E402


class AnUnverifiedScoreGoes(unittest.TestCase):
    def test_a_score_with_no_page_behind_it_is_not_published(self):
        doc = {'score': {'home': 0, 'away': 1, 'source': 'live-lane/365scores'}, 'score_at_validation': '0-1',
               'absent': {}}
        self.assertEqual(1, b.drop_an_unverified_score(doc, {'score_source_state': 'unverified'}))
        self.assertNotIn('score', doc)
        self.assertNotIn('score_at_validation', doc)
        self.assertTrue(doc['absent']['score'].startswith('score_unverified: '))

    def test_a_sourced_score_is_left_alone(self):
        doc = {'score': {'home': 2, 'away': 0}, 'absent': {}}
        self.assertEqual(0, b.drop_an_unverified_score(doc, {'score_source_state': 'sourced'}))
        self.assertEqual({'home': 2, 'away': 0}, doc['score'])

    def test_a_score_that_names_its_page_is_left_alone_whatever_the_row_says(self):
        doc = {'score': {'home': 2, 'away': 0, 'verified_url': 'https://example.test/game'}, 'absent': {}}
        self.assertEqual(0, b.drop_an_unverified_score(doc, {'score_source_state': 'unverified'}))
        self.assertIn('score', doc)

    def test_a_row_with_no_score_is_untouched(self):
        doc = {'absent': {}}
        self.assertEqual(0, b.drop_an_unverified_score(doc, {'score_source_state': None}))
        self.assertNotIn('score', doc['absent'])

    def test_the_reason_is_written_where_a_reader_looks(self):
        doc = {'score': {'home': 0, 'away': 1}, 'absent': {'venue.city': 'probed_empty'}}
        b.drop_an_unverified_score(doc, {'score_source_state': 'unverified'})
        self.assertEqual('probed_empty', doc['absent']['venue.city'])
        self.assertIn('score', doc['absent'])


# The three tests that stood here exercised `drop_banned_player_numbers`, a function from the same patch that has
# not landed. They are kept out rather than skipped: a skip in this file would read as coverage of the score rule,
# and the score rule is what this file is for. The banned-numbers behaviour comes back as its own patch with its own
# tests.

if __name__ == '__main__':
    unittest.main()
